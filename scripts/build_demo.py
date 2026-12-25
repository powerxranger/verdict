"""Build the static public demo under docs/ from recorded eval runs.

The demo is fully reproducible: it reads the JSONL files under runs/ (which are
gitignored) and writes self-contained HTML pages into docs/, ready to publish
with GitHub Pages (Settings -> Pages -> Deploy from a branch -> main / docs).

Usage:
    uv run python scripts/build_demo.py
"""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from verdict.compare import compare_runs, load_results
from verdict.html_report import BASE_CSS, write_compare_html, write_html
from verdict.report import pass_hat_k, wilson_interval
from verdict.schemas import RunResult

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
DOCS = ROOT / "docs"

MEETING_RUN = RUNS / "meeting100-stratified" / "results.jsonl"
CALENDAR_RUN = RUNS / "calendar5-pass3" / "results.jsonl"
ECHO_RUN = RUNS / "echo" / "results.jsonl"
CANDIDATE_RUN = RUNS / "candidate-regression.jsonl"

LANDING_CSS = """
.hero .lead { color: var(--muted); font-size: 17px; max-width: 760px; margin: 0; }
.hero .eyebrow {
  display: inline-block;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--accent);
  margin-bottom: 10px;
}
.hero h1 { font-size: 40px; margin-bottom: 12px; }
.cta { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 20px; }
.btn {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 10px 16px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--ink);
  text-decoration: none;
  font-weight: 600;
  font-size: 14px;
}
.btn:hover { border-color: var(--accent); }
.btn.primary { background: var(--accent); border-color: var(--accent); color: #ffffff; }
.btn.primary:hover { filter: brightness(1.08); }
.links { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 14px; }
a.link-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
  text-decoration: none;
  color: var(--ink);
  background: var(--surface);
  transition: border-color 0.15s ease, transform 0.15s ease;
}
a.link-card:hover { border-color: var(--accent); transform: translateY(-1px); }
.link-title { font-weight: 700; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.link-card p { margin: 0; color: var(--muted); font-size: 13.5px; }
.link-cta { margin-top: auto; padding-top: 6px; color: var(--accent); font-weight: 600; font-size: 13.5px; }
.features { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; }
.feature h3 { font-size: 14px; margin: 0 0 4px; }
.feature p { margin: 0; color: var(--muted); font-size: 13.5px; }
.flow {
  font-family: var(--mono);
  font-size: 13px;
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px 14px;
  overflow-x: auto;
  margin: 0 0 12px;
}
.note { color: var(--muted); font-size: 13.5px; margin: 12px 0 0; }
@media (max-width: 760px) { .hero h1 { font-size: 30px; } }
"""


def _metric_stats(
    results: list[RunResult], name: str
) -> tuple[int, int, float | None]:
    passed = 0
    scored = 0
    scores: list[float] = []
    for result in results:
        for metric in result.metrics:
            if metric.name != name:
                continue
            if metric.passed is not None:
                scored += 1
                passed += int(metric.passed)
            if metric.score is not None:
                scores.append(float(metric.score))
    mean_score = sum(scores) / len(scores) if scores else None
    return passed, scored, mean_score


def _safe_json(data: Any) -> str:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return (
        payload.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _landing_html(
    meeting: list[RunResult],
    calendar: list[RunResult],
    compare_report: Any,
) -> str:
    acc_passed, acc_scored, _ = _metric_stats(meeting, "meeting_accuracy")
    _, _, recall = _metric_stats(meeting, "meeting_recall")
    _, _, gap = _metric_stats(meeting, "meeting_gap")
    acc_low, acc_high = wilson_interval(acc_passed, acc_scored)
    accuracy = acc_passed / acc_scored if acc_scored else 0.0

    calendar_passk = pass_hat_k(calendar) or {}
    k = calendar_passk.get("k", "k")
    pass_k = float(calendar_passk.get("pass_hat_k", 0.0))
    cal_passed, cal_scored, _ = _metric_stats(calendar, "calendar_accuracy")
    cal_valid_passed, cal_valid_scored, _ = _metric_stats(
        calendar, "calendar_constraints_valid"
    )

    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    payload = {
        "kind": "demo",
        "generated_at": generated,
        "meeting100": {
            "tasks": len(meeting),
            "meeting_accuracy": accuracy,
            "meeting_recall": recall,
            "meeting_gap": gap,
        },
        "calendar_pass3": {
            "runs": len(calendar),
            "k": k,
            "pass_hat_k": pass_k,
            "calendar_accuracy": cal_passed / cal_scored if cal_scored else None,
            "calendar_constraints_valid": (
                cal_valid_passed / cal_valid_scored if cal_valid_scored else None
            ),
        },
        "regression_demo": {
            "baseline": compare_report.baseline,
            "candidate": compare_report.candidate,
            "regressions": compare_report.regressions,
            "improvements": compare_report.improvements,
            "unchanged": compare_report.unchanged,
        },
    }

    def esc(value: Any) -> str:
        return html.escape(str(value), quote=True)

    cards = [
        (
            "Meeting accuracy",
            f"{accuracy:.1%}",
            f"{acc_scored} stratified tasks &middot; 95% CI {acc_low:.0%}-{acc_high:.0%}",
            "",
        ),
        (
            "Meeting recall",
            f"{recall:.1%}" if recall is not None else "n/a",
            f"valid meetings vs golden plan &middot; mean gap {gap:.1f}",
            "",
        ),
        (
            f"Calendar pass^{k}",
            f"{pass_k:.1%}",
            f"5 tasks &times; {k} trials &middot; all trials pass",
            "",
        ),
        (
            "Regressions flagged",
            str(compare_report.regressions),
            f"of {compare_report.regressions + compare_report.improvements + compare_report.unchanged} compared tasks",
            "bad",
        ),
    ]
    cards_html = "".join(
        f'<div class="card"><div class="label">{esc(label)}</div>'
        f'<div class="value{" " + tone if tone else ""}">{value}</div>'
        f'<div class="sub">{sub}</div></div>'
        for label, value, sub, tone in cards
    )

    report_links = [
        (
            "compare/regression.html",
            "Regression report",
            ("fail", f"{compare_report.regressions} regression"),
            "verdict compare diffed a 100-task baseline against a candidate with one flipped answer. "
            "It flagged the regressed task and lets you inspect both traces side by side.",
            "Open compare report",
        ),
        (
            "reports/meeting100.html",
            "Meeting planning",
            ("accent", "100 tasks"),
            "Google Natural Plan meeting planning, 10 stratified tasks per group from 1 to 10 people. "
            f"Binary accuracy is {accuracy:.1%}, but recall is {recall:.1%}: the model usually builds a "
            "valid yet suboptimal schedule. The report breaks pass rate down by number of people.",
            "Open run report",
        ),
        (
            "reports/calendar-pass3.html",
            "Calendar scheduling",
            ("accent", f"{k} trials"),
            f"5 calendar tasks repeated {k} times to measure pass^{k} ({pass_k:.1%}) and per-task "
            "consistency, plus a hard-constraint validity metric that is independent of the golden answer.",
            "Open run report",
        ),
        (
            "reports/echo.html",
            "Harness self-check",
            ("pass", "100%"),
            "The deterministic echo suite verifies the runner, metrics, and reports end to end without "
            "spending tokens. It runs in CI on every pull request.",
            "Open run report",
        ),
    ]
    links_html = "".join(
        f'<a class="link-card" href="{esc(href)}">'
        f'<div class="link-title">{esc(title)} <span class="badge {kind}">{esc(badge)}</span></div>'
        f"<p>{esc(description)}</p>"
        f'<span class="link-cta">{esc(cta)} &rarr;</span></a>'
        for href, title, (kind, badge), description, cta in report_links
    )

    features = [
        (
            "Official-style metrics",
            "Natural Plan uses the benchmark's constraint validator, so a different valid schedule can "
            "earn the same score. Partial-credit recall and gap metrics expose progress the binary score hides.",
        ),
        (
            "Uncertainty, not just a number",
            "Every pass rate carries a 95% Wilson confidence interval. Repeated trials report pass^k, "
            "so flaky agents are visible instead of hidden behind a single average.",
        ),
        (
            "Regression detection",
            "verdict compare reports metric deltas, per-task regressions and improvements, and exits "
            "non-zero when any task regresses, which makes it a CI gate.",
        ),
        (
            "Self-contained reports",
            "Every report is a single HTML file with inline CSS and embedded JSON. No server, no database, "
            "works offline, and can be published as a static page.",
        ),
    ]
    features_html = "".join(
        f'<div class="feature"><h3>{esc(title)}</h3><p>{esc(body)}</p></div>'
        for title, body in features
    )

    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            '<meta name="generator" content="Verdict">',
            "<title>Verdict - evals for LLM agents</title>",
            f"<style>{BASE_CSS}{LANDING_CSS}</style>",
            "</head>",
            "<body>",
            '<header class="topbar"><div class="wrap">'
            '<div class="brand"><span class="logo">V</span> Verdict</div>'
            '<span class="badge accent">Public demo</span></div></header>',
            '<main class="wrap">',
            '<section class="hero">',
            '<div class="eyebrow">Evaluation harness for LLM agents</div>',
            "<h1>pytest for LLM agents.</h1>",
            '<p class="lead">Verdict runs an agent against a suite of tasks, scores every trace with '
            "deterministic metrics, and tells you whether your last change made things better or worse. "
            "Every page linked here is a real, self-contained report generated by the CLI on the "
            "Google Natural Plan benchmark.</p>",
            '<div class="cta">'
            '<a class="btn primary" href="compare/regression.html">See a regression caught &rarr;</a>'
            '<a class="btn" href="reports/meeting100.html">Open the 100-task run</a>'
            '<a class="btn" href="#how">How it works</a>'
            "</div>",
            "</section>",
            f'<section class="cards" style="margin-top:28px">{cards_html}</section>',
            '<section class="panel"><h2>Live reports</h2>'
            f'<div class="links">{links_html}</div></section>',
            '<section class="panel"><h2>What Verdict measures</h2>'
            f'<div class="features">{features_html}</div></section>',
            '<section class="panel" id="how"><h2>How it works</h2>',
            '<pre class="flow">Task ──&gt; Agent ──&gt; Trace ──&gt; Suite.score() ──&gt; MetricResult ──&gt; RunResult</pre>',
            '<pre class="flow">uv run verdict run --suite natural_plan --subset meeting --limit 10 --stratify --output runs/meeting\n'
            "uv run verdict compare --baseline baseline.jsonl --candidate runs/meeting/results.jsonl --fail-on-regression</pre>",
            '<p class="note">One runner works for static benchmarks and multi-step agent traces; '
            "benchmark adapters live in <code>suites/</code> while the core stays generic. "
            "The GitHub Action in <code>.github/workflows/eval-gate.yml</code> runs unit tests, a "
            "deterministic self-check, and a live 10-task regression gate on every pull request.</p>",
            "</section>",
            f'<footer>Generated offline by Verdict on {esc(generated)}. '
            "Data is embedded in each report as JSON.</footer>",
            "</main>",
            '<script type="application/json" id="verdict-data">'
            f"{_safe_json(payload)}</script>",
            "</body>",
            "</html>",
        ]
    )


def main() -> None:
    missing = [
        str(path.relative_to(ROOT))
        for path in (MEETING_RUN, CALENDAR_RUN, ECHO_RUN, CANDIDATE_RUN)
        if not path.exists()
    ]
    if missing:
        raise SystemExit(
            "Missing recorded run files: "
            + ", ".join(missing)
            + ". Generate them with `verdict run` first (see README)."
        )

    meeting = load_results(MEETING_RUN)
    calendar = load_results(CALENDAR_RUN)
    echo = load_results(ECHO_RUN)
    candidate = load_results(CANDIDATE_RUN)

    report = compare_runs(
        meeting,
        candidate,
        baseline_label="meeting-100 baseline (deepseek-chat)",
        candidate_label="simulated regression (1 task flipped)",
    )

    written: list[Path] = []
    written.append(write_html(meeting, DOCS / "reports" / "meeting100.html"))
    written.append(write_html(calendar, DOCS / "reports" / "calendar-pass3.html"))
    written.append(write_html(echo, DOCS / "reports" / "echo.html"))
    written.append(
        write_compare_html(
            report,
            DOCS / "compare" / "regression.html",
            baseline_results=meeting,
            candidate_results=candidate,
        )
    )

    index_path = DOCS / "index.html"
    index_path.write_text(_landing_html(meeting, calendar, report), encoding="utf-8")
    written.append(index_path)

    nojekyll = DOCS / ".nojekyll"
    nojekyll.write_text("", encoding="utf-8")

    for path in written:
        print(f"Wrote {path.relative_to(ROOT)} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
