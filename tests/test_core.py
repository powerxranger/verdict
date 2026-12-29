"""Tests for the core harness using a small in-test suite/agent."""

from __future__ import annotations

import asyncio
from pathlib import Path

from verdict.metrics import metric
from verdict.report import summarize, write_jsonl, write_markdown
from verdict.runner import run_suite
from verdict.schemas import MetricResult, Task, Trace


class _StubSuite:
    name = "echo"

    def tasks(self, limit: int | None = None) -> list[Task]:
        tasks = [
            Task(id="echo-1", input={"text": "hello"}, expected={"text": "hello"}),
            Task(id="echo-2", input={"text": "world"}, expected={"text": "world"}),
        ]
        return tasks[:limit] if limit is not None else tasks

    def score(self, task: Task, trace: Trace) -> list[MetricResult]:
        passed = trace.output == task.expected
        return [metric("exact_match", passed=passed, score=1.0 if passed else 0.0)]


class _StubAgent:
    name = "echo"

    async def run(self, task: Task) -> Trace:
        return Trace(
            task_id=task.id,
            input=task.input,
            output=task.input,
            expected=task.expected,
        )


def test_stub_suite_passes() -> None:
    results = asyncio.run(run_suite(_StubSuite(), _StubAgent()))

    assert len(results) == 2
    for result in results:
        assert result.metrics
        assert all(metric.passed for metric in result.metrics)


def test_limit_is_applied() -> None:
    results = asyncio.run(run_suite(_StubSuite(), _StubAgent(), limit=1))
    assert len(results) == 1


def test_report_writes_files(tmp_path: Path) -> None:
    results = asyncio.run(run_suite(_StubSuite(), _StubAgent()))

    jsonl_path = write_jsonl(results, tmp_path / "results.jsonl")
    markdown_path = write_markdown(results, tmp_path / "report.md")

    assert jsonl_path.exists()
    assert markdown_path.exists()
    assert "exact_match" in markdown_path.read_text(encoding="utf-8")


def test_summarize_pass_rate() -> None:
    results = asyncio.run(run_suite(_StubSuite(), _StubAgent()))

    summary = summarize(results)
    assert summary["exact_match"]["pass_rate"] == 1.0
    assert summary["exact_match"]["count"] == 2
