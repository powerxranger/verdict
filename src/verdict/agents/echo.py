"""A deterministic agent used to test the harness."""

from __future__ import annotations

from verdict.schemas import Task, Trace


class EchoAgent:
    """Returns the task input as the output."""

    name = "echo"

    async def run(self, task: Task) -> Trace:
        return Trace(
            task_id=task.id,
            input=task.input,
            output=task.input,
            expected=task.expected,
        )
