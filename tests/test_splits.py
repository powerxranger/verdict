"""Tests for held-out vs public-sample split reporting."""

from __future__ import annotations

import json
from pathlib import Path

from verdict.compare import compare_runs, write_compare_markdown
from verdict.html_report import render_compare_html, render_run_html
from verdict.report import write_markdown
from verdict.schemas import MetricResult, RunResult, Trace
from verdict.splits import split_breakdown, split_label


def _run(
    task_id: str,
    *,
    suite: str = "roamly",
    passed: bool = True,
    public_sample: bool = False,
) -> RunResult:
    metadata: dict = {"category": "plan"}
    if public_sample:
        metadata["public_sample"] = True
    return RunResult(
        suite=suite,
        agent="roamly",
        task_id=task_id,
        trace=Trace(
            task_id=task_id,
            input={"message": "Plan a trip"},
            output={"response_type": "plan"},
        ),
        metrics=[MetricResult(name="quality", passed=passed, score=1.0 if passed else 0.0)],
        metadata=metadata,
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
    )


def test_split_label_and_breakdown_for_roamly() -> None:
    assert split_label({"public_sample": True}) == "showcase"
    assert split_label({}) == "held_out"

    results = [
        _run("held-1"),
        _run("held-2", passed=False),
        _run("sample-1", public_sample=True),
    ]
    rows = {row["split"]: row for row in split_breakdown(results)}
    assert rows["held_out"] == {"split": "held_out", "runs": 2, "passed": 1, "pass_rate": 0.5}
    assert rows["showcase"] == {"split": "showcase", "runs": 1, "passed": 1, "pass_rate": 1.0}


def test_split_breakdown_empty_for_non_roamly_without_public_metadata() -> None:
    assert split_breakdown([_run("a", suite="natural_plan")]) == []
    rows = split_breakdown(
        [_run("a", suite="natural_plan", public_sample=True), _run("b", suite="natural_plan")]
    )
    assert {row["split"] for row in rows} == {"held_out", "showcase"}


def test_markdown_and_html_reports_show_split_breakdown(tmp_path: Path) -> None:
    results = [
        _run("held-1"),
        _run("held-2", passed=False),
        _run("sample-1", public_sample=True),
    ]
    md_path = write_markdown(results, tmp_path / "report.md")
    markdown = md_path.read_text(encoding="utf-8")
    assert "## Eval split" in markdown
    assert "| Held-out | 2 | 1 |" in markdown
    assert "| Showcase | 1 | 1 |" in markdown

    html = render_run_html(results)
    assert "Eval split" in html
    assert "Held-out pass rate" in html
    assert "Showcase (public samples)" in html


def test_compare_reports_split_deltas(tmp_path: Path) -> None:
    baseline = [
        _run("held-1"),
        _run("held-2", passed=False),
        _run("sample-1", public_sample=True),
    ]
    candidate = [
        _run("held-1"),
        _run("held-2"),
        _run("sample-1", passed=False, public_sample=True),
    ]
    report = compare_runs(baseline, candidate)
    splits = {delta.split: delta for delta in report.split_deltas}
    assert splits["held_out"].baseline_pass_rate == 0.5
    assert splits["held_out"].candidate_pass_rate == 1.0
    assert splits["held_out"].pass_rate_delta == 0.5
    assert splits["showcase"].baseline_pass_rate == 1.0
    assert splits["showcase"].candidate_pass_rate == 0.0
    assert splits["showcase"].pass_rate_delta == -1.0

    md_path = write_compare_markdown(report, tmp_path / "compare.md")
    text = md_path.read_text(encoding="utf-8")
    assert "## Eval split" in text
    assert "| Held-out |" in text
    assert "| Showcase |" in text
    html = render_compare_html(report)
    assert "Eval split" in html
    assert "Held-out" in html


def test_compare_without_split_metadata_has_no_split_rows() -> None:
    baseline = [_run("a", suite="natural_plan")]
    candidate = [_run("a", suite="natural_plan", passed=False)]
    report = compare_runs(baseline, candidate)
    assert report.split_deltas == []
