"""Build a self-contained HTML sheet for human-labeling Roamly plans.

The sheet shows each plan task, the traveler request, and the generated plan,
with 1-5 rating controls. Ratings can be downloaded as ``human_labels.json``
for ``verdict calibrate``.

Usage:
    uv run python scripts/make_label_sheet.py \
        --input runs/roamly-11/results.jsonl \
        --output runs/roamly-11/label_sheet.html
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
from typing import Any

PAGE_CSS = """
:root {
  --bg: #f5f6f8; --surface: #ffffff; --surface-2: #f8fafc;
  --ink: #0f172a; --muted: #64748b; --border: #e2e8f0;
  --accent: #4f46e5; --accent-soft: #eef2ff;
  --green: #047857; --radius: 12px;
  --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  --sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0b1120; --surface: #111827; --surface-2: #0f172a;
    --ink: #e5e7eb; --muted: #94a3b8; --border: #1f2937;
    --accent: #818cf8; --accent-soft: #1e1b4b; --green: #34d399;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font-family: var(--sans); font-size: 15px; line-height: 1.5; }
.wrap { max-width: 1000px; margin: 0 auto; padding: 32px 24px 64px; }
h1 { margin: 0 0 6px; font-size: 28px; letter-spacing: -0.02em; }
.lead { color: var(--muted); margin: 0 0 14px; }
.legend { list-style: none; display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 8px; padding: 0; }
.legend li { background: var(--surface); border: 1px solid var(--border); border-radius: 999px; padding: 4px 12px; font-size: 13px; color: var(--muted); }
.legend li strong { color: var(--ink); margin-right: 4px; }
.legend-note { color: var(--muted); font-size: 13px; margin: 0 0 22px; }
.card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 20px 22px; margin-bottom: 18px; }
.task-id { font-family: var(--mono); font-size: 12.5px; color: var(--muted); }
.request { font-weight: 600; margin: 6px 0 12px; }
.turn { margin: 3px 0; }
.turn .tag { font-family: var(--mono); font-size: 11.5px; color: var(--muted); margin-right: 6px; font-weight: 500; }
.facts { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.fact { background: var(--surface-2); border: 1px solid var(--border); border-radius: 999px; padding: 3px 10px; font-size: 12.5px; color: var(--muted); }
.days { margin: 0; padding-left: 18px; font-size: 14px; }
.days li { margin: 4px 0; }
details { margin-top: 10px; }
summary { cursor: pointer; font-weight: 600; font-size: 13.5px; color: var(--muted); }
pre { background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px; padding: 12px; white-space: pre-wrap; word-break: break-word; font-family: var(--mono); font-size: 12.5px; max-height: 320px; overflow: auto; }
.ratings { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 14px; padding-top: 14px; border-top: 1px solid var(--border); }
.ratings strong { margin-right: 8px; font-size: 14px; }
.ratings label { display: inline-flex; align-items: center; gap: 4px; border: 1px solid var(--border); border-radius: 8px; padding: 4px 10px; cursor: pointer; font-size: 14px; }
.ratings label:has(input:checked) { border-color: var(--accent); background: var(--accent-soft); }
.ratings input { accent-color: var(--accent); }
.notes { width: 100%; margin-top: 10px; padding: 8px 10px; border: 1px solid var(--border); border-radius: 8px; background: var(--surface-2); color: var(--ink); font-family: var(--sans); font-size: 13.5px; }
.toolbar { position: sticky; bottom: 0; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 12px 16px; display: flex; flex-wrap: wrap; align-items: center; gap: 10px; box-shadow: 0 4px 18px rgba(15, 23, 42, 0.12); }
button { border: 1px solid var(--accent); background: var(--accent); color: #ffffff; border-radius: 8px; padding: 8px 14px; font-weight: 600; cursor: pointer; font-size: 14px; }
button.secondary { background: var(--surface); color: var(--ink); border-color: var(--border); }
#status { color: var(--muted); font-size: 13px; }
"""

PAGE_JS = """
function collect() {
  const labels = {};
  document.querySelectorAll(".card[data-task]").forEach((card) => {
    const checked = card.querySelector('input[type="radio"]:checked');
    if (checked) labels[card.dataset.task] = Number(checked.value);
  });
  return labels;
}
function download() {
  const labels = collect();
  const blob = new Blob([JSON.stringify(labels, null, 2) + "\\n"], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "human_labels.json";
  link.click();
  URL.revokeObjectURL(url);
  document.getElementById("status").textContent =
    "Saved " + Object.keys(labels).length + " label(s) to human_labels.json";
}
function copyJson() {
  const text = JSON.stringify(collect(), null, 2);
  navigator.clipboard.writeText(text).then(() => {
    document.getElementById("status").textContent = "Copied labels JSON to clipboard";
  });
}
"""


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _day_summary(day: dict[str, Any]) -> str:
    parts = []
    for key in ("morning", "afternoon", "evening"):
        value = day.get(key)
        if value:
            parts.append(str(value))
    text = " ".join(parts)
    if len(text) > 220:
        text = text[:217] + "..."
    return text


def _plan_card(result: dict[str, Any]) -> str:
    trace = result.get("trace") or {}
    output = trace.get("output") or {}
    plan = output.get("plan") or {}
    task_id = result.get("task_id", "")
    trace_input = trace.get("input") or {}
    message = trace_input.get("message", "")
    turns = trace_input.get("turns")
    if isinstance(turns, list) and len(turns) > 1:
        request_html = (
            '<div class="request">'
            + "".join(
                f'<div class="turn"><span class="tag">Turn {index}</span>{_esc(text)}</div>'
                for index, text in enumerate(turns, start=1)
            )
            + "</div>"
        )
    else:
        request_html = f'<div class="request">{_esc(message)}</div>'
    days = plan.get("itinerary_days") or []

    facts = [
        plan.get("destination_title"),
        plan.get("duration_label"),
        plan.get("estimated_budget"),
        f"{len(days)} itinerary days",
        f"{len(plan.get('hotels') or [])} hotels",
        f"{trace.get('latency_ms')} ms",
    ]
    facts_html = "".join(f'<span class="fact">{_esc(fact)}</span>' for fact in facts if fact)

    days_items = "".join(
        f"<li><strong>{_esc(day.get('title') or f'Day {index}')}</strong> &mdash; "
        f"{_esc(_day_summary(day))}</li>"
        for index, day in enumerate(days, start=1)
        if isinstance(day, dict)
    )
    days_html = f'<ol class="days">{days_items}</ol>' if days_items else ""

    ratings = "".join(
        f'<label><input type="radio" name="{_esc(task_id)}" value="{score}"> {score}</label>'
        for score in range(1, 6)
    )
    answer = output.get("answer") or ""

    return (
        f'<section class="card" data-task="{_esc(task_id)}">'
        f'<div class="task-id">{_esc(task_id)}</div>'
        f"{request_html}"
        f'<div class="facts">{facts_html}</div>'
        f"{days_html}"
        f'<details><summary>Full answer</summary><pre>{_esc(answer)}</pre></details>'
        f'<div class="ratings"><strong>Your score (1 = poor, 5 = excellent)</strong>{ratings}</div>'
        '<input class="notes" type="text" placeholder="Optional notes (not exported)">'
        "</section>"
    )


def build_sheet(results: list[dict[str, Any]]) -> str:
    cards = []
    for result in results:
        output = (result.get("trace") or {}).get("output")
        if not isinstance(output, dict):
            continue
        if output.get("response_type") != "plan" or not isinstance(output.get("plan"), dict):
            continue
        cards.append(_plan_card(result))

    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            "<title>Roamly plan label sheet</title>",
            f"<style>{PAGE_CSS}</style>",
            "</head>",
            "<body>",
            '<div class="wrap">',
            "<h1>Roamly plan label sheet</h1>",
            '<p class="lead">Rate each generated travel plan from 1 (poor) to 5 (excellent). '
            "Rate what you see, not how long it is. Then click <strong>Download JSON</strong> and save "
            "the file as <code>data/roamly/human_labels.json</code> so "
            "<code>verdict calibrate</code> can compare your labels with the LLM judge.</p>",
            '<ul class="legend">'
            "<li><strong>5</strong> would use as-is</li>"
            "<li><strong>4</strong> good, one small tweak</li>"
            "<li><strong>3</strong> usable, needs edits</li>"
            "<li><strong>2</strong> several real problems</li>"
            "<li><strong>1</strong> wrong or unusable</li>"
            "</ul>",
            '<p class="legend-note">When torn between two scores, pick the lower one. '
            "Rate each plan against its own request, not against the previous one.</p>",
            *cards,
            '<div class="toolbar">'
            '<button type="button" onclick="download()">Download JSON</button>'
            '<button type="button" class="secondary" onclick="copyJson()">Copy JSON</button>'
            '<span id="status"></span>'
            "</div>",
            "</div>",
            f"<script>{PAGE_JS}</script>",
            "</body>",
            "</html>",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSONL results file to label.")
    parser.add_argument("--output", required=True, help="Path for the generated HTML label sheet.")
    args = parser.parse_args()

    results = [
        json.loads(line)
        for line in Path(args.input).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(build_sheet(results), encoding="utf-8")
    print(f"Wrote {output} ({output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
