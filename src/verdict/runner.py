"""Run a suite of tasks against an agent and collect metric results."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from verdict.schemas import Agent, RunResult, Suite, Task


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def run_suite(
    suite: Suite,
    agent: Agent,
    *,
    limit: int | None = None,
    concurrency: int = 1,
    trials: int = 1,
) -> list[RunResult]:
    """Run every task in a suite and return one RunResult per task run.

    When ``trials`` is greater than 1, each task is repeated. The trial index is
    stored in the result metadata so reports can compute pass^k.
    """
    if trials < 1:
        raise ValueError("trials must be at least 1")

    tasks = suite.tasks(limit)

    if trials > 1:
        tasks = [
            task.model_copy(
                update={
                    "metadata": {**task.metadata, "trial": trial},
                }
            )
            for trial in range(trials)
            for task in tasks
        ]

    if concurrency <= 1:
        return [await _run_one(suite, agent, task) for task in tasks]

    semaphore = asyncio.Semaphore(concurrency)

    async def _bounded(task: Task) -> RunResult:
        async with semaphore:
            return await _run_one(suite, agent, task)

    return list(await asyncio.gather(*(_bounded(task) for task in tasks)))


async def _run_one(suite: Suite, agent: Agent, task: Task) -> RunResult:
    started_at = _utc_now()
    trace = await agent.run(task)
    metrics = suite.score(task, trace)

    return RunResult(
        suite=suite.name,
        agent=agent.name,
        task_id=task.id,
        trace=trace,
        metrics=metrics,
        metadata=task.metadata,
        started_at=started_at,
        finished_at=_utc_now(),
    )
