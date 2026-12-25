"""Tests for the self-contained HTML reports."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from typer.testing import CliRunner

from verdict.cli import app
from verdict.compare import compare_runs
from verdict.html_report import (
    render_compare_html,
    render_run_html,
    write_compare_html,
    write_html,
)
from verdict.report import write_jsonl, write_markdown
from verdict.schemas import MetricResult, RunResult, Step, ToolCall, Trace

_DATA_MARKER = '<script type="application/json" id="verdict-data">'


def _result(
    task_id: str,
    *,
    passed: bool = True,
    output: Any = None,
    metadata: dict[str, Any] | None = None,
    trial: int | None = None,
    latency_ms: int = 100,
    cost_usd: float = 0.01,
) -> RunResult:
    task_meta: dict[str, Any] = dict(metadata or {})
    if trial is not None:
        task_meta["trial"] = trial
    return RunResult(
        suite="test",
        agent="agent",
        task_id=task_id,
        trace=Trace(
            task_id=task_id,
            input={"prompt": "hello prompt"},
            output=("ok" if passed else "bad") if output is None else output,
            expected={"answer": "ok"},
            latency_ms=latency_ms,
            cost_usd=cost_usd,
            metadata={"total_tokens": 42},
        ),
        metrics=[
            MetricResult(
                name="quality",
                passed=passed,
                score=1.0 if passed else 0.0,
                detail="all good" if passed else "wrong answer",
            )
        ],
        metadata=task_meta,
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
    )


def _embedded(html_text: str) -> dict[str, Any]:
    start = html_text.index(_DATA_MARKER) + len(_DATA_MARKER)
    end = html_text.index("</script>", start)
    return json.loads(html_text[start:end])


def test_run_html_is_self_contained_and_embeds_data(tmp_path: Path) -> None:
    results = [_result("a"), _result("b", passed=False)]
    path = write_html(results, tmp_path / "report.html")
    text = path.read_text(encoding="utf-8")

    assert text.startswith("<!doctype html>")
    assert "Run report" in text
    assert "Metrics" in text
    assert "Failures" in text
    assert "quality" in text
    assert "b" in text
    assert "<link" not in text
    assert "<script src" not in text

    payload = _embedded(text)
    assert payload["kind"] == "run"
    assert payload["suite"] == "test"
    assert len(payload["results"]) == 2
    assert payload["results"][1]["metrics"][0]["passed"] is False


def test_run_html_escapes_hostile_output() -> None:
    hostile = "</script><script>alert('xss')</script><b>bold</b>"
    results = [_result("a", passed=False, output=hostile)]
    text = render_run_html(results)

    assert "</script><script>" not in text
    assert "&lt;script&gt;alert" in text
    # The embedded JSON must round-trip the original string untouched.
    payload = _embedded(text)
    assert payload["results"][0]["trace"]["output"] == hostile
    # Only one real script tag: the JSON data block.
    assert len(re.findall(r"<script\b", text)) == 1


def test_run_html_shows_pass_hat_k_and_consistency() -> None:
    results = [
        _result(task_id, passed=(task_id == "a" or trial != 2), trial=trial)
        for trial in range(3)
        for task_id in ("a", "b")
    ]
    text = render_run_html(results)

    assert "Pass^3" in text
    assert "Consistency by task" in text
    payload = _embedded(text)
    assert len(payload["results"]) == 6


def test_run_html_breakdown_by_num_people() -> None:
    results = [
        _result("a", metadata={"num_people": 1}),
        _result("b", passed=False, metadata={"num_people": 2}),
    ]
    text = render_run_html(results)

    assert "Pass rate by num_people" in text
    payload = _embedded(text)
    assert payload["results"][0]["metadata"]["num_people"] == 1


def test_compare_html_shows_regression_and_details(tmp_path: Path) -> None:
    baseline = [_result("a"), _result("b")]
    candidate = [_result("a", passed=False, output="bad answer </script>"), _result("b")]

    report = compare_runs(baseline, candidate)
    path = write_compare_html(
        report,
        tmp_path / "compare.html",
        baseline_results=baseline,
        candidate_results=candidate,
    )
    text = path.read_text(encoding="utf-8")

    assert text.startswith("<!doctype html>")
    assert "Regression detected" in text
    assert "Metric deltas" in text
    assert "Regressions" in text
    assert "inspect baseline vs candidate trace" in text
    assert "bad answer &lt;/script&gt;" in text
    assert "bad answer </script>" not in text
    assert "<link" not in text

    payload = _embedded(text)
    assert payload["kind"] == "compare"
    assert payload["compare"]["regressions"] == 1
    assert [item["task_id"] for item in payload["candidate"]] == ["a"]
    assert payload["candidate"][0]["trace"]["output"] == "bad answer </script>"
    assert [item["task_id"] for item in payload["baseline"]] == ["a"]


def test_compare_html_without_regressions() -> None:
    baseline = [_result("a"), _result("b")]
    candidate = [_result("a"), _result("b", output="better ok")]

    text = render_compare_html(compare_runs(baseline, candidate))

    assert "No regressions" in text
    assert "Regression detected" not in text
    payload = _embedded(text)
    assert payload["compare"]["regressions"] == 0


def _trajectory_result(task_id: str = "a", *, passed: bool = True) -> RunResult:
    result = _result(task_id, passed=passed)
    result.trace.steps = [
        Step(
            name="router",
            status="ok",
            finished_at=0.4,
            metadata={"intent": "new_trip", "elapsed_ms": 400},
        ),
        Step(name="research", status="error", finished_at=1.2, error="search timeout"),
        Step(name="itinerary", status="ok", started_at=1.2, finished_at=2.4),
    ]
    result.trace.tool_calls = [
        ToolCall(
            name="web_search",
            status="ok",
            input={"query": "tokyo hotels"},
            output={"results": 3},
            latency_ms=450,
        ),
        ToolCall(name="weather", status="error", error="429 rate limited", latency_ms=120),
    ]
    return result


def test_run_html_renders_trajectory_and_tool_calls() -> None:
    result = _trajectory_result()
    text = render_run_html([result])

    assert "Trajectory" in text
    assert "router" in text
    assert "research" in text
    assert "search timeout" in text
    assert "+0.40s" in text
    assert "1.20 s" in text
    assert "Tool calls" in text
    assert "web_search" in text
    assert "450 ms" in text
    assert "429 rate limited" in text
    # Only one embedded data block, no external resources.
    assert len(re.findall(r"<script\b", text)) == 1
    assert "<link" not in text


def test_markdown_report_has_trajectory_summary(tmp_path: Path) -> None:
    path = write_markdown(
        [_trajectory_result("a"), _trajectory_result("b", passed=False)],
        tmp_path / "report.md",
    )
    text = path.read_text(encoding="utf-8")

    assert "## Trajectories" in text
    assert "| `a` | 3 | 2 | 2 |" in text


def test_compare_html_includes_trajectory_summary() -> None:
    baseline = [_trajectory_result("a")]
    candidate = [_trajectory_result("a", passed=False)]
    report = compare_runs(baseline, candidate)

    text = render_compare_html(
        report, baseline_results=baseline, candidate_results=candidate
    )

    assert "Trajectory (3 steps, 2 tool calls)" in text
    assert "web_search" in text


def test_cli_report_writes_markdown_and_html(tmp_path: Path) -> None:
    results = [_result("a"), _result("b", passed=False)]
    jsonl = write_jsonl(results, tmp_path / "results.jsonl")
    out = tmp_path / "out"

    runner = CliRunner()
    result = runner.invoke(
        app,
        ["report", "--input", str(jsonl), "--output", str(out)],
    )

    assert result.exit_code == 0, result.output
    assert (out / "report.md").exists()
    assert (out / "report.html").exists()
    assert _embedded((out / "report.html").read_text(encoding="utf-8"))["kind"] == "run"


def test_cli_compare_writes_html_and_gates_on_regression(tmp_path: Path) -> None:
    baseline_path = write_jsonl([_result("a"), _result("b")], tmp_path / "baseline.jsonl")
    candidate_path = write_jsonl(
        [_result("a", passed=False), _result("b")], tmp_path / "candidate.jsonl"
    )
    out = tmp_path / "compare"

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "compare",
            "--baseline",
            str(baseline_path),
            "--candidate",
            str(candidate_path),
            "--output",
            str(out),
            "--fail-on-regression",
        ],
    )

    assert result.exit_code == 1
    assert (out / "compare.json").exists()
    assert (out / "compare.md").exists()
    assert (out / "compare.html").exists()
    assert "Regression detected" in (out / "compare.html").read_text(encoding="utf-8")


def test_cli_compare_accepts_display_labels(tmp_path: Path) -> None:
    baseline_path = write_jsonl([_result("a")], tmp_path / "baseline.jsonl")
    candidate_path = write_jsonl([_result("a")], tmp_path / "candidate.jsonl")
    out = tmp_path / "compare"

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "compare",
            "--baseline",
            str(baseline_path),
            "--candidate",
            str(candidate_path),
            "--baseline-label",
            "production prompt",
            "--candidate-label",
            "new prompt",
            "--output",
            str(out),
        ],
    )

    assert result.exit_code == 0, result.output
    text = (out / "compare.html").read_text(encoding="utf-8")
    assert "production prompt" in text
    assert "new prompt" in text
    assert "No regressions" in text
