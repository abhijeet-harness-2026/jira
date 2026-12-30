#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import json
import os
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

FILTER_ID = 48705
SCHEMA_VERSION = 1
FIELDS = [
    "summary", "status", "assignee", "reporter", "project", "issuetype",
    "priority", "created", "updated", "resolutiondate", "duedate",
]


class JiraClient:
    def __init__(self, base_url, email, api_token):
        if not email or not api_token:
            raise RuntimeError("JIRA_EMAIL and JIRA_API_TOKEN are required")
        self.base_url = base_url.rstrip("/")
        credentials = base64.b64encode(f"{email}:{api_token}".encode()).decode()
        self.headers = {
            "Authorization": f"Basic {credentials}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "doc-squad-dashboard/1.0",
        }

    def request(self, path, payload):
        request = urllib.request.Request(
            f"{self.base_url}{path}", data=json.dumps(payload).encode(),
            headers=self.headers, method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")[:1000]
            raise RuntimeError(f"Jira API {path} returned HTTP {error.code}: {detail}") from error
        except urllib.error.URLError as error:
            raise RuntimeError(f"Jira API {path} failed: {error.reason}") from error

    def search_all(self, jql, fields=FIELDS):
        issues = []
        next_token = None
        while True:
            payload = {"jql": jql, "maxResults": 100, "fields": fields}
            if next_token:
                payload["nextPageToken"] = next_token
            response = self.request("/rest/api/3/search/jql", payload)
            page = response.get("issues") or []
            issues.extend(page)
            next_token = response.get("nextPageToken")
            if not next_token or not page:
                return issues

    def count(self, jql):
        response = self.request("/rest/api/3/search/approximate-count", {"jql": jql})
        count = response.get("count")
        if not isinstance(count, int):
            raise RuntimeError("Jira approximate-count response did not include an integer count")
        return count


def merge_issues(cached, delta):
    merged = {issue["key"]: issue for issue in cached}
    for issue in delta:
        if not issue.get("key"):
            raise ValueError("Jira issue without a key")
        merged[issue["key"]] = issue
    return [merged[key] for key in sorted(merged)]


def reconcile_cache(merged, authoritative_count, live_issues, added_keys, missing_issue_payloads=None):
    live_by_key = {issue["key"]: issue for issue in live_issues}
    merged_by_key = {issue["key"]: issue for issue in merged}
    if len(merged) == authoritative_count and set(merged_by_key) == set(live_by_key):
        return merged, []
    stale_keys = set(merged_by_key) - set(live_by_key)
    missing_keys = set(live_by_key) - set(merged_by_key)
    reconciliations = []

    if missing_keys:
        supplied = {issue["key"]: issue for issue in missing_issue_payloads or []}
        if set(supplied) != missing_keys:
            raise RuntimeError(
                "Jira cache reconciliation is missing full payloads for live keys; publication stopped. "
                f"required={sorted(missing_keys)[:20]}, supplied={sorted(supplied)[:20]}"
            )
        merged_by_key.update(supplied)
        added_keys = set(added_keys) | missing_keys

    for new_key in sorted(set(added_keys) & set(merged_by_key)):
        summary = (merged_by_key[new_key].get("fields") or {}).get("summary") or ""
        if not summary:
            continue
        matches = [
            key for key in stale_keys
            if ((merged_by_key[key].get("fields") or {}).get("summary") or "") == summary
        ]
        if len(matches) == 1:
            old_key = matches[0]
            reconciliations.append(f"{old_key} -> {new_key} (exact summary match)")
            del merged_by_key[old_key]
            stale_keys.remove(old_key)

    for stale_key in sorted(stale_keys):
        reconciliations.append(f"{stale_key} removed (no longer in the live saved filter)")
        del merged_by_key[stale_key]

    if set(merged_by_key) != set(live_by_key):
        stale = sorted(set(merged_by_key) - set(live_by_key))
        missing = sorted(set(live_by_key) - set(merged_by_key))
        raise RuntimeError(
            "Jira cache reconciliation failed; publication stopped. "
            f"authoritative_count={authoritative_count}, merged={len(merged_by_key)}, "
            f"cached_but_not_live={stale[:20]}, live_but_not_cached={missing[:20]}"
        )
    return [merged_by_key[key] for key in sorted(merged_by_key)], reconciliations


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
        temporary = Path(handle.name)
    os.replace(temporary, path)


def load_json(path, default):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"cannot read {path}; use --full to bootstrap a fresh cache") from error


def refresh(client, state_dir, full=False, now=None, filter_id=FILTER_ID):
    now = now or datetime.now(timezone.utc)
    cache_path = state_dir / "all_issues.json"
    state_path = state_dir / "refresh_state.json"
    cached = load_json(cache_path, [])
    state = load_json(state_path, {})
    previous_keys = {issue["key"] for issue in cached}
    base_jql = f"filter = {filter_id}"
    incremental = bool(
        not full and cached and state.get("last_refresh_started_at")
        and state.get("filter_id", filter_id) == filter_id
    )

    if incremental:
        last_refresh = datetime.fromisoformat(state["last_refresh_started_at"].replace("Z", "+00:00"))
        cursor = last_refresh - timedelta(minutes=5)
        cursor_text = cursor.strftime("%Y-%m-%d %H:%M")
        delta_jql = f'{base_jql} AND updated >= "{cursor_text}"'
        delta = client.search_all(delta_jql)
        epics = client.search_all(f'{delta_jql} AND issuetype = Epic')
        merged = merge_issues(cached, delta + epics)
        mode = "incremental"
    else:
        merged = client.search_all(base_jql)
        epics = client.search_all(f"{base_jql} AND issuetype = Epic")
        merged = merge_issues(merged, epics)
        mode = "full"

    added_keys = {issue["key"] for issue in merged} - previous_keys
    authoritative_count = client.count(base_jql)
    if len(merged) != authoritative_count:
        live_issues = client.search_all(base_jql, fields=["summary"])
        missing_keys = sorted({issue["key"] for issue in live_issues} - {issue["key"] for issue in merged})
        missing_payloads = []
        if missing_keys:
            keys_jql = ", ".join(f'"{key}"' for key in missing_keys)
            missing_payloads = client.search_all(f"key IN ({keys_jql})")
        added_keys = set(added_keys) | set(missing_keys)
        merged, reconciliations = reconcile_cache(
            merged, authoritative_count, live_issues, added_keys, missing_payloads,
        )
        authoritative_count = len(merged)
    else:
        reconciliations = []

    new_state = {
        "schema_version": SCHEMA_VERSION,
        "filter_id": filter_id,
        "last_refresh_started_at": now.astimezone(timezone.utc).isoformat(),
        "last_mode": mode,
        "last_authoritative_count": authoritative_count,
        "reconciliations": reconciliations,
    }
    atomic_json(cache_path, merged)
    atomic_json(state_path, new_state)
    return {
        "mode": mode, "issues": len(merged), "new_or_changed": len(added_keys),
        "reconciliations": reconciliations, "cache": cache_path, "state": state_path,
    }


def main():
    parser = argparse.ArgumentParser(description="Refresh a Jira dashboard cache")
    parser.add_argument("--dashboard", choices=("doc-squad", "global-team"), default="doc-squad")
    parser.add_argument("--state-dir", type=Path)
    parser.add_argument("--full", action="store_true", help="Ignore the cache and perform a full bootstrap")
    parser.add_argument("--base-url", default=os.environ.get("JIRA_BASE_URL", "https://harness.atlassian.net"))
    args = parser.parse_args()
    state_dir = args.state_dir or Path(__file__).resolve().parents[1] / f".state/{args.dashboard}"
    filter_id = 48705 if args.dashboard == "doc-squad" else 53294
    client = JiraClient(args.base_url, os.environ.get("JIRA_EMAIL"), os.environ.get("JIRA_API_TOKEN"))
    result = refresh(client, state_dir, full=args.full, filter_id=filter_id)
    print(
        f"{result['mode']} refresh complete: {result['issues']} issues; "
        f"{result['new_or_changed']} new keys; cache={result['cache']}"
    )
    for reconciliation in result["reconciliations"]:
        print(f"reconciled moved issue: {reconciliation}")


if __name__ == "__main__":
    main()
