"""Tests for repeated trials and pass^k."""

from __future__ import annotations

import asyncio

from verdict.metrics import metric
from verdict.report import pass_hat_k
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


def test_wilson_interval_is_bounded() -> None:
    from verdict.report import wilson_interval

    low, high = wilson_interval(5, 10)
    assert 0.0 <= low < 0.5 < high <= 1.0

    assert wilson_interval(0, 0) == (0.0, 0.0)


def test_trials_repeat_each_task() -> None:
    results = asyncio.run(run_suite(_StubSuite(), _StubAgent(), trials=3))

    assert len(results) == 6
    assert {result.metadata["trial"] for result in results} == {0, 1, 2}


def test_pass_hat_k_for_stable_agent() -> None:
    results = asyncio.run(run_suite(_StubSuite(), _StubAgent(), trials=3))

    stats = pass_hat_k(results)

    assert stats is not None
    assert stats["k"] == 3
    assert stats["pass_hat_k"] == 1.0


class _FlakyAgent:
    name = "flaky"

    async def run(self, task: Task) -> Trace:
        trial = task.metadata.get("trial", 0)
        return Trace(
            task_id=task.id,
            input=task.input,
            output=task.input if trial != 1 else {"text": "wrong"},
            expected=task.expected,
        )


def test_pass_hat_k_for_flaky_agent() -> None:
    results = asyncio.run(run_suite(_StubSuite(), _FlakyAgent(), trials=3))

    stats = pass_hat_k(results)

    assert stats is not None
    assert stats["k"] == 3
    assert stats["pass_hat_k"] == 0.0


def test_markdown_report_includes_pass_k(tmp_path) -> None:
    from verdict.report import write_markdown

    results = asyncio.run(run_suite(_StubSuite(), _StubAgent(), trials=3))
    path = write_markdown(results, tmp_path / "report.md")
    text = path.read_text(encoding="utf-8")

    assert "Pass^3" in text
    assert "Per-task results by trial" in text
    assert "Consistency by task" in text
