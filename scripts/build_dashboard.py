#!/usr/bin/env python3
import argparse
import json
import os
import tempfile
from datetime import datetime, time, timezone
from pathlib import Path

from dashboard import compute_dashboard
from render import render_dashboard
from render_global import render_global_dashboard

ROOT = Path(__file__).resolve().parents[1]


def load_issues(path):
    payload = json.loads(path.read_text())
    issues = payload.get("issues") if isinstance(payload, dict) else payload
    if not isinstance(issues, list):
        raise ValueError(f"{path} must contain a Jira issue array or an object with an issues array")
    return issues


def main():
    parser = argparse.ArgumentParser(description="Build a Jira dashboard from cached issues")
    parser.add_argument("--dashboard", choices=("doc-squad", "global-team"), default="doc-squad")
    parser.add_argument("--issues", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--as-of", help="YYYY-MM-DD override for reproducible builds")
    args = parser.parse_args()
    args.issues = args.issues or ROOT / f".state/{args.dashboard}/all_issues.json"
    args.out = args.out or (ROOT / "index.html" if args.dashboard == "doc-squad" else ROOT / "jira/index.html")
    if args.as_of:
        as_of = datetime.combine(datetime.fromisoformat(args.as_of).date(), time.max, tzinfo=timezone.utc)
    else:
        as_of = datetime.now(timezone.utc)
    filter_id = 48705 if args.dashboard == "doc-squad" else 53294
    data = compute_dashboard(load_issues(args.issues), as_of, filter_id=filter_id)
    output = render_dashboard(data) if args.dashboard == "doc-squad" else render_global_dashboard(data)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=args.out.parent, delete=False) as handle:
        handle.write(output)
        temporary = Path(handle.name)
    os.replace(temporary, args.out)
    print(
        f"wrote {args.out} ({len(output):,} chars): {data['total']} issues, "
        f"{data['todo']} backlog rows, generated_at={data['as_of'].isoformat()}"
    )


if __name__ == "__main__":
    main()
