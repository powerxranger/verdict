"""Core schemas shared by every Verdict suite and agent."""

from __future__ import annotations

from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field


class Task(BaseModel):
    """A single evaluation case."""

    id: str
    input: dict[str, Any]
    expected: Any = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Step(BaseModel):
    """One agent step in a trajectory."""

    name: str
    input: Any = None
    output: Any = None
    status: Literal["ok", "error", "skipped"] = "ok"
    error: str | None = None
    started_at: float | None = None
    finished_at: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ToolCall(BaseModel):
    """One tool invocation in a trajectory."""

    name: str
    input: Any = None
    output: Any = None
    status: Literal["ok", "error"] = "ok"
    error: str | None = None
    latency_ms: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Trace(BaseModel):
    """The result of running one agent on one task.

    Static benchmarks leave ``steps`` and ``tool_calls`` empty. Agentic runs
    populate them so suites can score trajectories, not just final answers.
    """

    task_id: str
    input: dict[str, Any]
    output: Any = None
    expected: Any = None
    steps: list[Step] = Field(default_factory=list)
    tool_calls: list[ToolCall] = Field(default_factory=list)
    latency_ms: int | None = None
    cost_usd: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MetricResult(BaseModel):
    """A named score or pass/fail result with an explanation."""

    name: str
    passed: bool | None = None
    score: float | None = None
    detail: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RunResult(BaseModel):
    """One task run plus its metrics."""

    suite: str
    agent: str
    task_id: str
    trace: Trace
    metrics: list[MetricResult] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    started_at: str
    finished_at: str


class Suite(Protocol):
    """A collection of tasks plus a scoring function."""

    name: str

    def tasks(self, limit: int | None = None) -> list[Task]: ...

    def score(self, task: Task, trace: Trace) -> list[MetricResult]: ...


class Agent(Protocol):
    """Anything that turns a task into a trace."""

    name: str

    async def run(self, task: Task) -> Trace: ...
