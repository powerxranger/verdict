"""A tiny suite used to verify the harness itself."""

from __future__ import annotations

from verdict.metrics import exact_match, metric
from verdict.schemas import MetricResult, Task, Trace


class EchoSuite:
    """Two tasks whose expected output equals their input."""

    name = "echo"

    def tasks(self, limit: int | None = None) -> list[Task]:
        tasks = [
            Task(id="echo-1", input={"text": "hello"}, expected={"text": "hello"}),
            Task(id="echo-2", input={"text": "world"}, expected={"text": "world"}),
        ]
        return tasks[:limit] if limit is not None else tasks

    def score(self, task: Task, trace: Trace) -> list[MetricResult]:
        passed = exact_match(trace.output, task.expected)
        return [
            metric(
                "exact_match",
                passed=passed,
                score=1.0 if passed else 0.0,
                detail=f"expected={task.expected!r} got={trace.output!r}",
            )
        ]
