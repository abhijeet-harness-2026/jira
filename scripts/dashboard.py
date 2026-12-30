from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone

FILTER_ID = 48705
WORKLOAD_START = date(2026, 2, 1)
SPRINT_ANCHOR = date(2026, 2, 2)
AGE_LABELS = ("<7d", "7-30d", "30-90d", ">90d")


def parse_datetime(value):
    if not value:
        return None
    value = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", value.replace("Z", "+00:00"))
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def parse_date(value):
    return date.fromisoformat(value[:10]) if value else None


def normalized_issue(issue):
    fields = issue.get("fields") or {}
    status = fields.get("status") or {}
    status_category = (status.get("statusCategory") or fields.get("statusCategory") or {}).get("name")
    if status_category not in {"To Do", "In Progress", "Done"}:
        raise ValueError(f"{issue.get('key', '<unknown>')}: missing or unsupported status category {status_category!r}")
    created = parse_datetime(fields.get("created"))
    updated = parse_datetime(fields.get("updated"))
    if not created or not updated:
        raise ValueError(f"{issue.get('key', '<unknown>')}: created and updated are required")
    exact_resolution = parse_datetime(fields.get("resolutiondate"))
    effective_resolution = exact_resolution or (updated if status_category == "Done" else None)
    assignee = fields.get("assignee") or {}
    reporter = fields.get("reporter") or {}
    project = fields.get("project") or {}
    return {
        "key": issue["key"],
        "summary": fields.get("summary") or "",
        "status": status.get("name") or status_category,
        "status_category": status_category,
        "created": created,
        "updated": updated,
        "resolution": effective_resolution,
        "has_exact_resolution": exact_resolution is not None,
        "assignee": assignee.get("displayName") or "(Unassigned)",
        "assignee_id": assignee.get("accountId"),
        "reporter": reporter.get("displayName") or "(Unknown)",
        "reporter_id": reporter.get("accountId"),
        "reporter_type": reporter.get("accountType") or "atlassian",
        "project": project.get("key") or "(Unknown)",
        "type": (fields.get("issuetype") or {}).get("name") or "(Unknown)",
        "priority": (fields.get("priority") or {}).get("name") or "(None)",
        "duedate": parse_date(fields.get("duedate")),
    }


def normalize_issues(issues):
    normalized = [normalized_issue(issue) for issue in issues]
    keys = [issue["key"] for issue in normalized]
    duplicates = [key for key, count in Counter(keys).items() if count > 1]
    if duplicates:
        raise ValueError(f"duplicate Jira keys: {', '.join(sorted(duplicates))}")
    return sorted(normalized, key=lambda issue: issue["key"])


def age_days(issue, as_of):
    return max(0, (as_of.date() - issue["created"].date()).days)


def age_bucket(days):
    if days < 7:
        return 0
    if days <= 30:
        return 1
    if days <= 90:
        return 2
    return 3


def cycle_days(issue):
    if not issue["resolution"]:
        return None
    return max(0.0, (issue["resolution"] - issue["created"]).total_seconds() / 86400)


def month_start(value):
    return value.replace(day=1)


def add_month(value):
    return value.replace(year=value.year + 1, month=1) if value.month == 12 else value.replace(month=value.month + 1)


def recent_months(as_of, count=6):
    current = month_start(as_of.date())
    months = [current]
    for _ in range(count - 1):
        previous = current - timedelta(days=1)
        current = month_start(previous)
        months.append(current)
    return list(reversed(months))


def sprint_periods(as_of):
    days = (as_of.date() - SPRINT_ANCHOR).days // 14 * 14
    current = SPRINT_ANCHOR + timedelta(days=days)
    starts = [current - timedelta(days=14 * offset) for offset in reversed(range(7))]
    periods = []
    for start in starts:
        end = min(start + timedelta(days=13), as_of.date())
        periods.append({"start": start, "end": end, "partial": start + timedelta(days=13) > as_of.date()})
    return periods


def in_window(value, start, end):
    if value is None:
        return False
    day = value.date()
    return start <= day <= end


def workload_rows(issues, as_of):
    grouped = defaultdict(lambda: {"done": 0, "wip": 0, "todo": 0, "ages": [0, 0, 0, 0]})
    for issue in issues:
        if not issue["assignee_id"]:
            continue
        row = grouped[issue["assignee"]]
        if issue["status_category"] == "Done":
            row["done"] += 1
        elif issue["status_category"] == "In Progress":
            row["wip"] += 1
        else:
            row["todo"] += 1
            row["ages"][age_bucket(age_days(issue, as_of))] += 1
    rows = []
    for name, values in grouped.items():
        total = values["done"] + values["wip"] + values["todo"]
        rows.append({"name": name, "total": total, **values})
    return sorted(rows, key=lambda row: (-row["total"], row["name"]))


def backlog_history(issues, as_of):
    point = WORKLOAD_START
    history = []
    while point <= as_of.date():
        following = add_month(point)
        through = min(following - timedelta(days=1), as_of.date())
        created_to_date = [issue for issue in issues if issue["created"].date() <= through]
        open_count = sum(
            1 for issue in created_to_date
            if issue["resolution"] is None or issue["resolution"].date() > through
        )
        history.append({
            "month": point,
            "through": through,
            "partial": following - timedelta(days=1) > as_of.date(),
            "created": len(created_to_date),
            "open": open_count,
            "share": (open_count / len(created_to_date) * 100) if created_to_date else 0.0,
        })
        point = following
    return history


def classify_theme(summary):
    value = summary.lower()
    if any(word in value for word in ("migrat", "upgrade", "port to", "arcade")):
        return "Migration"
    if any(word in value for word in ("navigation", "sidebar", "information architecture", "redirect", "structure", "summary.md")):
        return "Docs/IA"
    if any(word in value for word in ("doc gap", "documentation", "document ", "docs for", "docs update")):
        return "Doc gaps"
    if any(word in value for word in ("maintenance", "fix", "audit", "broken", "cleanup", "improve", "update")):
        return "Maintenance"
    return "Other"


def extend_sprint_data(data, baseline):
    extended = dict(baseline)
    last_index = max((int(key[1:]) for key in extended if key.startswith("s")), default=0)
    last_end = SPRINT_ANCHOR + timedelta(days=max(0, last_index - 1) * 14 + 13) if last_index else SPRINT_ANCHOR - timedelta(days=1)
    for sprint in extended.values():
        if sprint.get("range") == "most recent full sprint":
            sprint["range"] = "full sprint"

    new_entries = []
    start = last_end + timedelta(days=1)
    while start <= data["as_of"].date():
        end = min(start + timedelta(days=13), data["as_of"].date())
        partial = end < start + timedelta(days=13)
        last_index += 1
        entry = {"label": sprint_date_label(start, end), "range": "in progress · current snapshot" if partial else "full sprint", "data": {}}
        for person in data["workloads_all"]:
            name = person["name"]
            resolved = added = carried = 0
            ages = [0, 0, 0, 0]
            for issue in data["issues"]:
                if issue["assignee"] != name:
                    continue
                if issue["resolution"] and start <= issue["resolution"].date() <= end:
                    resolved += 1
                if issue["status_category"] == "Done":
                    continue
                created = issue["created"].date()
                if start <= created <= end:
                    added += 1
                elif created < start:
                    carried += 1
                    days = (end - created).days
                    ages[age_bucket(days)] += 1
            entry["data"][name] = [resolved, added, carried, ages]
        new_entries.append((f"s{last_index}", entry))
        start += timedelta(days=14)

    extended.update(new_entries)
    full_keys = [key for key, value in extended.items() if not value["range"].startswith("in progress")]
    if full_keys:
        extended[full_keys[-1]]["range"] = "most recent full sprint"
    return extended


def sprint_date_label(start, end):
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    left = f"{months[start.month - 1]} {start.day:02d}"
    right = f"{months[end.month - 1]} {end.day:02d}"
    if start.year != end.year:
        return f"{left}, {start.year}–{right}, {end.year}"
    if start.month == end.month:
        return f"{months[start.month - 1]} {start.day:02d}–{end.day:02d}, {start.year}"
    return f"{left}–{right}, {end.year}"




def compute_dashboard(raw_issues, as_of, filter_id=FILTER_ID):
    if as_of.tzinfo is None:
        as_of = as_of.replace(tzinfo=timezone.utc)
    as_of = as_of.astimezone(timezone.utc)
    issues = normalize_issues(raw_issues)
    if not issues:
        raise ValueError("Jira filter returned no issues")

    done = [issue for issue in issues if issue["status_category"] == "Done"]
    wip = [issue for issue in issues if issue["status_category"] == "In Progress"]
    todo = [issue for issue in issues if issue["status_category"] == "To Do"]
    open_issues = wip + todo
    projects = sorted({issue["project"] for issue in issues})
    cycles = [cycle_days(issue) for issue in done]
    cycles = [value for value in cycles if value is not None]
    recent_cycles = [
        cycle_days(issue) for issue in done
        if issue["resolution"] and issue["resolution"] >= as_of - timedelta(days=90)
    ]

    periods = sprint_periods(as_of)
    for period in periods:
        period["created"] = sum(in_window(issue["created"], period["start"], period["end"]) for issue in issues)
        period["resolved"] = sum(in_window(issue["resolution"], period["start"], period["end"]) for issue in done)
    completed_periods = [period for period in periods if not period["partial"]][-6:]
    velocities = [period["resolved"] for period in completed_periods]
    average_velocity = statistics.mean(velocities) if velocities else 0.0
    velocity_deviation = statistics.pstdev(velocities) if len(velocities) > 1 else 0.0
    intake = statistics.mean([period["created"] for period in completed_periods]) if completed_periods else 0.0

    monthly = []
    for month in recent_months(as_of):
        following = add_month(month)
        monthly.append({
            "month": month,
            "partial": month == month_start(as_of.date()),
            "created": sum(issue["created"].date() >= month and issue["created"].date() < following for issue in issues),
            "resolved": sum(
                issue["resolution"] and issue["resolution"].date() >= month and issue["resolution"].date() < following
                for issue in done
            ),
        })

    ages = [0, 0, 0, 0]
    for issue in open_issues:
        ages[age_bucket(age_days(issue, as_of))] += 1

    backlog_rows = []
    for issue in sorted(todo, key=lambda item: (age_days(item, as_of), item["key"])):
        days = age_days(issue, as_of)
        backlog_rows.append([
            issue["key"], issue["summary"], issue["assignee"], issue["type"],
            issue["priority"], days, issue["duedate"].isoformat() if issue["duedate"] else None,
        ])

    history = backlog_history(issues, as_of)
    open_count = len(open_issues)
    best_velocity = max(velocities, default=0.0)
    slowest_velocity = min(velocities, default=0.0)

    def eta(pace):
        if pace <= 0:
            return None
        return as_of.date() + timedelta(days=open_count / pace * 14)

    forecasts = {
        "optimistic": {"pace": best_velocity, "date": eta(best_velocity)},
        "likely": {"pace": average_velocity, "date": eta(average_velocity)},
        "conservative": {
            "pace": slowest_velocity,
            "date": None if intake >= slowest_velocity else eta(slowest_velocity),
        },
    }

    team_ids = {issue["assignee_id"] for issue in issues if issue["assignee_id"]}
    reporter_counts = Counter()
    self_filed_themes = Counter()
    for issue in issues:
        if issue["reporter_type"] == "app":
            reporter_counts["Bot/automation"] += 1
        elif issue["reporter_id"] in team_ids:
            reporter_counts["Doc Engineers"] += 1
        else:
            reporter_counts["Engineering"] += 1
        if issue["reporter_id"] and issue["reporter_id"] == issue["assignee_id"]:
            self_filed_themes[classify_theme(issue["summary"])] += 1

    epics = [issue for issue in issues if issue["type"] == "Epic"]
    active_epics = sorted(
        [issue for issue in epics if issue["status_category"] != "Done"],
        key=lambda issue: (issue["project"], issue["key"]),
    )
    workloads_all = workload_rows(issues, as_of)
    workloads_2026 = workload_rows([issue for issue in issues if issue["created"].date() >= WORKLOAD_START], as_of)
    highest_wip = max(workloads_all, key=lambda row: row["wip"], default={"name": "N/A", "wip": 0})
    largest_todo = max(workloads_all, key=lambda row: row["todo"], default={"name": "N/A", "todo": 0})
    top_four = sum(row["total"] for row in workloads_all[:4])
    due_issues = [issue for issue in issues if issue["duedate"]]

    return {
        "as_of": as_of,
        "filter_id": filter_id,
        "issues": issues,
        "total": len(issues),
        "project_count": len(projects),
        "done": len(done),
        "wip": len(wip),
        "todo": len(todo),
        "open": open_count,
        "resolved_30d": sum(issue["resolution"] and issue["resolution"] >= as_of - timedelta(days=30) for issue in done),
        "median_cycle": statistics.median(cycles) if cycles else 0.0,
        "average_cycle": statistics.mean(cycles) if cycles else 0.0,
        "average_cycle_90d": statistics.mean(recent_cycles) if recent_cycles else 0.0,
        "aged_open": sum(age_days(issue, as_of) > 90 for issue in open_issues),
        "age_counts": ages,
        "monthly": monthly,
        "periods": periods,
        "completed_periods": completed_periods,
        "average_velocity": average_velocity,
        "velocity_deviation": velocity_deviation,
        "intake": intake,
        "intake_ratio": intake / average_velocity if average_velocity else 0.0,
        "history": history,
        "backlog_rows": backlog_rows,
        "project_counts": Counter(issue["project"] for issue in open_issues),
        "priority_counts": Counter(issue["priority"] for issue in open_issues),
        "type_counts": Counter(issue["type"] for issue in issues),
        "workloads_all": workloads_all,
        "workloads_2026": workloads_2026,
        "reporter_counts": reporter_counts,
        "self_filed_themes": self_filed_themes,
        "self_filed_total": sum(self_filed_themes.values()),
        "epic_count": len(epics),
        "active_epics": active_epics,
        "forecasts": forecasts,
        "highest_wip": highest_wip,
        "largest_todo": largest_todo,
        "top_four": top_four,
        "top_four_share": top_four / len(issues) * 100,
        "due_count": len(due_issues),
        "overdue_open": sum(issue["duedate"] < as_of.date() and issue["status_category"] != "Done" for issue in due_issues),
        "missing_resolution": sum(not issue["has_exact_resolution"] for issue in done),
    }
