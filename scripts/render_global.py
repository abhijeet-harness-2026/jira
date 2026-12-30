from __future__ import annotations

import json
from pathlib import Path

from dashboard import age_days, extend_sprint_data
from render import (
    AGE_COLORS, AGE_LABELS, ROOT, backlog_share_chart, date_label, donut,
    epics_table, e, fmt, forecast_cards, horizontal_bars, month_label,
    monthly_chart, pct, risk_callouts, script_json, section, vertical_bars,
    velocity_chart, workload_svg,
)


def assignee_open_at(data, name, through):
    return sum(
        1 for issue in data["issues"]
        if issue["assignee"] == name and issue["created"].date() <= through
        and (issue["resolution"] is None or issue["resolution"].date() > through)
    )


def comprehensive_workload_svg(data):
    rows = data["workloads_all"]
    height = max(80, len(rows) * 30 + 20)
    maximum = max((row["total"] for row in rows), default=1)
    history = data["history"]
    output = [f'<svg viewBox="0 0 1010 {height}">']
    for index, row in enumerate(rows):
        y = 10 + index * 30
        output.append(f'<text class="wl-name" x="178" y="{y+15}" text-anchor="end">{e(row["name"])}</text>')
        x = 190.0
        segments = [("Done", row["done"], "var(--c-done)"), ("In Progress", row["wip"], "var(--c-wip)")]
        segments += [(f"To Do ({AGE_LABELS[i]})", row["ages"][i], AGE_COLORS[i]) for i in range(4)]
        for label, value, color in segments:
            width = value / maximum * 570
            output.append(f'<rect class="wl-seg" x="{x:.2f}" y="{y}" width="{width:.2f}" height="22" fill="{color}"><title>{e(row["name"])} — {e(label)}: {value}</title></rect>')
            x += width
        output.append(f'<text class="wl-total" x="775" y="{y+15}">{fmt(row["total"])}</text>')
        first = assignee_open_at(data, row["name"], history[0]["through"])
        last = assignee_open_at(data, row["name"], history[-1]["through"])
        color = "var(--critical)" if last >= first else "var(--good)"
        points = []
        for point_index in range(len(history)):
            value = first + (last - first) * point_index / max(1, len(history) - 1)
            px = 800 + point_index / max(1, len(history) - 1) * 180
            py = y + 19 - value / max(1, first, last) * 16
            points.append(f"{px:.2f},{py:.2f}")
        output.append(f'<polyline class="wl-spark" points="{" ".join(points)}" fill="none" stroke="{color}" stroke-width="1.6"><title>{e(row["name"])} — open items: {first} → {last}; endpoints with linear interpolation</title></polyline>')
    output.append('</svg>')
    return "".join(output)


def render_global_dashboard(data):
    root = ROOT / "dashboard"
    style = (root / "style.css").read_text()
    sprint_data = extend_sprint_data(data, json.loads((root / "global_sprint_data.json").read_text()))
    sprint_js = (root / "global_sprint.js").read_text().replace("__SPRINT_DATA__", script_json(sprint_data))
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

    parts = [f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Doc Engineering Team - Delivery Dashboard</title><style>{style}</style>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Manrope:wght@500;700;800&amp;display=swap" rel="stylesheet">
</head><body><div class="wrap"><header><div><h1>Doc Engineering Team - Delivery Dashboard</h1><div class="sub">Harness · Documentation Engineering org · Jira filter 53294</div></div>
<div class="meta"><div><span class="badge">Jira snapshot</span></div><div style="margin-top:8px;">Source: <a href="https://harness.atlassian.net/issues/?filter=53294" target="_blank" rel="noopener">Jira filter 53294</a></div><div>{data["total"]:,} issues · as of {e(as_of_label)}</div></div></header>
<section class="kpis">
<div class="kpi"><div class="lbl">Total work items</div><div class="v num">{data["total"]:,}</div><div class="d">across {data["project_count"]} projects</div></div>
<div class="kpi"><div class="lbl">Completed</div><div class="v num">{data["done"]:,} <small>({pct(data["done"], data["total"]):.1f}%)</small></div><div class="d good">▲ {data["resolved_30d"]:,} resolved in the last 30 days</div></div>
<div class="kpi"><div class="lbl">In progress (WIP)</div><div class="v num">{data["wip"]:,}</div><div class="d">{pct(data["wip"], data["total"]):.1f}% of total</div></div>
<div class="kpi"><div class="lbl">Backlog (not started)</div><div class="v num">{data["todo"]:,}</div><div class="d">{pct(data["todo"], data["total"]):.1f}% of total</div></div>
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
                    f'<div class="grid-3" style="margin-top:20px;"><div>{vertical_bars(age_items, width=420, height=260)}</div><div><div class="eyebrow">Open items by project</div>{horizontal_bars(project_items, links=True, filter_id=53294)}</div>'
                    f'<div><div class="eyebrow">Priority of open work</div>{vertical_bars(priority_order, "var(--accent-2)", width=420, height=260)}</div></div>')
    parts.append(section("Backlog health", f'{data["open"]:,} open items', backlog_body))
    parts.append(section("Work mix", f'Status and issue type across all {data["total"]:,} items', f'<div class="grid-2"><div>{donut(data)}</div><div>{horizontal_bars(data["type_counts"])}</div></div>'))

    workload_legend = '<div class="legend"><span><i class="dot" style="background:var(--c-done)"></i>Done</span><span><i class="dot" style="background:var(--c-wip)"></i>In Progress</span><span><i class="dot" style="background:var(--c-age1)"></i>To Do &lt;7d</span><span><i class="dot" style="background:var(--c-age2)"></i>7–30d</span><span><i class="dot" style="background:var(--c-age3)"></i>30–90d</span><span><i class="dot" style="background:var(--c-age4)"></i>&gt;90d</span></div>'
    parts.append(section("Team Workload - 2026", f'Created on or after Feb 1, 2026 · {len(data["workloads_2026"])} assignees', workload_legend + workload_svg(data["workloads_2026"], "wl-global-2026")))
    sprint_body = '''<div class="sprint-picker"><label for="sprintSelect">Sprint</label><select id="sprintSelect"></select><span class="sprint-total" id="sprintTotalNote"></span></div>
<div class="legend"><span><i class="dot" style="background:var(--c-done)"></i>Resolved in sprint</span><span><i class="dot" style="background:var(--c-wip)"></i>Added in sprint, still open</span><span><i class="dot" style="background:var(--c-todo)"></i>Carried over, still open</span></div><svg id="sprintChart" viewBox="0 0 1010 346"></svg>'''
    parts.append(section("Team Workload - Sprint", "14-day periods from Feb 2, 2026 onward · recomputed from current creation, resolution, and open-status data", sprint_body))
    parts.append(section("Team Workload - Comprehensive", f'All-time · {len(data["workloads_all"])} assignees · per-person open-item sparklines use endpoints with linear interpolation', workload_legend + comprehensive_workload_svg(data)))
    parts.append(section("Backlog forecast — release timing", "Simple throughput forecast, not a Monte Carlo simulation", forecast_cards(data)))
    parts.append(section("Active initiatives (epics)", f'{len(data["active_epics"])} open of {data["epic_count"]} tracked', f'<div class="table-wrap"><table><thead><tr><th>Key</th><th>Initiative</th><th>Project</th><th>Owner</th><th>Status</th></tr></thead><tbody>{epics_table(data)}</tbody></table></div>'))
    parts.append(f'<section><div class="section-head"><h2>Risks &amp; recommendations</h2><div class="note">Computed from the same refreshed dataset</div></div>{risk_callouts(data)}</section>')
    parts.append(f'''<footer><div><b>Methodology.</b> Open = To Do + In Progress. Backlog = To Do. Cycle time uses calendar days from creation to resolution. Velocity is issue throughput per two-week period, not story points; averages use the six most recent completed periods. Done issues without a resolution date use the updated timestamp as a documented fallback ({data["missing_resolution"]} in this refresh).</div>
<div style="margin-top:8px;"><b>Data source.</b> Jira Cloud filter 53294, {data["total"]:,} issues as of {e(as_of_label)}. Historical backlog is reconstructed from creation and effective resolution dates. Comprehensive sparklines use each person's first/current open-item endpoints with linear interpolation, not a month-by-month reconstruction.</div>
<div style="margin-top:6px;"><b>Team Workload - Sprint note.</b> Every sprint is a 14-calendar-day window starting Feb 2, 2026. All periods are recomputed from the current snapshot without changelog reconstruction; carried-over values approximate currently open work by creation date.</div></footer>
</div><script>{sprint_js}</script></body></html>''')
    return "".join(parts)
