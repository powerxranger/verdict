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

from verdict.calibration import build_calibration, load_labels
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
ROAMLY_RUN = RUNS / "roamly-17-release-judged" / "results.jsonl"
ROAMLY_JUDGE_V2_RUN = RUNS / "roamly-17-release-judged-v2" / "results.jsonl"
HUMAN_LABELS = ROOT / "data" / "roamly" / "human_labels.json"
ROAMLY_BEFORE_RUN = RUNS / "roamly-17" / "results.jsonl"
ROAMLY_AFTER_RUN = RUNS / "roamly-17-after" / "results.jsonl"
ROAMLY_QUALITY_BEFORE_RUN = RUNS / "roamly-17-judged" / "results.jsonl"
ROAMLY_QUALITY_AFTER_RUN = RUNS / "roamly-17-release-judged" / "results.jsonl"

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
.lead-small { color: var(--muted); margin: 0 0 14px; font-size: 14px; max-width: 780px; }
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
.cal-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; }
.cal-item { border: 1px solid var(--border); border-radius: 10px; background: var(--surface-2); padding: 12px 14px; }
.cal-item .label { font-size: 11.5px; font-weight: 600; letter-spacing: 0.05em; text-transform: uppercase; color: var(--muted); }
.cal-item .v2 { font-size: 25px; font-weight: 700; letter-spacing: -0.02em; margin-top: 4px; line-height: 1.15; }
.cal-item .v1 { color: var(--muted); font-size: 13px; margin-top: 2px; }
.cal-item .sub { color: var(--muted); font-size: 12px; margin-top: 3px; }
table.cal td.err-ok { color: var(--green); font-weight: 600; }
table.cal td.err-near { color: var(--amber); font-weight: 600; }
table.cal td.err-far { color: var(--red); font-weight: 600; }
.cal-anchors li { margin: 6px 0; }
.back-link { color: var(--accent); text-decoration: none; font-weight: 600; }
@media (max-width: 760px) { .hero h1 { font-size: 30px; } }
"""


def _fmt2(value: Any) -> str:
    return "n/a" if value is None else f"{float(value):.2f}"


def _pct(value: Any, places: int = 0) -> str:
    return "n/a" if value is None else f"{float(value) * 100:.{places}f}%"


def _calibration_summary(cal_v1: Any, cal_v2: Any) -> dict[str, Any]:
    rows_v1 = {row["task_id"]: row for row in cal_v1["rows"]}
    rows_v2 = {row["task_id"]: row for row in cal_v2["rows"]}
    task_ids = [row["task_id"] for row in cal_v2["rows"]]

    def _mean(values: list[float]) -> float:
        return sum(values) / len(values) if values else 0.0

    human_mean = _mean([rows_v2[task_id]["human"] for task_id in task_ids])
    v1_judges = [rows_v1[task_id]["judge"] for task_id in task_ids if task_id in rows_v1]
    v2_judges = [rows_v2[task_id]["judge"] for task_id in task_ids]
    return {
        "n": len(task_ids),
        "human_mean": human_mean,
        "v1_mean": _mean(v1_judges),
        "v2_mean": _mean(v2_judges),
        "v2_pass": sum(1 for value in v2_judges if value >= 3.5),
        "rows_v1": rows_v1,
        "rows_v2": rows_v2,
        "task_ids": task_ids,
        "metrics_v1": cal_v1["metrics"],
        "metrics_v2": cal_v2["metrics"],
        "payload": {
            "v1": {"metrics": cal_v1["metrics"], "rows": cal_v1["rows"]},
            "v2": {"metrics": cal_v2["metrics"], "rows": cal_v2["rows"]},
        },
    }


def _calibration_html(cal_v1: Any, cal_v2: Any, generated: str) -> str:
    summary = _calibration_summary(cal_v1, cal_v2)
    m1 = summary["metrics_v1"]
    m2 = summary["metrics_v2"]
    rows_v1 = summary["rows_v1"]
    rows_v2 = summary["rows_v2"]
    n = summary["n"]
    human_mean = summary["human_mean"]
    v1_mean = summary["v1_mean"]
    v2_mean = summary["v2_mean"]
    v2_pass = summary["v2_pass"]

    metric_cards = [
        (
            "Mean absolute error",
            _fmt2(m2["mae"]),
            _fmt2(m1["mae"]),
            "1-5 scale, lower is better",
        ),
        (
            "Within 1 point",
            _pct(m2["within_one_agreement"]),
            _pct(m1["within_one_agreement"]),
            "share of plans within ±1 of the human label",
        ),
        (
            "Spearman rank correlation",
            _fmt2(m2["spearman"]),
            _fmt2(m1["spearman"]),
            "rank agreement; v1 had a slight negative signal",
        ),
        (
            "Quadratic weighted kappa",
            _fmt2(m2["quadratic_weighted_kappa"]),
            _fmt2(m1["quadratic_weighted_kappa"]),
            "rounded scores; v1 had no agreement beyond chance",
        ),
        (
            "Exact agreement",
            _pct(m2["exact_agreement"], 1),
            _pct(m1["exact_agreement"], 1),
            "human integer equals the judge's fractional mean",
        ),
        (
            "Mean score vs human",
            f"{v2_mean:.2f} / 5",
            f"{v1_mean:.2f} / 5",
            f"human mean {human_mean:.2f} / 5",
        ),
    ]
    cards_html = "".join(
        f'<div class="cal-item"><div class="label">{html.escape(label)}</div>'
        f'<div class="v2">{html.escape(v2)}</div>'
        f'<div class="v1">rubric v1: {html.escape(v1)}</div>'
        f'<div class="sub">{html.escape(sub)}</div></div>'
        for label, v2, v1, sub in metric_cards
    )

    def _err_class(error: float) -> str:
        if error <= 0.5:
            return "err-ok"
        if error <= 1.0:
            return "err-near"
        return "err-far"

    table_rows = []
    for task_id in summary["task_ids"]:
        v1_row = rows_v1.get(task_id)
        v2_row = rows_v2[task_id]
        v1_judge = f"{v1_row['judge']:.2f}" if v1_row else "n/a"
        v1_error = f"{v1_row['abs_error']:.2f}" if v1_row else "n/a"
        v1_class = _err_class(v1_row["abs_error"]) if v1_row else ""
        table_rows.append(
            f'<tr><td><code>{html.escape(task_id)}</code></td>'
            f'<td class="num">{v2_row["human"]:.0f}</td>'
            f'<td class="num">{v1_judge}</td>'
            f'<td class="num {v1_class}">{v1_error}</td>'
            f'<td class="num">{v2_row["judge"]:.2f}</td>'
            f'<td class="num {_err_class(v2_row["abs_error"])}">{v2_row["abs_error"]:.2f}</td></tr>'
        )
    table_html = (
        '<div class="table-wrap"><table class="cal"><thead><tr>'
        "<th>Task</th><th class=\"num\">Human</th><th class=\"num\">Judge v1</th>"
        "<th class=\"num\">v1 error</th><th class=\"num\">Judge v2</th>"
        "<th class=\"num\">v2 error</th></tr></thead><tbody>"
        + "".join(table_rows)
        + "</tbody></table></div>"
    )

    anchors = (
        '<ul class="plain cal-anchors">'
        "<li><strong>Explicit anchors:</strong> 5 = would use as-is; 4 = good with only "
        "cosmetic nits; 3 = usable but needs at least one real fix; 2 = several real "
        "problems or one serious defect; 1 = wrong or unusable.</li>"
        "<li><strong>Material defects cap the score:</strong> budget figures that do not add "
        "up, date/season contradictions, unresolved arrival or return logistics, a dropped "
        "earlier-turn requirement, needless backtracking, excessive hotel changes, or "
        "unjustified upgrades block a 4+ and cap the affected criterion at 3.</li>"
        "<li><strong>Pre-scoring checks:</strong> add up the budget, verify dates and season "
        "against the request and activities, confirm earlier-turn requirements are still "
        "respected, and sanity-check the route order against arrival and departure cities.</li>"
        "<li><strong>Unchanged:</strong> the same five criteria, the same judge model "
        "(<code>deepseek-chat</code>), and the same 3.5 pass threshold. Only the 12 saved "
        "plans were re-judged (about $0.02; no new Roamly runs).</li>"
        "</ul>"
    )

    limitations = (
        '<ul class="plain">'
        "<li><strong>Small sample:</strong> n = 12 plans from one release run, so rank "
        "statistics are noisy and one label can move Spearman noticeably.</li>"
        "<li><strong>Single reviewer:</strong> labels are one strict review against the 1-5 "
        "anchors, saved in <code>data/roamly/human_labels.json</code>; they are not a "
        "multi-rater consensus.</li>"
        "<li><strong>In-sample tuning:</strong> rubric v2 was tightened after inspecting "
        "these labels, so part of the v1 to v2 gain is in-sample. A held-out label set and "
        "a second reviewer are the next step.</li>"
        f"<li><strong>Run reports use rubric v1:</strong> <a href=\"roamly.html\">roamly.html</a> "
        "and <a href=\"../compare/roamly-quality.html\">roamly-quality.html</a> keep v1 judge "
        "scores so their before/after comparisons stay on one rubric. Under v2 these same "
        f"12 release plans average {v2_mean:.2f} / 5 ({v2_pass}/{n} at the 3.5 threshold).</li>"
        "<li><strong>Known disagreement - Iceland 6-day Ring Road:</strong> the human review "
        "gave <code>iceland-ring-road-6d</code> 4/5 for honestly narrowing an impossible Ring "
        "Road request to the South Coast &amp; Golden Circle (with the 7-8 day trade-off "
        "explained), while the v2 judge scores it 3.0-3.4/5 and treats the narrowed route as "
        "a dropped requirement; the judge also catches a real parallel-planning gap where "
        "hotels pick an overnight base the itinerary never uses. The task stays in the suite "
        "and smoke tier - removing an inconvenient failure would weaken the eval.</li>"
        "</ul>"
    )

    payload = {
        "kind": "calibration",
        "generated_at": generated,
        "labels": "data/roamly/human_labels.json",
        "v1": {"metrics": m1, "rows": cal_v1["rows"]},
        "v2": {"metrics": m2, "rows": cal_v2["rows"]},
    }

    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            '<meta name="generator" content="Verdict">',
            "<title>Roamly judge calibration - Verdict</title>",
            f"<style>{BASE_CSS}{LANDING_CSS}</style>",
            "</head>",
            "<body>",
            '<header class="topbar"><div class="wrap">'
            '<a class="brand" href="../index.html" style="text-decoration:none;color:inherit">'
            '<span class="logo">V</span> Verdict</a>'
            '<span class="badge accent">Judge calibration</span></div></header>',
            '<main class="wrap">',
            '<section class="hero">',
            '<div class="eyebrow">Human calibration study &middot; Roamly AI</div>',
            "<h1>Judge calibration: rubric v1 &rarr; v2</h1>",
            '<p class="lead">A strict 12-plan human review found the original LLM judge '
            "lenient: it scored every plan 3.6-4.2 even when a reviewer flagged budget, "
            "season, route, or multi-turn defects. Tightening the scoring anchors and adding "
            "a material-defect cap improved agreement on the same saved plans, with no new "
            "agent runs. <a class=\"back-link\" href=\"../index.html\">&larr; Back to demo</a></p>",
            "</section>",
            f'<section class="cal-grid">{cards_html}</section>',
            '<section class="panel" style="margin-top:20px"><h2>Per-plan scores</h2>'
            '<p class="note" style="margin:0 0 12px">Human labels come from a strict '
            "single-reviewer pass using the anchors 5 = would use as-is through 1 = wrong or "
            "unusable. Error is the absolute gap from the human label.</p>"
            f"{table_html}</section>",
            '<section class="panel"><h2>What changed in rubric v2</h2>'
            f"{anchors}</section>",
            '<section class="panel"><h2>Limitations</h2>'
            f"{limitations}</section>",
            f'<footer>Generated offline by Verdict on {html.escape(generated)}. '
            "Data is embedded in this file as JSON (<code>#verdict-data</code>).</footer>",
            "</main>",
            '<script type="application/json" id="verdict-data">'
            f"{_safe_json(payload)}</script>",
            "</body>",
            "</html>",
        ]
    )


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
    roamly: list[RunResult] | None = None,
    roamly_fix: Any = None,
    roamly_quality: Any = None,
    calibration: dict[str, Any] | None = None,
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

    roamly = roamly or []
    plan_results = [
        result
        for result in roamly
        if isinstance(result.trace.output, dict)
        and isinstance(result.trace.output.get("plan"), dict)
    ]
    struct_passed = sum(
        1
        for result in plan_results
        if all(
            m.passed is not False
            for m in result.metrics
            if m.name != "plan_quality" and not m.name.startswith("judge_")
        )
    )
    pq_passed, pq_scored, pq_mean_score = _metric_stats(roamly, "plan_quality")
    pq_mean_5 = (pq_mean_score or 0.0) * 5.0
    plan_steps = len(plan_results[0].trace.steps) if plan_results else 0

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
        "roamly": {
            "runs": len(roamly),
            "plan_tasks": len(plan_results),
            "structural_checks_passed": struct_passed,
            "judge_pass": pq_passed,
            "judge_scored": pq_scored,
            "judge_mean_5": pq_mean_5,
            "steps_per_plan": plan_steps,
        },
        "roamly_fix": (
            {
                "regressions": roamly_fix.regressions,
                "improvements": roamly_fix.improvements,
                "unchanged": roamly_fix.unchanged,
            }
            if roamly_fix is not None
            else None
        ),
        "roamly_quality": (
            {
                "regressions": roamly_quality.regressions,
                "improvements": roamly_quality.improvements,
                "unchanged": roamly_quality.unchanged,
            }
            if roamly_quality is not None
            else None
        ),
        "roamly_calibration": (
            {
                "n": calibration["n"],
                "human_mean": calibration["human_mean"],
                "judge_v1_mean": calibration["v1_mean"],
                "judge_v2_mean": calibration["v2_mean"],
                "judge_v2_pass": calibration["v2_pass"],
                "v1": calibration["metrics_v1"],
                "v2": calibration["metrics_v2"],
            }
            if calibration is not None
            else None
        ),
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

    if roamly:
        cards += [
            (
                "Roamly plan checks",
                f"{struct_passed}/{len(plan_results)}",
                "own travel planner · structural checks",
                "good" if plan_results and struct_passed == len(plan_results) else "",
            ),
            (
                "Roamly judge quality",
                f"{pq_mean_5:.2f}/5",
                f"{pq_passed}/{pq_scored} plans pass the 3.5 threshold (rubric v1)",
                "good" if pq_scored and pq_passed / pq_scored >= 0.5 else "",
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

    roamly_panel = ""
    if roamly and plan_results:
        categories = [str(result.metadata.get("category") or "") for result in roamly]
        n_plan = sum(1 for value in categories if value == "plan")
        n_multi = sum(1 for value in categories if value == "multi_turn")
        n_conv = sum(1 for value in categories if value == "conversation")
        fix_card = ""
        if roamly_fix is not None:
            fix_card = (
                '<a class="link-card" href="compare/roamly-fix.html">'
                '<div class="link-title">Router fix comparison '
                f'<span class="badge pass">{roamly_fix.improvements} fixed, '
                f"{roamly_fix.regressions} regressions</span></div>"
                "<p>The eval caught a missing-origin guardrail slip: Roamly planned a local "
                "Tokyo trip instead of asking where the traveler flies from. A code-level "
                "clarification guard fixed it, and the same 17 tasks moved from 94.1% to 100% "
                "response-type accuracy with no regressions.</p>"
                '<span class="link-cta">Open comparison &rarr;</span></a>'
            )
        quality_card = ""
        if roamly_quality is not None:
            deltas = {delta.name: delta for delta in roamly_quality.metric_deltas}
            pq = deltas.get("plan_quality")
            gr = deltas.get("judge_grounding")
            pq_before_5 = (pq.baseline_mean_score or 0.0) * 5.0 if pq else 0.0
            pq_after_5 = (pq.candidate_mean_score or 0.0) * 5.0 if pq else 0.0
            pq_before = (
                (pq.baseline_passed or 0) / pq.baseline_scored * 100.0
                if pq and pq.baseline_scored
                else 0.0
            )
            pq_after = (
                (pq.candidate_passed or 0) / pq.candidate_scored * 100.0
                if pq and pq.candidate_scored
                else 0.0
            )
            gr_before_5 = (gr.baseline_mean_score or 0.0) * 5.0 if gr else 0.0
            gr_after_5 = (gr.candidate_mean_score or 0.0) * 5.0 if gr else 0.0
            quality_card = (
                '<a class="link-card" href="compare/roamly-quality.html">'
                '<div class="link-title">Quality fixes comparison '
                f'<span class="badge pass">judge {pq_before_5:.2f} &rarr; {pq_after_5:.2f} / 5</span></div>'
                "<p>Seasonal weather grounding, realistic pacing, multi-city stays, and reconciled "
                f"budgets, scored with rubric v1. Judge pass rate moved from {pq_before:.1f}% to "
                f"{pq_after:.1f}%, grounding from {gr_before_5:.1f} to {gr_after_5:.1f} / 5, with "
                "no regressions.</p>"
                '<span class="link-cta">Open comparison &rarr;</span></a>'
            )
        calibration_card = ""
        if calibration is not None:
            cal_m1 = calibration["metrics_v1"]
            cal_m2 = calibration["metrics_v2"]
            calibration_card = (
                '<a class="link-card" href="reports/roamly-calibration.html">'
                '<div class="link-title">Judge calibration vs human labels '
                f'<span class="badge accent">MAE {_fmt2(cal_m1["mae"])} &rarr; {_fmt2(cal_m2["mae"])}</span> '
                f'<span class="badge pass">within-1 {_pct(cal_m1["within_one_agreement"])} &rarr; '
                f'{_pct(cal_m2["within_one_agreement"])}</span></div>'
                "<p>A strict 12-plan human review found rubric v1 lenient: "
                f"mean {calibration['v1_mean']:.2f} vs human {calibration['human_mean']:.2f}, "
                f"Spearman {_fmt2(cal_m1['spearman'])}. Tightening the anchors so material "
                "defects cap scores lifted Spearman to "
                f"{_fmt2(cal_m2['spearman'])} and weighted kappa to "
                f"{_fmt2(cal_m2['quadratic_weighted_kappa'])} on the same saved plans, with no "
                "new agent runs.</p>"
                '<span class="link-cta">Open calibration report &rarr;</span></a>'
            )
        roamly_panel = (
            '<section class="panel"><h2>Roamly AI: evaluating my own agent</h2>'
            '<p class="lead-small">Verdict calls my other project, a live LangGraph travel '
            "planner, over its HTTP API and records each graph node's start and completion "
            "as trace steps. Deterministic checks cover routing, clarification turns, "
            "duration policy, day count, destinations, plan sections, and follow-up edits; "
            "an LLM judge with a fixed rubric rates open-ended quality. The eval caught a "
            "real missing-origin bug and weather, pacing, and budget quality gaps in Roamly; "
            "every fix was verified with <code>verdict compare</code>. Run reports keep "
            "rubric v1 judge scores for comparability; the calibration card shows the "
            "tightened v2 rubric.</p>"
            '<div class="links">'
            '<a class="link-card" href="reports/roamly.html">'
            '<div class="link-title">Roamly AI run report '
            f'<span class="badge pass">{struct_passed}/{len(plan_results)} plans pass checks</span> '
            f'<span class="badge accent">judge {pq_passed}/{pq_scored} at 3.5+ (v1)</span></div>'
            f"<p>{len(roamly)} live tasks: {n_plan} single-turn plan requests, {n_multi} "
            "multi-turn conversations (clarify missing details, then plan; add a day trip), and "
            f"{n_conv} routing and advice cases. Every plan shows a {plan_steps}-node trajectory "
            "timeline with node durations, per-metric Wilson intervals, and the judge's scores "
            "and rationales for all five rubric criteria.</p>"
            '<span class="link-cta">Open Roamly report &rarr;</span></a>'
            f"{fix_card}{quality_card}{calibration_card}</div></section>"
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
            "Google Natural Plan benchmark and on my own Roamly AI travel planner.</p>",
            '<div class="cta">'
            '<a class="btn primary" href="compare/regression.html">See a regression caught &rarr;</a>'
            '<a class="btn" href="reports/meeting100.html">Open the 100-task run</a>'
            '<a class="btn" href="#how">How it works</a>'
            "</div>",
            "</section>",
            f'<section class="cards" style="margin-top:28px">{cards_html}</section>',
            '<section class="panel"><h2>Live reports</h2>'
            f'<div class="links">{links_html}</div></section>',
            roamly_panel,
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
        for path in (
            MEETING_RUN,
            CALENDAR_RUN,
            ECHO_RUN,
            CANDIDATE_RUN,
            ROAMLY_RUN,
            ROAMLY_JUDGE_V2_RUN,
            HUMAN_LABELS,
            ROAMLY_BEFORE_RUN,
            ROAMLY_AFTER_RUN,
            ROAMLY_QUALITY_BEFORE_RUN,
            ROAMLY_QUALITY_AFTER_RUN,
        )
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
    roamly = load_results(ROAMLY_RUN)
    roamly_v2 = load_results(ROAMLY_JUDGE_V2_RUN)
    labels = load_labels(HUMAN_LABELS)
    roamly_before = load_results(ROAMLY_BEFORE_RUN)
    roamly_after = load_results(ROAMLY_AFTER_RUN)
    roamly_quality_before = load_results(ROAMLY_QUALITY_BEFORE_RUN)
    roamly_quality_after = load_results(ROAMLY_QUALITY_AFTER_RUN)
    cal_v1 = build_calibration(labels, roamly)
    cal_v2 = build_calibration(labels, roamly_v2)
    calibration = _calibration_summary(cal_v1, cal_v2)

    report = compare_runs(
        meeting,
        candidate,
        baseline_label="meeting-100 baseline (deepseek-chat)",
        candidate_label="simulated regression (1 task flipped)",
    )
    roamly_fix = compare_runs(
        roamly_before,
        roamly_after,
        baseline_label="before: no missing-origin guard",
        candidate_label="after: missing-origin guard",
    )
    roamly_quality = compare_runs(
        roamly_quality_before,
        roamly_quality_after,
        baseline_label="before: quality fixes",
        candidate_label="after: seasonal weather, pacing, budget & hotel fixes",
    )

    written: list[Path] = []
    written.append(write_html(meeting, DOCS / "reports" / "meeting100.html"))
    written.append(write_html(calendar, DOCS / "reports" / "calendar-pass3.html"))
    written.append(write_html(echo, DOCS / "reports" / "echo.html"))
    written.append(write_html(roamly, DOCS / "reports" / "roamly.html"))
    written.append(
        write_compare_html(
            report,
            DOCS / "compare" / "regression.html",
            baseline_results=meeting,
            candidate_results=candidate,
        )
    )
    written.append(
        write_compare_html(
            roamly_fix,
            DOCS / "compare" / "roamly-fix.html",
            baseline_results=roamly_before,
            candidate_results=roamly_after,
        )
    )
    written.append(
        write_compare_html(
            roamly_quality,
            DOCS / "compare" / "roamly-quality.html",
            baseline_results=roamly_quality_before,
            candidate_results=roamly_quality_after,
        )
    )

    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    calibration_path = DOCS / "reports" / "roamly-calibration.html"
    calibration_path.write_text(
        _calibration_html(cal_v1, cal_v2, generated),
        encoding="utf-8",
    )
    written.append(calibration_path)

    index_path = DOCS / "index.html"
    index_path.write_text(
        _landing_html(
            meeting,
            calendar,
            report,
            roamly,
            roamly_fix,
            roamly_quality,
            calibration=calibration,
        ),
        encoding="utf-8",
    )
    written.append(index_path)

    nojekyll = DOCS / ".nojekyll"
    nojekyll.write_text("", encoding="utf-8")

    for path in written:
        print(f"Wrote {path.relative_to(ROOT)} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
