"""Tests for run comparison and regression detection."""

from __future__ import annotations

from verdict.compare import compare_runs, write_compare_markdown
from verdict.schemas import MetricResult, RunResult, Trace


def _result(
    task_id: str,
    *,
    passed: bool = True,
    latency_ms: int = 100,
    cost_usd: float = 0.01,
) -> RunResult:
    return RunResult(
        suite="test",
        agent="agent",
        task_id=task_id,
        trace=Trace(
            task_id=task_id,
            input={},
            output="ok" if passed else "bad",
            latency_ms=latency_ms,
            cost_usd=cost_usd,
        ),
        metrics=[
            MetricResult(
                name="quality",
                passed=passed,
                score=1.0 if passed else 0.0,
            )
        ],
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
    )


def test_identical_runs_have_no_changes() -> None:
    baseline = [_result("a"), _result("b")]
    candidate = [_result("a"), _result("b")]

    report = compare_runs(baseline, candidate)

    assert report.regressions == 0
    assert report.improvements == 0
    assert report.unchanged == 2
    assert report.metric_deltas[0].pass_rate_delta == 0.0


def test_regression_is_detected() -> None:
    baseline = [_result("a"), _result("b")]
    candidate = [_result("a", passed=False), _result("b")]

    report = compare_runs(baseline, candidate)

    assert report.regressions == 1
    assert report.improvements == 0
    assert report.unchanged == 1

    regression = next(change for change in report.task_changes if change.change == "regression")
    assert regression.task_id == "a"
    assert regression.candidate_failed_metrics == ["quality"]

    delta = report.metric_deltas[0]
    assert delta.pass_rate_delta == -0.5


def test_improvement_is_detected() -> None:
    baseline = [_result("a", passed=False), _result("b")]
    candidate = [_result("a"), _result("b")]

    report = compare_runs(baseline, candidate)

    assert report.improvements == 1
    assert report.regressions == 0
    assert report.metric_deltas[0].pass_rate_delta == 0.5


def test_added_and_removed_tasks() -> None:
    baseline = [_result("a"), _result("b")]
    candidate = [_result("a"), _result("c")]

    report = compare_runs(baseline, candidate)

    assert report.added == 1
    assert report.removed == 1
    changes = {change.task_id: change.change for change in report.task_changes}
    assert changes["b"] == "removed"
    assert changes["c"] == "added"


def test_cost_and_latency_deltas() -> None:
    baseline = [_result("a", latency_ms=100, cost_usd=0.01)]
    candidate = [_result("a", latency_ms=150, cost_usd=0.02)]

    report = compare_runs(baseline, candidate)
    cost = report.cost_latency

    assert cost.latency_delta_ms == 50.0
    assert abs(cost.cost_delta_usd - 0.01) < 1e-9
    assert abs(cost.baseline_total_cost_usd - 0.01) < 1e-9
    assert abs(cost.candidate_total_cost_usd - 0.02) < 1e-9


def test_markdown_formats_sub_cent_costs(tmp_path) -> None:
    baseline = [_result("a", cost_usd=0.000378)]
    candidate = [_result("a", cost_usd=0.000400)]

    report = compare_runs(baseline, candidate)
    path = write_compare_markdown(report, tmp_path / "compare.md")
    text = path.read_text(encoding="utf-8")

    assert "0.000378" in text
    assert "0.000400" in text
    assert "+0.000022" in text
    assert "| Mean cost (USD) | 0.0 |" not in text


def test_markdown_report_contains_sections(tmp_path) -> None:
    baseline = [_result("a"), _result("b")]
    candidate = [_result("a", passed=False), _result("b")]

    report = compare_runs(baseline, candidate)
    path = write_compare_markdown(report, tmp_path / "compare.md")
    text = path.read_text(encoding="utf-8")

    assert "Verdict Compare" in text
    assert "Regressions" in text
    assert "Metric deltas" in text
    assert "Cost and latency" in text
    assert "`a`" in text
