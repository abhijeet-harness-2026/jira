from __future__ import annotations

import json
import math
from datetime import date
from html import escape
from pathlib import Path
from urllib.parse import quote

from dashboard import extend_sprint_data

ROOT = Path(__file__).resolve().parents[1]
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
AGE_COLORS = ("var(--c-age1)", "var(--c-age2)", "var(--c-age3)", "var(--c-age4)")
AGE_LABELS = ("<7d", "7-30d", "30-90d", ">90d")


def e(value):
    return escape(str(value), quote=True)


def fmt(value):
    return f"{value:,.0f}"


def pct(value, total):
    return value / total * 100 if total else 0.0


def date_label(value):
    return f"{MONTHS[value.month - 1]} {value.day}, {value.year}"


def month_label(value, partial=False):
    return f"{MONTHS[value.month - 1]}{'*' if partial else ''}"


def script_json(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            .replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def grid_lines(maximum, width=860, height=300, left=50, right=20, top=20, bottom=40, divisions=4):
    plot_width = width - left - right
    plot_height = height - top - bottom
    output = []
    for index in range(divisions + 1):
        y = top + plot_height - index / divisions * plot_height
        value = maximum * index / divisions
        output.append(f'<line class="grid" x1="{left}" y1="{y:.2f}" x2="{width-right}" y2="{y:.2f}"/>')
        output.append(f'<text class="axis-label" x="{left-8}" y="{y+4:.2f}" text-anchor="end">{fmt(value)}</text>')
    return "".join(output)


def monthly_chart(rows):
    width, height, left, top, bottom = 860, 300, 50, 20, 40
    maximum = max(1, max(max(row["created"], row["resolved"]) for row in rows))
    plot_width = width - left - 20
    plot_height = height - top - bottom
    group_width = plot_width / len(rows)
    output = [f'<svg viewBox="0 0 {width} {height}">', grid_lines(maximum)]
    for index, row in enumerate(rows):
        center = left + (index + 0.5) * group_width
        created_height = row["created"] / maximum * plot_height
        resolved_height = row["resolved"] / maximum * plot_height
        output.append(f'<rect class="bar bar-created" x="{center-25:.2f}" y="{top+plot_height-created_height:.2f}" width="22" height="{created_height:.2f}" rx="3"><title>{e(month_label(row["month"]))} Created: {row["created"]}</title></rect>')
        output.append(f'<rect class="bar bar-resolved" x="{center+3:.2f}" y="{top+plot_height-resolved_height:.2f}" width="22" height="{resolved_height:.2f}" rx="3"><title>{e(month_label(row["month"]))} Resolved: {row["resolved"]}</title></rect>')
        output.append(f'<text class="axis-label" x="{center:.2f}" y="280" text-anchor="middle">{e(month_label(row["month"], row["partial"]))}</text>')
        output.append(f'<text class="val-label" x="{center-14:.2f}" y="{top+plot_height-created_height-7:.2f}" text-anchor="middle">{row["created"]}</text>')
        output.append(f'<text class="val-label" x="{center+14:.2f}" y="{top+plot_height-resolved_height-7:.2f}" text-anchor="middle">{row["resolved"]}</text>')
    output.append('</svg>')
    return "".join(output)


def period_label(period):
    start, end = period["start"], period["end"]
    left = f"{MONTHS[start.month-1]} {start.day:02d}"
    right = f"{MONTHS[end.month-1]} {end.day:02d}"
    return f"{left}–{right}{'*' if period['partial'] else ''}"


def velocity_chart(data):
    rows = data["periods"]
    width, height, left, top, bottom = 860, 300, 50, 20, 40
    maximum = max(1, max(row["resolved"] for row in rows), data["average_velocity"])
    plot_width = width - left - 20
    plot_height = height - top - bottom
    step = plot_width / len(rows)
    output = [f'<svg viewBox="0 0 {width} {height}">', grid_lines(maximum)]
    for index, row in enumerate(rows):
        center = left + (index + 0.5) * step
        bar_height = row["resolved"] / maximum * plot_height
        css = "bar-vel-partial" if row["partial"] else "bar-vel"
        output.append(f'<rect class="bar {css}" x="{center-20:.2f}" y="{top+plot_height-bar_height:.2f}" width="40" height="{bar_height:.2f}" rx="4"><title>{e(period_label(row))}: {row["resolved"]} resolved</title></rect>')
        output.append(f'<text class="val-label" x="{center:.2f}" y="{top+plot_height-bar_height-7:.2f}" text-anchor="middle">{row["resolved"]}</text>')
        output.append(f'<text class="axis-label" x="{center:.2f}" y="280" text-anchor="middle">{e(period_label(row))}</text>')
    average_y = top + plot_height - data["average_velocity"] / maximum * plot_height
    output.append(f'<line x1="{left}" y1="{average_y:.2f}" x2="840" y2="{average_y:.2f}" class="avg-line"/>')
    output.append(f'<text class="avg-label" x="840" y="{average_y-6:.2f}" text-anchor="end">avg {data["average_velocity"]:.1f}/sprint</text>')
    output.append('</svg>')
    return "".join(output)


def backlog_share_chart(rows):
    width, height, left, top, bottom = 700, 125, 40, 15, 30
    maximum = max(30.0, max(row["share"] for row in rows))
    plot_width = width - left - 20
    plot_height = height - top - bottom
    output = [f'<svg viewBox="0 0 {width} {height}">']
    for value in (0, 10, 20, 30):
        y = top + plot_height - value / maximum * plot_height
        output.append(f'<line class="grid" x1="{left}" y1="{y:.2f}" x2="680" y2="{y:.2f}"/>')
        output.append(f'<text class="axis-label" x="32" y="{y+4:.2f}" text-anchor="end">{value}%</text>')
    points = []
    for index, row in enumerate(rows):
        x = left + index / max(1, len(rows) - 1) * plot_width
        y = top + plot_height - row["share"] / maximum * plot_height
        points.append(f"{x:.2f},{y:.2f}")
    output.append(f'<polyline points="{" ".join(points)}" fill="none" stroke="var(--accent)" stroke-width="2"/>')
    for index, row in enumerate(rows):
        x = left + index / max(1, len(rows) - 1) * plot_width
        y = top + plot_height - row["share"] / maximum * plot_height
        output.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3" fill="var(--accent)"><title>{e(month_label(row["month"], row["partial"]))}: {row["share"]:.1f}% open ({row["open"]} of {row["created"]})</title></circle>')
        output.append(f'<text class="val-label" x="{x:.2f}" y="{y-8:.2f}" text-anchor="middle">{row["share"]:.1f}</text>')
        output.append(f'<text class="axis-label" x="{x:.2f}" y="116" text-anchor="middle">{e(month_label(row["month"], row["partial"]))}</text>')
    output.append('</svg>')
    return "".join(output)


def vertical_bars(items, color=None, width=860, height=300):
    left, top, bottom = 50, 20, 40
    maximum = max(1, max(item[1] for item in items))
    plot_width = width - left - 20
    plot_height = height - top - bottom
    step = plot_width / len(items)
    output = [f'<svg viewBox="0 0 {width} {height}">', grid_lines(maximum, width, height, left, 20, top, bottom)]
    for index, item in enumerate(items):
        label, value = item[:2]
        item_color = item[2] if len(item) > 2 else color or "var(--accent)"
        center = left + (index + 0.5) * step
        bar_height = value / maximum * plot_height
        output.append(f'<rect class="bar" x="{center-14:.2f}" y="{top+plot_height-bar_height:.2f}" width="28" height="{bar_height:.2f}" rx="4" fill="{e(item_color)}"><title>{e(label)}: {value}</title></rect>')
        output.append(f'<text class="val-label" x="{center:.2f}" y="{top+plot_height-bar_height-7:.2f}" text-anchor="middle">{fmt(value)}</text>')
        output.append(f'<text class="axis-label" x="{center:.2f}" y="{height-12}" text-anchor="middle">{e(label)}</text>')
    output.append('</svg>')
    return "".join(output)


def horizontal_bars(counts, total=None, links=False, filter_id=48705):
    rows = counts.most_common() if hasattr(counts, "most_common") else list(counts)
    maximum = max((value for _, value in rows), default=1)
    output = []
    for label, value in rows:
        width = value / maximum * 100
        content = (f'<div class="hbar-label">{e(label)}</div><div class="hbar-track"><div class="hbar-fill" style="width:{width:.1f}%;background:var(--accent)"></div></div>'
                   f'<div class="hbar-val">{fmt(value)}</div>')
        if links:
            jql = f'filter = {filter_id} AND project = {label} AND statusCategory != Done'
            href = f'https://harness.atlassian.net/issues/?jql={quote(jql)}'
            output.append(f'<a class="hbar-row" href="{e(href)}" target="_blank" rel="noopener">{content}</a>')
        else:
            output.append(f'<div class="hbar-row">{content}</div>')
    return "".join(output)


def donut(data):
    entries = [("Done", data["done"], "var(--c-done)"), ("In Progress", data["wip"], "var(--c-wip)"), ("Not Started", data["todo"], "var(--c-todo)")]
    output = ['<div class="donut-wrap"><svg viewBox="0 0 260 260"><circle cx="130" cy="130" r="82" fill="none" stroke="var(--surface-2)" stroke-width="38"/>']
    offset = 0.0
    for label, value, color in entries:
        share = pct(value, data["total"])
        output.append(f'<circle cx="130" cy="130" r="82" fill="none" stroke="{color}" stroke-width="38" pathLength="100" stroke-dasharray="{share:.5f} {100-share:.5f}" stroke-dashoffset="{-offset:.5f}" transform="rotate(-90 130 130)"><title>{e(label)}: {value} ({share:.1f}%)</title></circle>')
        offset += share
    output.append(f'<text x="130" y="124" text-anchor="middle" class="donut-big">{fmt(data["total"])}</text><text x="130" y="146" text-anchor="middle" class="donut-sub">work items</text></svg><div class="donut-legend">')
    for label, value, color in entries:
        output.append(f'<div class="dl-row"><span class="dl-left"><i class="dot" style="background:{color}"></i>{e(label)}</span><span class="dl-right">{fmt(value)}<span class="dl-pct">{pct(value, data["total"]):.1f}%</span></span></div>')
    output.append('</div></div>')
    return "".join(output)


def workload_svg(rows, element_id, hidden=False):
    height = max(80, len(rows) * 30 + 20)
    maximum = max((row["total"] for row in rows), default=1)
    hidden_attr = ' style="display:none"' if hidden else ''
    output = [f'<svg id="{element_id}" viewBox="0 0 1010 {height}"{hidden_attr}>']
    for index, row in enumerate(rows):
        y = 10 + index * 30
        output.append(f'<text class="wl-name" x="178" y="{y+15}" text-anchor="end">{e(row["name"])}</text>')
        x = 190.0
        segments = [("Done", row["done"], "var(--c-done)"), ("In Progress", row["wip"], "var(--c-wip)")]
        segments += [(f"To Do ({AGE_LABELS[i]})", row["ages"][i], AGE_COLORS[i]) for i in range(4)]
        for label, value, color in segments:
            width = value / maximum * 720
            output.append(f'<rect class="wl-seg" x="{x:.2f}" y="{y}" width="{width:.2f}" height="22" fill="{color}"><title>{e(row["name"])} — {e(label)}: {value}</title></rect>')
            x += width
        output.append(f'<text class="wl-total" x="958" y="{y+15}">{fmt(row["total"])}</text>')
    output.append('</svg>')
    return "".join(output)


def forecast_cards(data):
    cards = [("optimistic", "Optimistic", "Best recent sprint"), ("likely", "Likely", "6-sprint average"), ("conservative", "Conservative", "Slowest recent sprint")]
    output = ['<div class="forecast-grid">']
    for key, label, assumption in cards:
        item = data["forecasts"][key]
        value = date_label(item["date"]) if item["date"] else "No clear date"
        note = f"{item['pace']:.1f} items / 2 weeks"
        if key == "conservative" and not item["date"]:
            note += "; intake is not below this pace"
        output.append(f'<div class="fcard {key}"><div class="flabel">{label}</div><div class="fdate">{e(value)}</div><div class="fsub">{e(note)}</div><div class="fassum">{e(assumption)} · fixed current scope</div></div>')
    output.append('</div>')
    return "".join(output)


def risk_callouts(data):
    aged_share = pct(data["aged_open"], data["open"])
    todo_share = pct(data["largest_todo"]["todo"], data["todo"])
    callouts = [
        ("critical", "Backlog", f'{data["aged_open"]} open items aged past 90 days — {aged_share:.1f}% of the open queue',
         "Review old items by project and close, reprioritize, or explicitly deprioritize stale work."),
        ("warning", "Intake", f'New work is arriving at about {data["intake_ratio"]:.2f}x the pace it is resolved',
         f'Recent completed periods average {data["intake"]:.1f} created and {data["average_velocity"]:.1f} resolved items.'),
        ("warning", "WIP", f'{data["highest_wip"]["name"]} carries the most concurrent work: {data["highest_wip"]["wip"]} items',
         "Review WIP limits and context-switching risk for the most heavily loaded assignees."),
        ("critical", "Concentration", f'Top 4 assignees hold {data["top_four_share"]:.1f}% of tracked work',
         f'They account for {data["top_four"]:,} of {data["total"]:,} items; review ownership concentration and bus-factor risk.'),
        ("", "Queue", f'{data["largest_todo"]["name"]} holds the largest to-do queue: {data["largest_todo"]["todo"]} items',
         f'This is {todo_share:.1f}% of the team backlog; confirm that assignment reflects current priority.'),
        ("warning", "Due dates", f'{data["due_count"]} issues have a due date; {data["overdue_open"]} open items are overdue',
         f'Due-date coverage is {pct(data["due_count"], data["total"]):.2f}%, so age is a more representative risk signal.'),
        ("", "Process", "Sprints are not consistently tagged on issues",
         "Velocity uses two-week calendar windows rather than Jira sprint commitment data."),
    ]
    return '<div class="callouts">' + "".join(
        f'<div class="callout {css}"><div class="ctitle"><span class="ctag">{e(tag)}</span>{e(title)}</div><p>{e(body)}</p></div>'
        for css, tag, title, body in callouts
    ) + '</div>'


def epics_table(data):
    rows = []
    for issue in data["active_epics"]:
        rows.append(f'<tr><td class="key">{e(issue["key"])}</td><td>{e(issue["summary"])}</td><td><span class="proj-tag">{e(issue["project"])}</span></td><td class="owner">{e(issue["assignee"])}</td><td><span class="pill pill-todo">{e(issue["status"])}</span></td></tr>')
    return "".join(rows)


def section(title, note, body):
    return f'<section><div class="section-head"><h2>{e(title)}</h2><div class="note">{e(note)}</div></div><div class="panel">{body}</div></section>'


def render_dashboard(data):
    root = ROOT / "dashboard"
    style = (root / "style.css").read_text()
    sprint_data = extend_sprint_data(data, json.loads((root / "sprint_data.json").read_text()))
    sprint_js = (root / "sprint.js").read_text().replace("__SPRINT_DATA__", script_json(sprint_data))
    backlog_js = (root / "backlog.js").read_text().replace("__ROWS__", script_json(data["backlog_rows"]))
    workload_js = (root / "workload.js").read_text()
    as_of_label = date_label(data["as_of"].date())
    first_month = data["monthly"][0]["month"]
    latest_history = data["history"][-1]
    oldest_history = data["history"][0]
    age_items = [(AGE_LABELS[index], value, AGE_COLORS[index]) for index, value in enumerate(data["age_counts"])]
    backlog_bars = []
    for index, row in enumerate(data["history"]):
        color = "var(--accent)" if index == 0 else ("var(--critical)" if row["open"] >= data["history"][index-1]["open"] else "var(--good)")
        backlog_bars.append((month_label(row["month"], row["partial"]), row["open"], color))
    project_items = data["project_counts"].most_common(8)
    remaining_projects = sum(data["project_counts"].values()) - sum(value for _, value in project_items)
    if remaining_projects:
        project_items.append((f'Other ({max(0, len(data["project_counts"])-8)})', remaining_projects))
    priority_order = sorted(data["priority_counts"].items(), key=lambda item: item[0])
    themes = data["self_filed_themes"].most_common()

    parts = [f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Doc Squad Dashboard</title><style>{style}</style>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Manrope:wght@500;700;800&amp;display=swap" rel="stylesheet">
</head><body><div class="wrap">
<header><div><h1>Doc Squad Dashboard</h1><div class="sub">Harness · Documentation Engineering org · Jira filter 48705</div></div>
<div class="meta"><div><span class="badge">Jira snapshot</span></div><div style="margin-top:8px;">Source: <a href="https://harness.atlassian.net/issues/?filter=48705" target="_blank" rel="noopener">Jira filter 48705</a></div><div>{data["total"]:,} issues · as of {e(as_of_label)}</div></div></header>
<section class="kpis">
<div class="kpi"><div class="lbl">Total work items</div><div class="v num">{data["total"]:,}</div><div class="d">across {data["project_count"]} projects</div></div>
<div class="kpi"><div class="lbl">Completed</div><div class="v num">{data["done"]:,} <small>({pct(data["done"], data["total"]):.1f}%)</small></div><div class="d good">▲ {data["resolved_30d"]:,} resolved in the last 30 days</div></div>
<div class="kpi"><div class="lbl">In progress (WIP)</div><div class="v num">{data["wip"]:,}</div><div class="d">{pct(data["wip"], data["total"]):.1f}% of total</div></div>
<a class="kpi" href="#backlog-tracker"><div class="lbl">Backlog (not started)</div><div class="v num">{data["todo"]:,}</div><div class="d">{pct(data["todo"], data["total"]):.1f}% of total</div><div class="d link">→ View backlog tracker</div></a>
<div class="kpi"><div class="lbl"><span class="hint" title="Calendar days from issue creation to resolution">Median cycle time</span></div><div class="v num">{data["median_cycle"]:.1f}<small> days</small></div><div class="d warn">{data["average_cycle_90d"]:.2f}d 90-day avg vs. {data["average_cycle"]:.2f}d lifetime mean</div></div>
<div class="kpi"><div class="lbl">Aged backlog &gt;90d</div><div class="v num">{data["aged_open"]:,}</div><div class="d warn">{pct(data["aged_open"], data["open"]):.1f}% of {data["open"]:,} open items</div></div>
<div class="kpi"><div class="lbl">Avg sprint velocity</div><div class="v num">{data["average_velocity"]:.1f}<small> items</small></div><div class="d">σ {data["velocity_deviation"]:.1f}</div></div>
<div class="kpi"><div class="lbl">Backlog clear ETA</div><div class="v num" style="font-size:20px;">{e(date_label(data["forecasts"]["likely"]["date"]) if data["forecasts"]["likely"]["date"] else "No clear date")}</div><div class="d">likely case · optimistic {e(date_label(data["forecasts"]["optimistic"]["date"]) if data["forecasts"]["optimistic"]["date"] else "none")}</div></div>
</section>''']

    parts.append(section("Delivery trend — created vs. resolved", f'Last 6 months ({month_label(first_month)}–{month_label(data["monthly"][-1]["month"], True)}; current month partial)', monthly_chart(data["monthly"]) + '<div class="legend"><span><i class="dot" style="background:var(--c-created)"></i>Created</span><span><i class="dot" style="background:var(--c-resolved)"></i>Resolved</span></div>'))
    parts.append(section("Sprint velocity", "Issue throughput per two-week calendar window; current period excluded from average", velocity_chart(data)))
    backlog_body = (f'<div class="eyebrow">Backlog share trend — since Feb {oldest_history["month"].year}</div><div style="font-size:28px;font-weight:800;">{latest_history["share"]:.1f}%</div>'
                    f'<div class="d good">{latest_history["share"]-oldest_history["share"]:+.1f} pts since Feb {oldest_history["month"].year}</div>{backlog_share_chart(data["history"])}'
                    f'<div class="eyebrow" style="margin-top:24px;">Backlog size — absolute open items</div>{vertical_bars(backlog_bars)}'
                    f'<div class="grid-3" style="margin-top:20px;"><div>{vertical_bars(age_items, width=420, height=260)}</div><div><div class="eyebrow">Open items by project</div>{horizontal_bars(project_items, links=True)}</div>'
                    f'<div><div class="eyebrow">Priority of open work</div>{vertical_bars(priority_order, "var(--accent-2)", width=420, height=260)}</div></div>')
    parts.append(section("Backlog health", f'{data["open"]:,} open items', backlog_body))
    parts.append(section("Work mix", f'Status and issue type across all {data["total"]:,} items', f'<div class="grid-2"><div>{donut(data)}</div><div>{horizontal_bars(data["type_counts"])}</div></div>'))
    reporter_body = f'<div class="grid-2"><div><div class="eyebrow">Reporter team</div>{horizontal_bars(data["reporter_counts"])}</div><div><div class="eyebrow">Self-filed themes · approximate keyword classification · {data["self_filed_total"]:,} items</div>{horizontal_bars(themes)}</div></div>'
    parts.append(section("Reporter mix", f'All {data["total"]:,} items · recomputed from reporter accountType and assignee overlap', reporter_body))

    workload_body = '''<div class="wl-toggle"><button class="wl-toggle-btn active" data-wl="2026" onclick="wlShow('2026')">2026 since Feb 1</button><button class="wl-toggle-btn" data-wl="all" onclick="wlShow('all')">All-time</button></div>
<div class="legend"><span><i class="dot" style="background:var(--c-done)"></i>Done</span><span><i class="dot" style="background:var(--c-wip)"></i>In Progress</span><span><i class="dot" style="background:var(--c-age1)"></i>To Do &lt;7d</span><span><i class="dot" style="background:var(--c-age2)"></i>7–30d</span><span><i class="dot" style="background:var(--c-age3)"></i>30–90d</span><span><i class="dot" style="background:var(--c-age4)"></i>&gt;90d</span></div>'''
    workload_body += workload_svg(data["workloads_2026"], "wl-2026") + workload_svg(data["workloads_all"], "wl-all", hidden=True)
    parts.append(section("Team Workload", f'{len(data["workloads_all"])} assignees · toggle reporting period', workload_body))

    sprint_body = '''<div class="sprint-picker"><label for="sprintSelect">Sprint</label><select id="sprintSelect"></select><span class="sprint-total" id="sprintTotalNote"></span></div>
<div class="legend"><span><i class="dot" style="background:var(--c-done)"></i>Resolved in sprint</span><span><i class="dot" style="background:var(--c-wip)"></i>Added in sprint, still open</span><span><i class="dot" style="background:var(--c-todo)"></i>Carried over, still open</span></div><svg id="sprintChart" viewBox="0 0 1010 346"></svg>'''
    parts.append(section("Team Workload - Sprint", "14-day periods from Feb 2, 2026 onward · recomputed from current creation, resolution, and open-status data", sprint_body))
    parts.append(section("Backlog forecast — release timing", "Simple throughput forecast, not a Monte Carlo simulation", forecast_cards(data)))

    tracker = f'''<section id="backlog-tracker"><div class="section-head"><h2>Backlog Tracker</h2><div class="note">{data["todo"]} open "To Do" items, assigned across the team · sortable and searchable</div></div><div class="panel">
<div class="bt-cards" id="btCards"></div><div class="bt-toolbar"><input id="btSearch" class="bt-search" type="text" placeholder="Search key, summary, assignee…" aria-label="Search backlog"><button id="btClear" class="bt-clear" hidden>Clear assignee filter ×</button><span class="bt-count" id="btCount"></span></div>
<div class="bt-tablewrap"><table><thead><tr><th data-sort="0">Key</th><th data-sort="1">Summary</th><th data-sort="2">Assignee</th><th data-sort="3">Type</th><th data-sort="4">Priority</th><th data-sort="5">Age</th><th data-sort="6">Due</th></tr></thead><tbody id="btBody"></tbody></table></div></div></section>'''
    parts.append(tracker)
    parts.append(section("Active initiatives (epics)", f'{len(data["active_epics"])} open of {data["epic_count"]} tracked', f'<div class="table-wrap"><table><thead><tr><th>Key</th><th>Initiative</th><th>Project</th><th>Owner</th><th>Status</th></tr></thead><tbody>{epics_table(data)}</tbody></table></div>'))
    parts.append(f'<section><div class="section-head"><h2>Risks &amp; recommendations</h2><div class="note">Computed from the same refreshed dataset</div></div>{risk_callouts(data)}</section>')

    parts.append(f'''<footer><div><b>Methodology.</b> Open = To Do + In Progress. Backlog = To Do. Cycle time uses calendar days from creation to resolution. Velocity is issue throughput per two-week period, not story points; averages use the six most recent completed periods. Done issues without a resolution date use the updated timestamp as a documented fallback ({data["missing_resolution"]} in this refresh).</div>
<div style="margin-top:8px;"><b>Data source.</b> Jira Cloud filter 48705, {data["total"]:,} issues as of {e(as_of_label)}. Historical backlog is reconstructed from creation and effective resolution dates. Reporter themes use an approximate keyword classifier and are not hand-reviewed.</div>
<div style="margin-top:6px;"><b>Team Workload - Sprint note.</b> Every sprint is a 14-calendar-day window starting Feb 2, 2026. All periods are recomputed from the current snapshot without changelog reconstruction; carried-over values approximate currently open work by creation date.</div></footer>
</div><script>{workload_js}</script><script>{sprint_js}</script><script>{backlog_js}</script></body></html>''')
    return "".join(parts)
