import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from dashboard import age_bucket, compute_dashboard, extend_sprint_data
from refresh_jira import JiraClient, merge_issues, reconcile_cache, refresh
from render import render_dashboard
from validate_dashboard import validate

AS_OF = datetime(2026, 12, 28, 23, 59, tzinfo=timezone.utc)


def make_issue(key, category, created, assignee="Austin Lai", issue_type="Task",
               priority="P4", resolved=None, updated="2026-12-28T00:00:00.000+0000",
               project="HDH", reporter=None, account_type="atlassian", duedate=None,
               summary=None):
    assignee_id = {"Austin Lai": "austin", "Anubhuti Khare": "anubhuti", "Abhijeet Sharma": "abhijeet"}.get(assignee)
    reporter = reporter if reporter is not None else assignee
    reporter_id = {
        "Austin Lai": "austin", "Anubhuti Khare": "anubhuti", "Abhijeet Sharma": "abhijeet",
        "Automation": "bot", "Outside Engineer": "outside",
    }.get(reporter)
    return {
        "key": key,
        "fields": {
            "summary": summary or f"Documentation update for {key}",
            "status": {"name": category, "statusCategory": {"name": category}},
            "created": f"{created}T00:00:00.000+0000",
            "updated": updated,
            "resolutiondate": f"{resolved}T00:00:00.000+0000" if resolved else None,
            "assignee": {"displayName": assignee, "accountId": assignee_id} if assignee else None,
            "reporter": {"displayName": reporter, "accountId": reporter_id, "accountType": account_type},
            "project": {"key": project},
            "issuetype": {"name": issue_type},
            "priority": {"name": priority},
            "duedate": duedate,
        },
    }


def fixture_issues():
    return [
        make_issue("HDH-1", "Done", "2026-02-01", resolved="2026-12-20"),
        make_issue("HDH-2", "To Do", "2026-12-25"),
        make_issue("HDH-3", "In Progress", "2026-10-01", assignee="Anubhuti Khare"),
        make_issue("CCM-4", "To Do", "2026-01-01", assignee="Anubhuti Khare", project="CCM", duedate="2026-12-01"),
        make_issue("CCM-5", "Done", "2026-11-01", project="CCM", reporter="Automation", account_type="app", updated="2026-12-10T00:00:00.000+0000"),
        make_issue("HDH-6", "Done", "2026-12-01", resolved="2026-12-26", assignee="Abhijeet Sharma"),
        make_issue("HDH-7", "To Do", "2026-06-01", issue_type="Epic"),
        make_issue("HDH-8", "Done", "2026-03-01", resolved="2026-08-01", issue_type="Epic"),
        make_issue("HDH-9", "To Do", "2026-12-21"),
        make_issue("HDH-10", "In Progress", "2026-12-22"),
        make_issue("HDH-11", "To Do", "2026-11-28"),
        make_issue("HDH-12", "To Do", "2026-11-27"),
        make_issue("HDH-13", "To Do", "2026-09-29"),
        make_issue("HDH-14", "To Do", "2026-09-28"),
        make_issue("HDH-15", "To Do", "2026-12-01", assignee=None, reporter="Outside Engineer"),
    ]


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.data = compute_dashboard(fixture_issues(), AS_OF)

    def test_status_and_tracker_use_the_same_dataset(self):
        self.assertEqual(self.data["total"], 15)
        self.assertEqual(self.data["done"], 4)
        self.assertEqual(self.data["wip"], 2)
        self.assertEqual(self.data["todo"], 9)
        self.assertEqual(self.data["open"], 11)
        self.assertEqual(len(self.data["backlog_rows"]), self.data["todo"])
        self.assertTrue(all(len(row) == 7 for row in self.data["backlog_rows"]))
        self.assertEqual(self.data["active_epics"][0]["key"], "HDH-7")
        self.assertEqual(self.data["epic_count"], 2)

    def test_age_boundaries(self):
        self.assertEqual([age_bucket(value) for value in (0, 6, 7, 30, 31, 90, 91)], [0, 0, 1, 1, 2, 2, 3])
        self.assertEqual(sum(self.data["age_counts"]), self.data["open"])

    def test_history_velocity_and_forecast(self):
        self.assertEqual(self.data["history"][-1]["open"], self.data["open"])
        self.assertEqual(len(self.data["periods"]), 7)
        self.assertTrue(self.data["periods"][-1]["partial"])
        self.assertEqual(len(self.data["completed_periods"]), 6)
        self.assertGreater(self.data["average_velocity"], 0)
        self.assertIsNotNone(self.data["forecasts"]["likely"]["date"])
        self.assertEqual(self.data["resolved_30d"], 3)

    def test_reporters_and_workload(self):
        self.assertEqual(self.data["reporter_counts"]["Bot/automation"], 1)
        self.assertEqual(self.data["reporter_counts"]["Engineering"], 1)
        self.assertEqual(len(self.data["workloads_all"]), 3)
        self.assertEqual(sum(row["total"] for row in self.data["workloads_all"]), 14)
        self.assertEqual(self.data["missing_resolution"], 1)

    def test_history_continues_from_february_2026_into_later_years(self):
        later = compute_dashboard(fixture_issues(), datetime(2027, 2, 15, tzinfo=timezone.utc))
        self.assertEqual(later["history"][0]["month"].isoformat(), "2026-02-01")
        self.assertEqual(later["history"][-1]["month"].isoformat(), "2027-02-01")

    def test_empty_dataset_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "no issues"):
            compute_dashboard([], AS_OF)

    def test_jira_text_cannot_close_script_or_inject_html(self):
        issues = fixture_issues() + [make_issue(
            "HDH-16", "To Do", "2026-12-28",
            summary='</script><img src=x onerror=alert(1)>',
        )]
        html = render_dashboard(compute_dashboard(issues, AS_OF))
        self.assertNotIn('</script><img src=x onerror=alert(1)>', html)
        self.assertIn('\\u003c/script\\u003e\\u003cimg', html)

    def test_sprint_data_appends_latest_periods(self):
        baseline = {f"s{index}": {"label": f"Sprint {index}", "range": "full sprint", "data": {}} for index in range(1, 23)}
        baseline["s21"]["range"] = "most recent full sprint"
        baseline["s22"]["range"] = "in progress"
        extended = extend_sprint_data(self.data, baseline)
        self.assertEqual(len(extended), 24)
        self.assertEqual(extended["s1"]["label"], "Feb 02–15, 2026")
        self.assertEqual(extended["s2"]["label"], "Feb 16–Mar 01, 2026")
        self.assertEqual(extended["s22"]["range"], "full sprint")
        self.assertEqual(extended["s23"]["label"], "Dec 07–20, 2026")
        self.assertEqual(extended["s23"]["range"], "most recent full sprint")
        self.assertEqual(extended["s24"]["label"], "Dec 21–Jan 03, 2027")
        self.assertEqual(extended["s24"]["range"], "in progress · day 8 of 14")
        self.assertEqual(self.data["periods"][-1]["end"].isoformat(), "2027-01-03")
        self.assertGreaterEqual(extended["s23"]["data"]["Austin Lai"][0], 1)
        for sprint in extended.values():
            for resolved, added, carried, ages in sprint["data"].values():
                self.assertEqual(sum(ages), carried)

    def test_merge_replaces_and_appends_by_key(self):
        cached = [make_issue("HDH-1", "To Do", "2026-01-01")]
        changed = make_issue("HDH-1", "Done", "2026-01-01", resolved="2026-12-01")
        added = make_issue("HDH-2", "To Do", "2026-12-01")
        merged = merge_issues(cached, [changed, added])
        self.assertEqual([issue["key"] for issue in merged], ["HDH-1", "HDH-2"])
        self.assertEqual(merged[0]["fields"]["status"]["statusCategory"]["name"], "Done")

    def test_reconcile_exact_migration_match(self):
        old = make_issue("OLD-1", "To Do", "2026-01-01", summary="Moved ticket")
        new = make_issue("NEW-1", "To Do", "2026-01-01", summary="Moved ticket")
        other = make_issue("HDH-2", "To Do", "2026-01-01")
        merged, notes = reconcile_cache([old, new, other], 2, [new, other], {"NEW-1"})
        self.assertEqual({issue["key"] for issue in merged}, {"NEW-1", "HDH-2"})
        self.assertIn("OLD-1 -> NEW-1", notes[0])

    def test_reconcile_matching_live_keys_resolves_approximate_count_mismatch(self):
        live = make_issue("HDH-2", "To Do", "2026-01-01")
        merged, notes = reconcile_cache([live], 2, [live], set())
        self.assertEqual([issue["key"] for issue in merged], ["HDH-2"])
        self.assertEqual(notes, [])

    def test_reconcile_adds_live_missing_payload_and_removes_stale_key(self):
        stale = make_issue("OLD-1", "To Do", "2026-01-01")
        existing = make_issue("HDH-1", "To Do", "2026-01-01")
        added = make_issue("HDH-2", "To Do", "2026-12-29")
        merged, notes = reconcile_cache(
            [stale, existing], 2, [existing, added], {"HDH-2"}, [added],
        )
        self.assertEqual({issue["key"] for issue in merged}, {"HDH-1", "HDH-2"})
        self.assertIn("OLD-1 removed (no longer in the live saved filter)", notes)

    def test_reconcile_missing_live_payload_fails(self):
        old = make_issue("OLD-1", "To Do", "2026-01-01")
        live = make_issue("HDH-2", "To Do", "2026-01-01")
        with self.assertRaisesRegex(RuntimeError, "publication stopped"):
            reconcile_cache([old], 1, [live], set())


class JiraClientTests(unittest.TestCase):
    def test_search_all_follows_next_page_tokens(self):
        client = JiraClient("https://example.atlassian.net", "user@example.com", "token")
        client.request = Mock(side_effect=[
            {"issues": [{"key": "HDH-1"}], "nextPageToken": "next-token"},
            {"issues": [{"key": "HDH-2"}]},
        ])
        issues = client.search_all("filter = 48705", fields=["summary"])
        self.assertEqual([issue["key"] for issue in issues], ["HDH-1", "HDH-2"])
        second_payload = client.request.call_args_list[1].args[1]
        self.assertEqual(second_payload["nextPageToken"], "next-token")
        self.assertEqual(second_payload["fields"], ["summary"])


class FakeJira:
    def __init__(self, issues):
        self.issues = issues
        self.delta = []

    def search_all(self, jql, fields=None):
        issues = self.delta if "updated >=" in jql else self.issues
        if "issuetype = Epic" in jql:
            issues = [issue for issue in issues if issue["fields"]["issuetype"]["name"] == "Epic"]
        return issues

    def count(self, jql):
        return len(self.issues)


class RefreshTests(unittest.TestCase):
    def test_full_bootstrap_then_incremental_refresh(self):
        with tempfile.TemporaryDirectory() as directory:
            state_dir = Path(directory)
            fake = FakeJira(fixture_issues())
            first = refresh(fake, state_dir, full=True, now=AS_OF)
            self.assertEqual(first["mode"], "full")
            self.assertEqual(first["issues"], 15)
            changed = make_issue("HDH-2", "Done", "2026-12-25", resolved="2026-12-28")
            added = make_issue("HDH-16", "To Do", "2026-12-28")
            fake.issues = [changed if issue["key"] == "HDH-2" else issue for issue in fake.issues] + [added]
            fake.delta = [changed, added]
            second = refresh(fake, state_dir, now=AS_OF)
            self.assertEqual(second["mode"], "incremental")
            self.assertEqual(second["issues"], 16)
            cached = json.loads((state_dir / "all_issues.json").read_text())
            by_key = {issue["key"]: issue for issue in cached}
            self.assertEqual(by_key["HDH-2"]["fields"]["status"]["statusCategory"]["name"], "Done")
            self.assertIn("HDH-16", by_key)


class PublicCommandTests(unittest.TestCase):
    def test_global_build_and_validate_entry_points(self):
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            issues_path = temporary / "issues.json"
            output_path = temporary / "global.html"
            issues_path.write_text(json.dumps(fixture_issues()))
            subprocess.run([
                sys.executable, str(ROOT / "scripts/build_dashboard.py"),
                "--dashboard", "global-team", "--issues", str(issues_path),
                "--out", str(output_path), "--as-of", "2026-12-28",
            ], check=True, capture_output=True, text=True)
            result = subprocess.run([
                sys.executable, str(ROOT / "scripts/validate_dashboard.py"),
                str(output_path), "--dashboard", "global-team", "--require-as-of", "2026-12-28",
            ], check=True, capture_output=True, text=True)
            self.assertIn("ALL CHECKS PASSED", result.stdout)
            html = output_path.read_text()
            self.assertIn("Doc Engineering Team - Delivery Dashboard", html)
            self.assertIn("filter 53294", html)
            self.assertNotIn("var ROWS", html)
            self.assertEqual(html.count('class="wl-spark"'), 3)

    def test_build_and_validate_entry_points(self):
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            issues_path = temporary / "issues.json"
            output_path = temporary / "index.html"
            issues_path.write_text(json.dumps(fixture_issues()))
            subprocess.run([
                sys.executable, str(ROOT / "scripts/build_dashboard.py"),
                "--issues", str(issues_path), "--out", str(output_path), "--as-of", "2026-12-28",
            ], check=True, capture_output=True, text=True)
            result = subprocess.run([
                sys.executable, str(ROOT / "scripts/validate_dashboard.py"),
                str(output_path), "--require-as-of", "2026-12-28",
            ], check=True, capture_output=True, text=True)
            self.assertIn("ALL CHECKS PASSED", result.stdout)
            self.assertEqual(validate(output_path)["rows"], 9)
            html = output_path.read_text()
            self.assertIn("Doc Squad Dashboard", html)
            self.assertIn("filter 48705", html)
            self.assertNotIn("__ROWS__", html)
            all_workload = re.search(r'<svg id="wl-all"[^>]*>', html).group(0)
            self.assertIn('style="display:none"', all_workload)
            self.assertNotIn('hidden="hidden"', all_workload)
            self.assertIn('function wlShow(which)', html)


if __name__ == "__main__":
    unittest.main()
