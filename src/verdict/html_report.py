"""Self-contained HTML reports for eval runs and comparisons.

Every report is a single file: inline CSS, no external requests, and an
embedded JSON copy of the data so it can be shared, archived, or published as
a static page.
"""

from __future__ import annotations

import html
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from verdict.compare import CompareReport, TaskChange
from verdict.metrics import result_passed
from verdict.report import pass_hat_k, wilson_interval
from verdict.schemas import RunResult, Step, ToolCall
from verdict.splits import split_breakdown

BASE_CSS = """
:root {
  --bg: #f5f6f8;
  --surface: #ffffff;
  --surface-2: #f8fafc;
  --ink: #0f172a;
  --muted: #64748b;
  --border: #e2e8f0;
  --accent: #4f46e5;
  --accent-soft: #eef2ff;
  --green: #047857;
  --green-soft: #ecfdf5;
  --green-border: #a7f3d0;
  --red: #b91c1c;
  --red-soft: #fef2f2;
  --red-border: #fecaca;
  --amber: #b45309;
  --amber-soft: #fffbeb;
  --amber-border: #fde68a;
  --radius: 12px;
  --shadow: 0 1px 2px rgba(15, 23, 42, 0.05), 0 1px 3px rgba(15, 23, 42, 0.06);
  --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
  --sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0b1120;
    --surface: #111827;
    --surface-2: #0f172a;
    --ink: #e5e7eb;
    --muted: #94a3b8;
    --border: #1f2937;
    --accent: #818cf8;
    --accent-soft: #1e1b4b;
    --green: #34d399;
    --green-soft: #052e2b;
    --green-border: #065f46;
    --red: #f87171;
    --red-soft: #3b0a0a;
    --red-border: #7f1d1d;
    --amber: #fbbf24;
    --amber-soft: #3b2404;
    --amber-border: #78350f;
    --shadow: none;
  }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: var(--sans);
  font-size: 15px;
  line-height: 1.5;
}
code, .mono { font-family: var(--mono); font-size: 0.86em; }
code {
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 0.1em 0.4em;
  word-break: break-word;
}
.topbar {
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  position: sticky;
  top: 0;
  z-index: 10;
}
.topbar .wrap {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 14px;
  padding-bottom: 14px;
}
.brand { display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 17px; letter-spacing: -0.01em; }
.logo {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: var(--accent);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
  font-weight: 800;
}
.wrap { max-width: 1120px; margin: 0 auto; padding: 0 24px; }
main.wrap { padding-top: 32px; padding-bottom: 56px; }
.hero { margin-bottom: 24px; }
.hero h1 { margin: 0 0 8px; font-size: 30px; letter-spacing: -0.02em; line-height: 1.15; }
.hero .meta { margin: 0; color: var(--muted); }
.hero .meta code { color: var(--ink); }
h2 { font-size: 18px; letter-spacing: -0.01em; margin: 0 0 12px; }
h4 { font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); margin: 18px 0 6px; }
.panel {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
  padding: 20px 22px;
  margin-bottom: 20px;
}
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 14px;
  margin-bottom: 20px;
}
.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
  padding: 16px 18px;
}
.card .label { color: var(--muted); font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.06em; }
.card .value { font-size: 28px; font-weight: 700; letter-spacing: -0.02em; margin-top: 4px; line-height: 1.15; }
.card .value.good { color: var(--green); }
.card .value.bad { color: var(--red); }
.card .value.warn { color: var(--amber); }
.card .sub { color: var(--muted); font-size: 12.5px; margin-top: 2px; }
.banner {
  border-radius: var(--radius);
  border: 1px solid var(--border);
  padding: 18px 22px;
  margin-bottom: 20px;
}
.banner.pass { background: var(--green-soft); border-color: var(--green-border); }
.banner.fail { background: var(--red-soft); border-color: var(--red-border); }
.banner .banner-title { font-size: 20px; font-weight: 700; letter-spacing: -0.01em; }
.banner.pass .banner-title { color: var(--green); }
.banner.fail .banner-title { color: var(--red); }
.banner .banner-sub { color: var(--muted); margin-top: 2px; }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th {
  text-align: left;
  font-size: 11.5px;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--muted);
  font-weight: 600;
  padding: 8px 10px;
  border-bottom: 1px solid var(--border);
  white-space: nowrap;
}
td { padding: 9px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }
tbody tr:last-child td { border-bottom: none; }
tbody tr:hover { background: var(--surface-2); }
th.num, td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.muted { color: var(--muted); }
.rate { font-variant-numeric: tabular-nums; font-weight: 600; }
.ci { color: var(--muted); font-size: 12px; margin-left: 6px; white-space: nowrap; }
.bar { height: 4px; border-radius: 999px; background: var(--border); margin-top: 5px; overflow: hidden; min-width: 90px; }
.bar span { display: block; height: 100%; border-radius: 999px; background: var(--accent); }
.bar.good span { background: var(--green); }
.bar.bad span { background: var(--red); }
.badge {
  display: inline-block;
  border-radius: 999px;
  padding: 2px 9px;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.5;
  white-space: nowrap;
  border: 1px solid transparent;
}
.badge.pass { background: var(--green-soft); color: var(--green); border-color: var(--green-border); }
.badge.fail { background: var(--red-soft); color: var(--red); border-color: var(--red-border); }
.badge.neutral { background: var(--surface-2); color: var(--muted); border-color: var(--border); }
.badge.warn { background: var(--amber-soft); color: var(--amber); border-color: var(--amber-border); }
.badge.accent { background: var(--accent-soft); color: var(--accent); border-color: transparent; }
.badges { display: inline-flex; flex-wrap: wrap; gap: 4px; margin-left: 8px; vertical-align: middle; }
.delta-up { color: var(--green); font-weight: 600; font-variant-numeric: tabular-nums; }
.delta-down { color: var(--red); font-weight: 600; font-variant-numeric: tabular-nums; }
.delta-flat { color: var(--muted); font-variant-numeric: tabular-nums; }
.task-id { font-family: var(--mono); font-size: 0.86em; font-weight: 600; word-break: break-all; }
details.trace {
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--surface);
  margin-bottom: 10px;
}
details.trace > summary {
  cursor: pointer;
  padding: 11px 14px;
  font-weight: 600;
  user-select: none;
}
details.trace[open] > summary { border-bottom: 1px solid var(--border); }
details.trace > summary:hover { background: var(--surface-2); border-radius: 10px; }
.trace-body { padding: 4px 16px 18px; }
details.nested { margin-top: 12px; border: 1px solid var(--border); border-radius: 8px; padding: 0 12px; background: var(--surface-2); }
details.nested > summary { cursor: pointer; padding: 9px 0; font-weight: 600; font-size: 13px; color: var(--muted); }
details.nested > pre { margin: 0 0 12px; }
pre.code {
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px 14px;
  margin: 0;
  font-family: var(--mono);
  font-size: 12.5px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
  overflow: auto;
  max-height: 340px;
}
.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
.side { min-width: 0; }
.compact code { white-space: nowrap; }
.metric-detail { color: var(--muted); font-size: 12px; margin-top: 2px; word-break: break-word; }
.side-title { font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); margin: 14px 0 6px; }
.side-title .badge { margin-left: 6px; text-transform: none; letter-spacing: 0; }
ul.plain { margin: 0; padding-left: 18px; }
ul.plain li { margin: 3px 0; }
.empty { color: var(--muted); margin: 0; }
footer { color: var(--muted); font-size: 12px; text-align: center; margin-top: 28px; }
@media (max-width: 760px) {
  .wrap { padding: 0 16px; }
  .grid-2 { grid-template-columns: 1fr; }
  .hero h1 { font-size: 24px; }
}
@media print {
  body { background: #ffffff; }
  .topbar { position: static; }
  .panel, .card, .banner { box-shadow: none; break-inside: avoid; }
}
"""


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _safe_json(data: Any) -> str:
    """Serialize JSON so it is safe to embed inside a <script> tag."""
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return (
        payload.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _text(value: Any) -> str:
    if value is None:
        return "(none)"
    if isinstance(value, str):
        return value
    return json.dumps(value, indent=2, ensure_ascii=False, default=str)


def _duration(ms: float | None) -> str:
    if ms is None:
        return "n/a"
    if ms < 1000:
        return f"{ms:.0f} ms"
    return f"{ms / 1000:.2f} s"


def _usd(value: float | None) -> str:
    if value is None:
        return "n/a"
    if value == 0:
        return "$0.00"
    if abs(value) < 0.01:
        return f"${value:.6f}"
    return f"${value:,.2f}"


def _pct(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:.1%}"


def _rate_html(passed: int | None, scored: int | None) -> str:
    """Pass rate with a muted 95% Wilson interval and a small bar."""
    if passed is None or scored is None or scored <= 0:
        return '<span class="muted">-</span>'

    rate = passed / scored
    low, high = wilson_interval(passed, scored)
    tone = "good" if rate >= 0.8 else ("bad" if rate < 0.5 else "")
    return (
        f'<span class="rate">{rate:.1%}</span>'
        f'<span class="ci">{low:.0%}-{high:.0%}</span>'
        f'<div class="bar {tone}"><span style="width:{rate * 100:.0f}%"></span></div>'
    )


def _timestamp(value: str | None = None) -> str:
    if value:
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        except ValueError:
            return value
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _badge(text: str, kind: str = "neutral") -> str:
    return f'<span class="badge {kind}">{_esc(text)}</span>'


def _card(label: str, value: str, sub: str = "", tone: str = "") -> str:
    tone_class = f" {tone}" if tone else ""
    sub_html = f'<div class="sub">{sub}</div>' if sub else ""
    return (
        f'<div class="card"><div class="label">{_esc(label)}</div>'
        f'<div class="value{tone_class}">{value}</div>{sub_html}</div>'
    )


def _metric_counts(results: list[RunResult]) -> dict[str, dict[str, float | int]]:
    stats: dict[str, dict[str, float | int]] = defaultdict(
        lambda: {"passed": 0, "scored": 0, "score_sum": 0.0, "score_count": 0, "count": 0}
    )
    for result in results:
        for metric in result.metrics:
            entry = stats[metric.name]
            entry["count"] += 1
            if metric.passed is not None:
                entry["scored"] += 1
                entry["passed"] += int(metric.passed)
            if metric.score is not None:
                entry["score_count"] += 1
                entry["score_sum"] += float(metric.score)

    return {
        name: {
            **entry,
            "rate": entry["passed"] / entry["scored"] if entry["scored"] else None,
            "mean_score": (
                entry["score_sum"] / entry["score_count"] if entry["score_count"] else None
            ),
        }
        for name, entry in stats.items()
    }


def _page(title: str, badge: str, body: list[str], payload: dict[str, Any]) -> str:
    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            '<meta name="generator" content="Verdict">',
            f"<title>{_esc(title)}</title>",
            f"<style>{BASE_CSS}</style>",
            "</head>",
            "<body>",
            '<header class="topbar"><div class="wrap">'
            '<div class="brand"><span class="logo">V</span> Verdict</div>'
            f"{badge}</div></header>",
            '<main class="wrap">',
            *body,
            '<footer>Generated offline by Verdict. Data is embedded in this file as JSON '
            '(<code>#verdict-data</code>).</footer>',
            "</main>",
            '<script type="application/json" id="verdict-data">'
            f"{_safe_json(payload)}</script>",
            "</body>",
            "</html>",
        ]
    )


def _metric_status_badge(passed: bool | None) -> str:
    if passed is True:
        return _badge("pass", "pass")
    if passed is False:
        return _badge("fail", "fail")
    return _badge("score", "neutral")


def _metrics_detail_table(result: RunResult) -> str:
    rows = []
    for metric in result.metrics:
        score = "-" if metric.score is None else f"{metric.score:.3f}"
        rows.append(
            f"<tr><td><code>{_esc(metric.name)}</code></td>"
            f"<td>{_metric_status_badge(metric.passed)}</td>"
            f'<td class="num">{score}</td>'
            f"<td>{_esc(metric.detail or '')}</td></tr>"
        )
    return (
        '<div class="table-wrap"><table><thead><tr>'
        '<th>Metric</th><th>Status</th><th class="num">Score</th><th>Detail</th>'
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def _status_badge(status: str) -> str:
    if status == "ok":
        return _badge("ok", "pass")
    if status == "error":
        return _badge("error", "fail")
    return _badge(status or "skipped", "neutral")


def _step_timing(step: Step) -> str:
    if step.started_at is not None and step.finished_at is not None:
        return _duration((step.finished_at - step.started_at) * 1000)
    if step.finished_at is not None:
        return f"+{step.finished_at:.2f}s"
    if step.started_at is not None:
        return f"@{step.started_at:.2f}s"
    return "-"


def _trajectory_html(result: RunResult) -> str:
    """Step timeline and tool-call table for agentic traces (empty for static runs)."""
    trace = result.trace
    parts: list[str] = []

    if trace.steps:
        rows = []
        for index, step in enumerate(trace.steps, start=1):
            meta = ""
            if step.metadata:
                compact = json.dumps(step.metadata, ensure_ascii=False, default=str)
                if len(compact) > 240:
                    compact = compact[:237] + "..."
                meta = f'<div class="metric-detail">{_esc(compact)}</div>'
            error = (
                f'<div class="metric-detail">{_esc(step.error)}</div>'
                if step.error
                else ""
            )
            detail = ""
            if step.input is not None or step.output is not None:
                detail = (
                    '<details class="nested"><summary>Step input / output</summary>'
                    f'<h4>Input</h4><pre class="code">{_esc(_text(step.input))}</pre>'
                    f'<h4>Output</h4><pre class="code">{_esc(_text(step.output))}</pre>'
                    "</details>"
                )
            rows.append(
                f'<tr><td class="num">{index}</td>'
                f'<td><span class="task-id">{_esc(step.name)}</span>{meta}{error}</td>'
                f"<td>{_status_badge(step.status)}</td>"
                f'<td class="num">{_esc(_step_timing(step))}</td>'
                f"<td>{detail}</td></tr>"
            )
        parts.append(
            "<h4>Trajectory</h4>"
            '<div class="table-wrap"><table class="compact"><thead><tr>'
            '<th class="num">#</th><th>Step</th><th>Status</th>'
            '<th class="num">Timing</th><th>Detail</th>'
            f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
        )

    if trace.tool_calls:
        rows = []
        for index, call in enumerate(trace.tool_calls, start=1):
            latency = "-" if call.latency_ms is None else _duration(call.latency_ms)
            error = (
                f'<div class="metric-detail">{_esc(call.error)}</div>'
                if call.error
                else ""
            )
            detail = ""
            if call.input is not None or call.output is not None:
                detail = (
                    '<details class="nested"><summary>Tool input / output</summary>'
                    f'<h4>Input</h4><pre class="code">{_esc(_text(call.input))}</pre>'
                    f'<h4>Output</h4><pre class="code">{_esc(_text(call.output))}</pre>'
                    "</details>"
                )
            rows.append(
                f'<tr><td class="num">{index}</td>'
                f'<td><span class="task-id">{_esc(call.name)}</span>{error}</td>'
                f"<td>{_status_badge(call.status)}</td>"
                f'<td class="num">{latency}</td><td>{detail}</td></tr>'
            )
        parts.append(
            "<h4>Tool calls</h4>"
            '<div class="table-wrap"><table class="compact"><thead><tr>'
            '<th class="num">#</th><th>Tool</th><th>Status</th>'
            '<th class="num">Latency</th><th>Detail</th>'
            f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
        )

    return "".join(parts)


def _trajectory_summary(result: RunResult) -> str:
    steps = len(result.trace.steps)
    calls = len(result.trace.tool_calls)
    parts = []
    if steps:
        parts.append(f"{steps} step{'s' if steps != 1 else ''}")
    if calls:
        parts.append(f"{calls} tool call{'s' if calls != 1 else ''}")
    return ", ".join(parts)


def _run_details(result: RunResult, *, include_prompt: bool = True) -> str:
    """Expandable body for one run: metrics, trajectory, output, expected, prompt, metadata."""
    prompt = result.trace.input.get("prompt") if isinstance(result.trace.input, dict) else None
    extra = (
        f'<details class="nested"><summary>Prompt</summary>'
        f'<pre class="code">{_esc(_text(prompt))}</pre></details>'
        if prompt is not None and include_prompt
        else ""
    )
    if prompt is None and result.trace.input:
        extra = (
            f'<details class="nested"><summary>Input</summary>'
            f'<pre class="code">{_esc(_text(result.trace.input))}</pre></details>'
        )

    meta = {
        key: value
        for key, value in {
            "task": result.metadata,
            "trace": result.trace.metadata,
            "latency_ms": result.trace.latency_ms,
            "cost_usd": result.trace.cost_usd,
        }.items()
        if value not in (None, {}, [])
    }
    meta_block = (
        f'<details class="nested"><summary>Metadata</summary>'
        f'<pre class="code">{_esc(_text(meta))}</pre></details>'
        if meta
        else ""
    )

    return (
        '<div class="trace-body">'
        f"<h4>Metrics</h4>{_metrics_detail_table(result)}"
        f"{_trajectory_html(result)}"
        f'<h4>Output</h4><pre class="code">{_esc(_text(result.trace.output))}</pre>'
        f'<h4>Expected</h4><pre class="code">{_esc(_text(result.trace.expected))}</pre>'
        f"{extra}{meta_block}"
        "</div>"
    )


def _breakdown_panel(results: list[RunResult], key: str) -> str | None:
    groups: dict[str, dict[str, int]] = defaultdict(lambda: {"runs": 0, "passed": 0})
    for result in results:
        value = result.metadata.get(key)
        if value is None:
            continue
        group = groups[str(value)]
        group["runs"] += 1
        if result_passed(result):
            group["passed"] += 1

    if not groups:
        return None

    def sort_key(item: tuple[str, dict[str, int]]) -> tuple[int, float | str]:
        try:
            return (0, float(item[0]))
        except ValueError:
            return (1, item[0])

    rows = []
    for value, stats in sorted(groups.items(), key=sort_key):
        rows.append(
            f"<tr><td>{_esc(value)}</td>"
            f'<td class="num">{stats["runs"]}</td>'
            f'<td class="num">{stats["passed"]}</td>'
            f"<td>{_rate_html(stats['passed'], stats['runs'])}</td></tr>"
        )

    return (
        f'<section class="panel"><h2>Pass rate by {_esc(key)}</h2>'
        '<div class="table-wrap"><table><thead><tr>'
        f'<th>{_esc(key)}</th><th class="num">Runs</th><th class="num">Passed</th>'
        "<th>Pass rate (95% CI)</th></tr></thead><tbody>"
        f"{''.join(rows)}</tbody></table></div></section>"
    )


def _split_panel(rows: list[dict[str, Any]]) -> str | None:
    if not rows:
        return None
    table_rows = []
    for row in rows:
        label = "Held-out" if row["split"] == "held_out" else "Showcase (public samples)"
        table_rows.append(
            f"<tr><td>{_esc(label)}</td>"
            f'<td class="num">{row["runs"]}</td>'
            f'<td class="num">{row["passed"]}</td>'
            f"<td>{_rate_html(row['passed'], row['runs'])}</td></tr>"
        )
    return (
        '<section class="panel"><h2>Eval split</h2>'
        '<p class="muted">Showcase prompts are the four tasks shown on Roamly\'s landing page; '
        "the held-out split is the independent headline.</p>"
        '<div class="table-wrap"><table><thead><tr>'
        '<th>Split</th><th class="num">Runs</th><th class="num">Passed</th>'
        "<th>Pass rate (95% CI)</th></tr></thead><tbody>"
        f"{''.join(table_rows)}</tbody></table></div></section>"
    )


def _consistency_panel(results: list[RunResult]) -> str | None:
    grouped: dict[str, list[RunResult]] = defaultdict(list)
    for result in results:
        grouped[result.task_id].append(result)

    if all(len(runs) <= 1 for runs in grouped.values()):
        return None

    rows = []
    for task_id, runs in grouped.items():
        passed = sum(1 for result in runs if result_passed(result))
        rows.append(
            f'<tr><td><span class="task-id">{_esc(task_id)}</span></td>'
            f'<td class="num">{len(runs)}</td>'
            f'<td class="num">{passed}</td>'
            f"<td>{_rate_html(passed, len(runs))}</td></tr>"
        )

    return (
        '<section class="panel"><h2>Consistency by task</h2>'
        '<div class="table-wrap"><table><thead><tr>'
        '<th>Task</th><th class="num">Runs</th><th class="num">Passed</th>'
        "<th>Pass rate (95% CI)</th></tr></thead><tbody>"
        f"{''.join(rows)}</tbody></table></div></section>"
    )


def render_run_html(results: list[RunResult]) -> str:
    """Render one eval run as a self-contained HTML page."""
    total = len(results)
    passed_runs = sum(1 for result in results if result_passed(result))
    failed_runs = [result for result in results if not result_passed(result)]
    metric_counts = _metric_counts(results)

    suite = results[0].suite if results else "unknown"
    agent = results[0].agent if results else "unknown"
    title = f"Verdict run report - {suite} - {agent}"

    body: list[str] = [
        '<section class="hero">',
        "<h1>Run report</h1>",
        f'<p class="meta">Suite <code>{_esc(suite)}</code> &middot; '
        f'Agent <code>{_esc(agent)}</code> &middot; {total} runs &middot; '
        f"generated {_timestamp()}</p>",
        "</section>",
    ]

    # Summary cards.
    cards: list[str] = []
    if total:
        low, high = wilson_interval(passed_runs, total)
        cards.append(
            _card(
                "Runs passed",
                f"{passed_runs / total:.1%}",
                f"{passed_runs} / {total} runs &middot; 95% CI {low:.0%}-{high:.0%}",
                "good" if failed_runs == [] else ("bad" if passed_runs / total < 0.5 else ""),
            )
        )
    else:
        cards.append(_card("Runs passed", "n/a", "no results"))

    passk = pass_hat_k(results)
    if passk:
        cards.append(
            _card(
                f"Pass^{passk['k']}",
                f"{passk['pass_hat_k']:.1%}",
                f"k={passk['k']} &middot; {passk['passed_tasks']} / {passk['tasks']} tasks",
            )
        )

    latencies = [
        float(result.trace.latency_ms)
        for result in results
        if result.trace.latency_ms is not None
    ]
    costs = [
        float(result.trace.cost_usd)
        for result in results
        if result.trace.cost_usd is not None
    ]
    cards.append(
        _card(
            "Mean latency",
            _duration(sum(latencies) / len(latencies) if latencies else None),
            "per run" if latencies else "not reported",
        )
    )
    if costs:
        cards.append(
            _card(
                "Total cost",
                _usd(sum(costs)),
                f"mean {_usd(sum(costs) / len(costs))} / run",
            )
        )
    else:
        cards.append(_card("Total cost", "n/a", "not reported"))

    cards.append(
        _card(
            "Failed runs",
            str(len(failed_runs)),
            f"of {total} runs" if total else "",
            "bad" if failed_runs else "good",
        )
    )
    split_rows = split_breakdown(results)
    if split_rows:
        held = next(row for row in split_rows if row["split"] == "held_out")
        if held["runs"]:
            cards.append(
                _card(
                    "Held-out pass rate",
                    f"{held['pass_rate']:.1%}",
                    f"{held['passed']} / {held['runs']} runs · excludes showcase prompts",
                )
            )
    body.append(f'<section class="cards">{"".join(cards)}</section>')
    split_panel = _split_panel(split_rows)
    if split_panel:
        body.append(split_panel)

    # Metrics table.
    if metric_counts:
        rows = []
        for name in sorted(metric_counts):
            entry = metric_counts[name]
            mean_score = entry["mean_score"]
            score_text = "-" if mean_score is None else f"{float(mean_score):.3f}"
            rows.append(
                f"<tr><td><code>{_esc(name)}</code></td>"
                f"<td>{_rate_html(int(entry['passed']), int(entry['scored']))}</td>"
                f'<td class="num">{score_text}</td>'
                f'<td class="num">{int(entry["count"])}</td></tr>'
            )
        body.append(
            '<section class="panel"><h2>Metrics</h2>'
            '<div class="table-wrap"><table><thead><tr>'
            '<th>Metric</th><th>Pass rate (95% CI)</th><th class="num">Mean score</th>'
            '<th class="num">Runs</th></tr></thead><tbody>'
            f"{''.join(rows)}</tbody></table></div></section>"
        )

    for key in ("num_people", "num_days", "category"):
        panel = _breakdown_panel(results, key)
        if panel:
            body.append(panel)

    consistency = _consistency_panel(results)
    if consistency:
        body.append(consistency)

    # Failures with expandable traces.
    body.append('<section class="panel"><h2>Failures</h2>')
    if failed_runs:
        items = []
        for result in failed_runs:
            failed = [metric.name for metric in result.metrics if metric.passed is False]
            badges = "".join(_badge(name, "fail") for name in failed)
            details = _run_details(result)
            items.append(
                f'<details class="trace"><summary><span class="task-id">'
                f"{_esc(result.task_id)}</span>"
                f'<span class="badges">{badges}</span></summary>{details}</details>'
            )
        body.append(f"{''.join(items)}")
    else:
        body.append('<p class="empty">No failed runs.</p>')
    body.append("</section>")

    # Small runs: make every run inspectable.
    if results and total <= 30:
        items = []
        for result in results:
            ok = result_passed(result)
            verdict_badge = _badge("pass", "pass") if ok else _badge("fail", "fail")
            trial = result.metadata.get("trial")
            trial_label = f" &middot; trial {_esc(trial)}" if trial is not None else ""
            items.append(
                f'<details class="trace"><summary><span class="task-id">'
                f"{_esc(result.task_id)}</span>{trial_label}"
                f'<span class="badges">{verdict_badge}</span></summary>'
                f"{_run_details(result)}</details>"
            )
        body.append(
            '<section class="panel"><h2>All runs</h2>'
            f"{''.join(items)}</section>"
        )

    payload = {
        "kind": "run",
        "suite": suite,
        "agent": agent,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "results": [result.model_dump(mode="json") for result in results],
    }
    return _page(title, _badge("Run report", "accent"), body, payload)


def write_html(results: list[RunResult], path: str | Path) -> Path:
    """Write a single-file HTML run report."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_run_html(results), encoding="utf-8")
    return path


def _format_pp(value: float | None) -> str:
    if value is None:
        return '<span class="muted">-</span>'
    if abs(value) < 1e-12:
        return '<span class="delta-flat">0.0 pp</span>'
    css = "delta-up" if value > 0 else "delta-down"
    return f'<span class="{css}">{value * 100:+.1f} pp</span>'


def _format_score_delta(value: float | None) -> str:
    if value is None:
        return '<span class="muted">-</span>'
    if abs(value) < 1e-12:
        return '<span class="delta-flat">+0.000</span>'
    css = "delta-up" if value > 0 else "delta-down"
    return f'<span class="{css}">{value:+.3f}</span>'


def _format_signed(value: float | None, formatter: Any) -> str:
    if value is None:
        return '<span class="muted">-</span>'
    if abs(value) < 1e-12:
        return f'<span class="delta-flat">{formatter(value)}</span>'
    css = "delta-up" if value > 0 else "delta-down"
    return f'<span class="{css}">{formatter(value)}</span>'


def _task_rate_text(change: TaskChange, side: str) -> str:
    passed = getattr(change, f"{side}_passed")
    runs = getattr(change, f"{side}_runs")
    if not runs:
        return "-"
    return f"{passed / runs:.1%} ({passed}/{runs})"


def _side_metrics_table(result: RunResult) -> str:
    """Compact metric table for side-by-side trace inspection."""
    rows = []
    for metric in result.metrics:
        score = "-" if metric.score is None else f"{metric.score:.3f}"
        detail = (
            f'<div class="metric-detail">{_esc(metric.detail)}</div>'
            if metric.detail
            else ""
        )
        rows.append(
            f"<tr><td><code>{_esc(metric.name)}</code>{detail}</td>"
            f"<td>{_metric_status_badge(metric.passed)}</td>"
            f'<td class="num">{score}</td></tr>'
        )
    return (
        '<div class="table-wrap"><table class="compact"><thead><tr>'
        '<th>Metric</th><th>Status</th><th class="num">Score</th>'
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def _result_snippet(result: RunResult | None, label: str) -> str:
    """One side (baseline or candidate) of an inspected task change."""
    if result is None:
        return (
            f'<div class="side"><div class="side-title">{_esc(label)}</div>'
            '<p class="empty">No result recorded.</p></div>'
        )

    ok = result_passed(result)
    badge = _badge("pass", "pass") if ok else _badge("fail", "fail")
    trajectory = _trajectory_html(result)
    if trajectory:
        summary = _trajectory_summary(result)
        trajectory = (
            f'<details class="nested"><summary>Trajectory ({_esc(summary)})</summary>'
            f"{trajectory}</details>"
        )
    return (
        f'<div class="side"><div class="side-title">{_esc(label)}{badge}</div>'
        f"{_side_metrics_table(result)}"
        f"{trajectory}"
        f'<h4>Output</h4><pre class="code">{_esc(_text(result.trace.output))}</pre>'
        f'<h4>Expected</h4><pre class="code">{_esc(_text(result.trace.expected))}</pre>'
        "</div>"
    )


def _pick_result(
    results: list[RunResult] | None,
    *,
    want_pass: bool,
) -> RunResult | None:
    if not results:
        return None
    matching = [result for result in results if result_passed(result) is want_pass]
    return (matching or results)[0]


def _task_change_details(
    change: TaskChange,
    baseline_runs: list[RunResult] | None,
    candidate_runs: list[RunResult] | None,
) -> str:
    if change.change == "regression":
        base = _pick_result(baseline_runs, want_pass=True)
        cand = _pick_result(candidate_runs, want_pass=False)
    elif change.change == "improvement":
        base = _pick_result(baseline_runs, want_pass=False)
        cand = _pick_result(candidate_runs, want_pass=True)
    else:
        base = baseline_runs[0] if baseline_runs else None
        cand = candidate_runs[0] if candidate_runs else None

    body = (
        '<div class="trace-body"><div class="grid-2">'
        f'{_result_snippet(base, "Baseline")}'
        f'{_result_snippet(cand, "Candidate")}'
        "</div></div>"
    )
    return body


def _change_table(
    title: str,
    changes: list[TaskChange],
    baseline_by_task: dict[str, list[RunResult]],
    candidate_by_task: dict[str, list[RunResult]],
) -> list[str]:
    parts = [f'<section class="panel"><h2>{_esc(title)}</h2>']
    if not changes:
        parts.append('<p class="empty">None.</p></section>')
        return parts

    rows = []
    for change in changes:
        failed = ", ".join(
            f"<code>{_esc(name)}</code>" for name in change.candidate_failed_metrics
        )
        base_rate = (
            change.baseline_passed / change.baseline_runs if change.baseline_runs else None
        )
        cand_rate = (
            change.candidate_passed / change.candidate_runs if change.candidate_runs else None
        )
        delta = (
            cand_rate - base_rate
            if base_rate is not None and cand_rate is not None
            else None
        )
        rows.append(
            f'<tr><td><span class="task-id">{_esc(change.task_id)}</span></td>'
            f"<td>{_esc(_task_rate_text(change, 'baseline'))}</td>"
            f"<td>{_esc(_task_rate_text(change, 'candidate'))}</td>"
            f"<td>{_format_pp(delta)}</td>"
            f"<td>{failed or '-'}</td></tr>"
        )

    parts.append(
        '<div class="table-wrap"><table><thead><tr>'
        '<th>Task</th><th>Baseline</th><th>Candidate</th><th>Delta</th>'
        f"<th>Failed metrics (candidate)</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )

    for change in changes:
        base_runs = baseline_by_task.get(change.task_id)
        cand_runs = candidate_by_task.get(change.task_id)
        body = _task_change_details(change, base_runs, cand_runs)
        parts.append(
            f'<details class="trace" style="margin-top:12px"><summary>'
            f'<span class="task-id">{_esc(change.task_id)}</span> '
            f"&mdash; inspect baseline vs candidate trace</summary>{body}</details>"
        )

    parts.append("</section>")
    return parts


def render_compare_html(
    report: CompareReport,
    *,
    baseline_results: list[RunResult] | None = None,
    candidate_results: list[RunResult] | None = None,
) -> str:
    """Render a comparison between two runs as a self-contained HTML page."""
    baseline_by_task: dict[str, list[RunResult]] = defaultdict(list)
    candidate_by_task: dict[str, list[RunResult]] = defaultdict(list)
    for result in baseline_results or []:
        baseline_by_task[result.task_id].append(result)
    for result in candidate_results or []:
        candidate_by_task[result.task_id].append(result)

    compared = report.regressions + report.improvements + report.unchanged
    title = "Verdict compare - regression report"
    body: list[str] = [
        '<section class="hero">',
        "<h1>Comparison report</h1>",
        f'<p class="meta">Baseline <code>{_esc(report.baseline)}</code> '
        f"({report.baseline_runs} runs) &middot; Candidate "
        f"<code>{_esc(report.candidate)}</code> ({report.candidate_runs} runs) &middot; "
        f"generated {_timestamp(report.generated_at)}</p>",
        "</section>",
    ]

    if report.regressions:
        body.append(
            '<section class="banner fail">'
            '<div class="banner-title">Regression detected</div>'
            f'<div class="banner-sub">{report.regressions} of {compared} compared '
            "tasks regressed against the baseline.</div></section>"
        )
    else:
        body.append(
            '<section class="banner pass">'
            '<div class="banner-title">No regressions</div>'
            f'<div class="banner-sub">{report.improvements} improved and '
            f"{report.unchanged} unchanged across {compared} compared tasks.</div></section>"
        )

    cost = report.cost_latency

    def _delta_card(
        label: str,
        baseline_value: float | None,
        candidate_value: float | None,
        delta: float | None,
        formatter: Any,
        suffix: str,
        *,
        good_when_down: bool = True,
    ) -> str:
        if delta is None:
            return _card(label, "n/a", "not reported on both runs")
        if abs(delta) < 1e-12:
            tone = ""
        elif (delta < 0) == good_when_down:
            tone = "good"
        else:
            tone = "bad"
        sign = "+" if delta > 0 else ""
        return _card(
            label,
            f"{sign}{formatter(delta)}{suffix}",
            f"baseline {formatter(baseline_value) if baseline_value is not None else 'n/a'}"
            f" &rarr; candidate {formatter(candidate_value) if candidate_value is not None else 'n/a'}",
            tone,
        )

    cards = [
        _card(
            "Regressions",
            str(report.regressions),
            f"of {compared} compared tasks",
            "bad" if report.regressions else "good",
        ),
        _card("Improvements", str(report.improvements), "tasks improved", "good" if report.improvements else ""),
        _card("Unchanged", str(report.unchanged), "tasks unchanged"),
        _card(
            "Added / removed",
            f"{report.added} / {report.removed}",
            "tasks only in candidate / baseline",
        ),
        _delta_card(
            "Mean latency delta",
            cost.baseline_mean_latency_ms,
            cost.candidate_mean_latency_ms,
            cost.latency_delta_ms,
            lambda value: f"{value:.0f}",
            " ms",
        ),
        _delta_card(
            "Mean cost delta",
            cost.baseline_mean_cost_usd,
            cost.candidate_mean_cost_usd,
            cost.cost_delta_usd,
            lambda value: f"{value:.6f}" if abs(value) < 0.01 else f"{value:.4f}",
            " USD",
        ),
    ]
    body.append(f'<section class="cards">{"".join(cards)}</section>')

    # Metric deltas.
    metric_rows = []
    for delta in report.metric_deltas:
        mean_score = (
            "-"
            if delta.baseline_mean_score is None
            else f"{delta.baseline_mean_score:.3f}"
        )
        cand_score = (
            "-"
            if delta.candidate_mean_score is None
            else f"{delta.candidate_mean_score:.3f}"
        )
        metric_rows.append(
            f"<tr><td><code>{_esc(delta.name)}</code></td>"
            f"<td>{_rate_html(delta.baseline_passed, delta.baseline_scored)}</td>"
            f"<td>{_rate_html(delta.candidate_passed, delta.candidate_scored)}</td>"
            f"<td>{_format_pp(delta.pass_rate_delta)}</td>"
            f'<td class="num">{mean_score}</td>'
            f'<td class="num">{cand_score}</td>'
            f"<td>{_format_score_delta(delta.mean_score_delta)}</td></tr>"
        )
    body.append(
        '<section class="panel"><h2>Metric deltas</h2>'
        '<div class="table-wrap"><table><thead><tr>'
        "<th>Metric</th><th>Baseline pass</th><th>Candidate pass</th>"
        '<th>Delta pass</th><th class="num">Baseline score</th>'
        '<th class="num">Candidate score</th><th>Delta score</th>'
        f"</tr></thead><tbody>{''.join(metric_rows)}</tbody></table></div></section>"
    )

    if report.split_deltas:
        split_rows = []
        for split in report.split_deltas:
            label = "Held-out" if split.split == "held_out" else "Showcase"
            split_rows.append(
                f"<tr><td>{_esc(label)}</td>"
                f"<td>{_rate_html(split.baseline_passed, split.baseline_runs)}</td>"
                f"<td>{_rate_html(split.candidate_passed, split.candidate_runs)}</td>"
                f"<td>{_format_pp(split.pass_rate_delta)}</td></tr>"
            )
        body.append(
            '<section class="panel"><h2>Eval split</h2>'
            '<p class="muted">Held-out excludes the four Roamly landing-page showcase prompts.</p>'
            '<div class="table-wrap"><table><thead><tr>'
            "<th>Split</th><th>Baseline pass</th><th>Candidate pass</th>"
            "<th>Delta pass</th></tr></thead><tbody>"
            f"{''.join(split_rows)}</tbody></table></div></section>"
        )

    body += _change_table(
        "Regressions",
        [change for change in report.task_changes if change.change == "regression"],
        baseline_by_task,
        candidate_by_task,
    )
    body += _change_table(
        "Improvements",
        [change for change in report.task_changes if change.change == "improvement"],
        baseline_by_task,
        candidate_by_task,
    )

    added = [change for change in report.task_changes if change.change == "added"]
    removed = [change for change in report.task_changes if change.change == "removed"]
    if added or removed:
        items = [f"<li>{_badge('added', 'pass')} <code>{_esc(change.task_id)}</code></li>" for change in added]
        items += [f"<li>{_badge('removed', 'fail')} <code>{_esc(change.task_id)}</code></li>" for change in removed]
        body.append(
            '<section class="panel"><h2>Added / removed tasks</h2>'
            f'<ul class="plain">{"".join(items)}</ul></section>'
        )

    # Cost and latency.
    def _value(value: float | None, formatter: Any) -> str:
        return formatter(value) if value is not None else "n/a"

    body.append(
        '<section class="panel"><h2>Cost and latency</h2>'
        '<div class="table-wrap"><table><thead><tr>'
        '<th>Measure</th><th class="num">Baseline</th><th class="num">Candidate</th>'
        '<th class="num">Delta</th></tr></thead><tbody>'
        f"<tr><td>Mean latency (ms)</td>"
        f'<td class="num">{_value(cost.baseline_mean_latency_ms, lambda v: f"{v:.1f}")}</td>'
        f'<td class="num">{_value(cost.candidate_mean_latency_ms, lambda v: f"{v:.1f}")}</td>'
        f"<td>{_format_signed(cost.latency_delta_ms, lambda v: f'{v:+.1f}')}</td></tr>"
        f"<tr><td>Mean cost (USD)</td>"
        f'<td class="num">{_usd(cost.baseline_mean_cost_usd).removeprefix("$")}</td>'
        f'<td class="num">{_usd(cost.candidate_mean_cost_usd).removeprefix("$")}</td>'
        f"<td>{_format_signed(cost.cost_delta_usd, lambda v: _usd(v) if v >= 0 else '-' + _usd(-v))}</td></tr>"
        f"<tr><td>Total cost (USD)</td>"
        f'<td class="num">{_usd(cost.baseline_total_cost_usd).removeprefix("$")}</td>'
        f'<td class="num">{_usd(cost.candidate_total_cost_usd).removeprefix("$")}</td>'
        '<td class="num"><span class="muted">-</span></td></tr>'
        "</tbody></table></div></section>"
    )

    changed_ids = {
        change.task_id
        for change in report.task_changes
        if change.change in {"regression", "improvement"}
    }
    payload = {
        "kind": "compare",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "compare": report.model_dump(mode="json"),
        "baseline": [
            result.model_dump(mode="json")
            for result in (baseline_results or [])
            if result.task_id in changed_ids
        ],
        "candidate": [
            result.model_dump(mode="json")
            for result in (candidate_results or [])
            if result.task_id in changed_ids
        ],
    }
    return _page(title, _badge("Compare report", "accent"), body, payload)


def write_compare_html(
    report: CompareReport,
    path: str | Path,
    *,
    baseline_results: list[RunResult] | None = None,
    candidate_results: list[RunResult] | None = None,
) -> Path:
    """Write a single-file HTML comparison report."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        render_compare_html(
            report,
            baseline_results=baseline_results,
            candidate_results=candidate_results,
        ),
        encoding="utf-8",
    )
    return path
