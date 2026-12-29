#!/usr/bin/env python3
import argparse
import json
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def validate(path, require_as_of=None, dashboard="doc-squad"):
    text = path.read_text()
    errors = []
    row_count = None
    if "__ROWS__" in text or "__SPRINT_DATA__" in text or "__DATA_JSON__" in text:
        errors.append("unreplaced template placeholder")
    expected_filter = {"doc-squad": "48705", "global-team": "53294"}.get(dashboard)
    if expected_filter and f"filter {expected_filter}" not in text and f"filter={expected_filter}" not in text:
        errors.append(f"Jira filter {expected_filter} is not referenced")
    if dashboard == "hdh" and "const DATA = " not in text:
        errors.append("embedded HDH DATA literal not found")

    if dashboard == "doc-squad":
        try:
            marker = "var ROWS = "
            position = text.index(marker) + len(marker)
            rows, _ = json.JSONDecoder().raw_decode(text[position:])
            if any(len(row) != 7 for row in rows):
                errors.append("one or more Backlog Tracker rows do not have seven fields")
            kpi = re.search(r'Backlog \(not started\)</div>\s*<div class="v num">([\d,]+)</div>', text)
            if not kpi:
                errors.append("Backlog KPI not found")
            elif int(kpi.group(1).replace(",", "")) != len(rows):
                errors.append(f"Backlog KPI {kpi.group(1)} != ROWS length {len(rows)}")
            if f'{len(rows)} open "To Do" items' not in text:
                errors.append("Backlog Tracker note does not match ROWS length")
            row_count = len(rows)
        except (ValueError, json.JSONDecodeError) as error:
            errors.append(f"cannot parse Backlog Tracker ROWS: {error}")

    scripts = re.findall(r"<script\b[^>]*>(.*?)</script>", text, re.I | re.S)
    for index, script in enumerate(scripts, 1):
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as handle:
            handle.write(script)
            temporary = handle.name
        result = subprocess.run(["node", "--check", temporary], capture_output=True, text=True)
        Path(temporary).unlink()
        if result.returncode:
            errors.append(f"script {index} failed node --check: {result.stderr.strip()}")

    svgs = re.findall(r"<svg\b[^>]*>.*?</svg>", text, re.I | re.S)
    if dashboard != "hdh":
        for index, svg in enumerate(svgs, 1):
            try:
                ET.fromstring(svg)
            except ET.ParseError as error:
                errors.append(f"SVG {index} is not valid XML: {error}")

    if require_as_of:
        parsed = datetime.fromisoformat(require_as_of)
        expected = parsed.strftime("%b ") + str(parsed.day) + parsed.strftime(", %Y")
        if f"as of {expected}" not in text:
            errors.append(f"dashboard is not stamped as of {expected}")

    if errors:
        raise ValueError("\n".join(f"- {error}" for error in errors))
    return {"scripts": len(scripts), "svgs": len(svgs), "rows": row_count}


def main():
    parser = argparse.ArgumentParser(description="Validate a generated dashboard")
    parser.add_argument("path", nargs="?", type=Path, default=ROOT / "index.html")
    parser.add_argument("--dashboard", choices=("doc-squad", "global-team", "hdh"), default="doc-squad")
    parser.add_argument("--require-as-of", help="Require the header date in YYYY-MM-DD format")
    args = parser.parse_args()
    try:
        result = validate(args.path, args.require_as_of, args.dashboard)
    except ValueError as error:
        print(f"VALIDATION FAILED for {args.path}:\n{error}")
        raise SystemExit(1)
    row_summary = f"{result['rows']} backlog rows, " if result["rows"] is not None else ""
    print(f"ALL CHECKS PASSED for {args.path}: {row_summary}{result['scripts']} scripts, {result['svgs']} SVG blocks")


if __name__ == "__main__":
    main()
