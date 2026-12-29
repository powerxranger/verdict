"""Thin FastAPI wrapper around the Verdict runner.

Designed as the backend for the Verdict Eval Workbench: connect HTTP agents,
import declarative suites, add custom tasks, run one task live, inspect its
trace/metrics/judge output, and compare saved runs. Agent and judge API keys
stay on the server; the browser only talks to this API.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from verdict.agents.http import HttpAgent, validate_agent_url
from verdict.compare import compare_runs
from verdict.judge import RubricJudge, judge_results
from verdict.runner import run_suite
from verdict.schemas import RunResult, Task, Trace
from verdict.suites.generic import GenericSuite
from verdict.suites.loader import (
    normalize_suite,
    slugify_id,
    suite_summary,
    validate_expected_checks,
)

# Local dev loads repo-root .env; deployed environments set vars directly.
load_dotenv()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _data_dir() -> Path:
    override = os.getenv("WORKBENCH_DATA_DIR")
    if override:
        return Path(override)
    if os.getenv("RENDER"):
        return Path("/tmp/verdict-workbench")
    return Path("runs/workbench")


def _judge_available() -> bool:
    return any(
        os.getenv(key)
        for key in (
            "VERDICT_JUDGE_API_KEY",
            "VERDICT_LLM_API_KEY",
            "OPENAI_API_KEY",
            "DEEPSEEK_API_KEY",
        )
    )


def _task_chars(entry: dict[str, Any]) -> int:
    turns = entry.get("turns")
    if isinstance(turns, list) and turns:
        return sum(len(str(item)) for item in turns)
    return len(str(entry.get("message") or ""))


def _entry_to_task(entry: dict[str, Any]) -> Task:
    turns = entry.get("turns")
    if isinstance(turns, list) and turns:
        input_data: dict[str, Any] = {
            "message": str(turns[0]),
            "turns": [str(item) for item in turns],
        }
    else:
        input_data = {"message": str(entry.get("message") or "")}
    return Task(
        id=str(entry["id"]),
        input=input_data,
        expected=entry.get("expected") or {},
        metadata=entry.get("metadata") or {},
    )


def _is_judge_metric(name: str) -> bool:
    return name == "plan_quality" or name.startswith("judge_")


def _is_judge_result_metric(item: Any) -> bool:
    if _is_judge_metric(item.name):
        return True
    return "overall_5" in (item.metadata or {})


def summarize_result(result: RunResult) -> dict[str, Any]:
    """Small at-a-glance summary extracted from one RunResult."""
    deterministic = [m for m in result.metrics if not _is_judge_result_metric(m)]
    det_scored = [m for m in deterministic if m.passed is not None]
    det_passed = bool(det_scored) and all(m.passed for m in det_scored)
    failed = [m.name for m in result.metrics if m.passed is False]

    judge_metric = next(
        (m for m in result.metrics if _is_judge_result_metric(m)),
        None,
    )
    judge_passed: bool | None = None
    judge_score_5: float | None = None
    judge_error: str | None = None
    judge_model: str | None = None
    judge_criteria: dict[str, int] | None = None
    judge_rationales: dict[str, str] | None = None
    if judge_metric is not None:
        judge_passed = judge_metric.passed
        metadata = judge_metric.metadata or {}
        raw_score = metadata.get("overall_5")
        if isinstance(raw_score, (int, float)):
            judge_score_5 = float(raw_score)
        judge_model = metadata.get("model")
        if metadata.get("error"):
            judge_error = str(metadata["error"])
        elif judge_metric.detail and judge_metric.detail.startswith("judge error"):
            judge_error = judge_metric.detail
        if isinstance(metadata.get("criteria"), dict):
            judge_criteria = metadata["criteria"]
        if isinstance(metadata.get("rationales"), dict):
            judge_rationales = metadata["rationales"]

    usage = result.trace.metadata.get("usage") if result.trace.metadata else None
    passed = det_passed and judge_passed is not False
    return {
        "passed": passed,
        "deterministic_passed": det_passed,
        "deterministic_passed_count": sum(1 for m in det_scored if m.passed),
        "deterministic_total": len(det_scored),
        "judge_passed": judge_passed,
        "judge_score_5": judge_score_5,
        "judge_error": judge_error,
        "judge_model": judge_model,
        "judge_criteria": judge_criteria,
        "judge_rationales": judge_rationales,
        "failed_metrics": failed,
        "latency_ms": result.trace.latency_ms,
        "cost_usd": result.trace.cost_usd,
        "llm_calls": (result.trace.metadata or {}).get("llm_calls"),
        "model": (usage or {}).get("model") if isinstance(usage, dict) else None,
    }


class CustomTaskIn(BaseModel):
    id: str | None = None
    message: str | None = None
    turns: list[str] | None = None
    expected: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RunRequest(BaseModel):
    task_id: str
    suite: str | None = None
    agent_id: str
    judge: bool = False
    judge_threshold: float = Field(default=3.5, ge=1.0, le=5.0)
    label: str | None = None


class AgentIn(BaseModel):
    id: str | None = None
    name: str
    base_url: str
    api_key: str | None = None
    auth_header: str = "Authorization"
    auth_scheme: str = "Bearer"
    stream: bool = False


class WorkbenchStore:
    """Small JSON-file store for custom tasks, agents, suites, and saved runs."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.runs_dir = self.data_dir / "runs"
        self.custom_path = self.data_dir / "custom_tasks.json"
        self.agents_path = self.data_dir / "agents.json"
        self.suites_path = self.data_dir / "suites.json"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.runs_dir.mkdir(parents=True, exist_ok=True)

    def _read_list(self, path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return payload if isinstance(payload, list) else []

    def _write_list(self, path: Path, entries: list[dict[str, Any]]) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    def list_custom(self) -> list[dict[str, Any]]:
        return self._read_list(self.custom_path)

    def add_custom(self, entry: dict[str, Any]) -> None:
        entries = self.list_custom()
        entries.append(entry)
        self._write_list(self.custom_path, entries)

    def delete_custom(self, task_id: str) -> bool:
        entries = self.list_custom()
        remaining = [item for item in entries if item.get("id") != task_id]
        if len(remaining) == len(entries):
            return False
        self._write_list(self.custom_path, remaining)
        return True

    def list_agents(self) -> list[dict[str, Any]]:
        return self._read_list(self.agents_path)

    def add_agent(self, entry: dict[str, Any]) -> None:
        entries = self.list_agents()
        entries.append(entry)
        self._write_list(self.agents_path, entries)

    def delete_agent(self, agent_id: str) -> bool:
        entries = self.list_agents()
        remaining = [item for item in entries if item.get("id") != agent_id]
        if len(remaining) == len(entries):
            return False
        self._write_list(self.agents_path, remaining)
        return True

    def list_suites(self) -> list[dict[str, Any]]:
        return self._read_list(self.suites_path)

    def save_suite(self, entry: dict[str, Any]) -> None:
        entries = [item for item in self.list_suites() if item.get("id") != entry.get("id")]
        entries.append(entry)
        self._write_list(self.suites_path, entries)

    def delete_suite(self, suite_id: str) -> bool:
        entries = self.list_suites()
        remaining = [item for item in entries if item.get("id") != suite_id]
        if len(remaining) == len(entries):
            return False
        self._write_list(self.suites_path, remaining)
        return True

    def save_run(self, record: dict[str, Any]) -> None:
        run_path = self.runs_dir / f"{record['id']}.json"
        tmp = run_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(run_path)

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
            return None
        path = self.runs_dir / f"{run_id}.json"
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def list_runs(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for path in self.runs_dir.glob("*.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(record, dict) or "id" not in record:
                continue
            records.append(
                {
                    "id": record["id"],
                    "label": record.get("label"),
                    "created_at": record.get("created_at"),
                    "task_id": record.get("task_id"),
                    "task_suite": record.get("task_suite"),
                    "task_prompt": record.get("task_prompt"),
                    "agent_id": record.get("agent_id"),
                    "agent_name": record.get("agent_name", record.get("agent")),
                    "judge": record.get("judge"),
                    "summary": record.get("summary"),
                }
            )
        records.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return records


def _build_single_task(entry: dict[str, Any]) -> Task:
    return _entry_to_task(entry)


def _imported_suite_entries(suite: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for task in suite.get("tasks") or []:
        entries.append(
            {
                "id": task["id"],
                "message": task.get("message") or "",
                "turns": task.get("turns") or None,
                "expected": task.get("expected") or {},
                "metadata": task.get("metadata") or {},
                "custom": False,
                "imported": True,
                "suite": suite["id"],
                "ref": f"{suite['id']}:{task['id']}",
                "tier_tags": task.get("tier_tags") or [],
            }
        )
    return entries


def _sanitize_agent(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry.get("id"),
        "name": entry.get("name"),
        "adapter": "http",
        "base_url": entry.get("base_url"),
        "auth_header": entry.get("auth_header", "Authorization"),
        "auth_scheme": entry.get("auth_scheme", "Bearer"),
        "stream": bool(entry.get("stream", False)),
        "built_in": False,
        "has_auth": bool(entry.get("api_key")),
    }


async def _execute_task(
    task: Task,
    *,
    agent_id: str,
    agent_config: dict[str, Any],
    suite_context: dict[str, Any],
    judge: bool,
    judge_threshold: float,
) -> RunResult:
    try:
        agent: Any = HttpAgent(
            str(agent_config.get("base_url") or ""),
            name=str(agent_config.get("name") or agent_id),
            api_key=agent_config.get("api_key"),
            auth_header=str(agent_config.get("auth_header") or "Authorization"),
            auth_scheme=str(agent_config.get("auth_scheme") or ""),
            stream=bool(agent_config.get("stream", False)),
            timeout=float(os.getenv("WORKBENCH_AGENT_TIMEOUT", "180")),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    suite: Any = GenericSuite(task, suite_name=str(suite_context.get("id") or "custom"))

    judge_client: RubricJudge | None = None
    if judge and suite_context.get("judge"):
        try:
            config = suite_context["judge"]
            judge_client = RubricJudge(
                criteria=list(config["criteria"]),
                system_prompt=str(config["system_prompt"]),
                metric_name=str(config.get("metric") or "plan_quality"),
                when=list(config.get("when") or []),
                model=os.getenv("VERDICT_JUDGE_MODEL") or None,
                threshold=judge_threshold,
            )
        except RuntimeError as exc:
            await agent.aclose()
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        results = await run_suite(suite, agent, concurrency=1)
        if judge_client is not None:
            await judge_results(results, judge_client, concurrency=1)
        return results[0]
    finally:
        await agent.aclose()


def create_app(*, data_dir: Path | None = None) -> FastAPI:
    """Create a workbench app with isolated storage (handy for tests)."""
    store = WorkbenchStore(data_dir or _data_dir())
    per_ip_limit = int(os.getenv("WORKBENCH_RUNS_PER_HOUR", "12"))
    global_limit = int(os.getenv("WORKBENCH_GLOBAL_RUNS_PER_HOUR", "60"))
    max_concurrent = max(1, int(os.getenv("WORKBENCH_MAX_CONCURRENT_RUNS", "1")))
    max_custom_tasks = max(1, int(os.getenv("WORKBENCH_MAX_CUSTOM_TASKS", "50")))
    max_task_chars = max(200, int(os.getenv("WORKBENCH_MAX_TASK_CHARS", "4000")))
    rate_window_seconds = max(60.0, float(os.getenv("WORKBENCH_RATE_WINDOW_SECONDS", "3600")))

    app = FastAPI(
        title="Verdict Eval Workbench API",
        version="0.2.0",
        description="Connect agents, import editable suites, run evals live, and inspect Verdict traces, metrics, and judge scores.",
    )
    origins_raw = os.getenv("WORKBENCH_CORS_ORIGINS", "*").strip()
    origins = [value.strip() for value in origins_raw.split(",") if value.strip()] or ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    rate_lock = asyncio.Lock()
    global_events: deque[float] = deque()
    ip_events: dict[str, deque[float]] = defaultdict(deque)
    active_runs = 0
    window_seconds = rate_window_seconds

    def _prune(events: deque[float], now: float) -> None:
        while events and now - events[0] > window_seconds:
            events.popleft()

    def _client_key(request: Request) -> str:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    async def _acquire_run_slot(request: Request) -> None:
        nonlocal active_runs
        ip = _client_key(request)
        async with rate_lock:
            now = time.monotonic()
            _prune(global_events, now)
            _prune(ip_events[ip], now)
            if active_runs >= max_concurrent:
                raise HTTPException(
                    status_code=429,
                    detail="Another live eval run is already in progress. Try again in a moment.",
                )
            if len(global_events) >= global_limit:
                retry_after = max(1, int(window_seconds - (now - global_events[0])))
                raise HTTPException(
                    status_code=429,
                    detail=f"Demo-wide run limit reached. Try again in about {retry_after // 60 + 1} minutes.",
                    headers={"Retry-After": str(retry_after)},
                )
            if len(ip_events[ip]) >= per_ip_limit:
                retry_after = max(1, int(window_seconds - (now - ip_events[ip][0])))
                raise HTTPException(
                    status_code=429,
                    detail=f"Run limit reached for this client. Try again in about {retry_after // 60 + 1} minutes.",
                    headers={"Retry-After": str(retry_after)},
                )
            global_events.append(now)
            ip_events[ip].append(now)
            active_runs += 1

    async def _release_run_slot() -> None:
        nonlocal active_runs
        async with rate_lock:
            active_runs = max(0, active_runs - 1)

    def _suite_summaries() -> list[dict[str, Any]]:
        return [suite_summary(item) for item in store.list_suites()]

    def _find_task_for_run(
        suite_id: str | None, task_id: str
    ) -> tuple[dict[str, Any], dict[str, Any]] | None:
        if suite_id in (None, "custom"):
            for item in store.list_custom():
                if item.get("id") == task_id:
                    entry = {
                        **item,
                        "custom": True,
                        "imported": False,
                        "suite": "custom",
                        "ref": f"custom:{item['id']}",
                        "tier_tags": item.get("tier_tags", []),
                    }
                    return entry, {"id": "custom", "judge": None}
            if suite_id == "custom":
                return None
        suites = store.list_suites()
        candidates = [item for item in suites if item["id"] == suite_id] if suite_id else suites
        for suite in candidates:
            for entry in _imported_suite_entries(suite):
                if entry["id"] == task_id:
                    return entry, {"id": suite["id"], "judge": suite.get("judge")}
        return None

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "judge_available": _judge_available(),
        }

    @app.get("/api/config")
    async def config() -> dict[str, Any]:
        return {
            "judge_available": _judge_available(),
            "limits": {
                "runs_per_hour_per_ip": per_ip_limit,
                "runs_per_hour_global": global_limit,
                "max_concurrent_runs": max_concurrent,
                "max_custom_tasks": max_custom_tasks,
            },
        }

    @app.get("/api/suites")
    async def list_suites() -> dict[str, Any]:
        return {"suites": _suite_summaries()}

    @app.post("/api/suites/import", status_code=201)
    async def import_suite(payload: dict[str, Any]) -> dict[str, Any]:
        try:
            suite = normalize_suite(payload, max_task_chars=max_task_chars)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        existing = store.list_suites()
        if not any(item.get("id") == suite["id"] for item in existing) and len(existing) >= 20:
            raise HTTPException(
                status_code=400,
                detail="Suite limit reached (20). Delete one before importing more.",
            )
        store.save_suite(suite)
        return {"suite": suite_summary(suite), "task_count": len(suite["tasks"])}

    @app.delete("/api/suites/{suite_id}")
    async def delete_suite(suite_id: str) -> dict[str, Any]:
        if suite_id == "custom" or not store.delete_suite(suite_id):
            raise HTTPException(status_code=404, detail="Imported suite not found.")
        return {"success": True}

    @app.get("/api/agents")
    async def list_agents() -> dict[str, Any]:
        return {"agents": [_sanitize_agent(entry) for entry in store.list_agents()]}

    @app.post("/api/agents", status_code=201)
    async def create_agent(payload: AgentIn) -> dict[str, Any]:
        name = payload.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Agent name is required.")
        try:
            base_url = validate_agent_url(payload.base_url, resolve=False)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        existing = store.list_agents()
        if len(existing) >= 25:
            raise HTTPException(status_code=400, detail="Agent limit reached (25).")
        existing_ids = {entry.get("id") for entry in existing}
        if payload.id and payload.id.strip():
            agent_id = slugify_id(payload.id)
            if not agent_id:
                raise HTTPException(status_code=400, detail="Agent id has no usable characters.")
            if agent_id in existing_ids:
                raise HTTPException(status_code=409, detail=f"Agent id '{agent_id}' already exists.")
        else:
            agent_id = f"agent-{uuid.uuid4().hex[:8]}"
        entry = {
            "id": agent_id,
            "name": name,
            "base_url": base_url,
            "api_key": payload.api_key.strip() if payload.api_key else None,
            "auth_header": (payload.auth_header or "Authorization").strip() or "Authorization",
            "auth_scheme": (payload.auth_scheme or "").strip(),
            "stream": bool(payload.stream),
        }
        store.add_agent(entry)
        return {"agent": _sanitize_agent(entry)}

    @app.delete("/api/agents/{agent_id}")
    async def delete_agent(agent_id: str) -> dict[str, Any]:
        if not store.delete_agent(agent_id):
            raise HTTPException(status_code=404, detail="Agent not found.")
        return {"success": True}

    @app.post("/api/agents/{agent_id}/test")
    async def test_agent(agent_id: str) -> dict[str, Any]:
        entry = next((item for item in store.list_agents() if item["id"] == agent_id), None)
        if entry is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        agent: HttpAgent | None = None
        try:
            agent = HttpAgent(
                str(entry.get("base_url") or ""),
                name=str(entry.get("name") or agent_id),
                api_key=entry.get("api_key"),
                auth_header=str(entry.get("auth_header") or "Authorization"),
                auth_scheme=str(entry.get("auth_scheme") or ""),
                stream=bool(entry.get("stream", False)),
                timeout=30.0,
            )
            trace = await agent.run(
                Task(id="connection-test", input={"message": "ping"}, expected={}, metadata={})
            )
            error = (trace.metadata or {}).get("error")
            return {
                "success": error is None,
                "detail": str(error) if error else "Agent responded successfully.",
                "latency_ms": trace.latency_ms,
                "output": trace.output,
            }
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            if agent is not None:
                await agent.aclose()

    @app.get("/api/tasks")
    async def list_tasks() -> dict[str, Any]:
        all_tasks: list[dict[str, Any]] = []
        for suite in store.list_suites():
            all_tasks.extend(_imported_suite_entries(suite))
        for entry in store.list_custom():
            all_tasks.append(
                {
                    **entry,
                    "custom": True,
                    "imported": False,
                    "suite": "custom",
                    "ref": f"custom:{entry['id']}",
                    "tier_tags": entry.get("tier_tags", []),
                }
            )
        return {
            "suite": "all",
            "description": "",
            "tiers": {},
            "suites": _suite_summaries(),
            "tasks": all_tasks,
        }

    @app.post("/api/tasks", status_code=201)
    async def create_task(payload: CustomTaskIn) -> dict[str, Any]:
        raw_turns = payload.turns or []
        turns = [str(item).strip() for item in raw_turns if str(item).strip()]
        message = (payload.message or "").strip()
        if turns and not message:
            message = turns[0]
        if message and not turns:
            turns = []
        entry: dict[str, Any] = {
            "id": "",
            "message": message,
            "turns": turns or None,
            "expected": {},
            "metadata": dict(payload.metadata or {}),
        }
        if not message and not turns:
            raise HTTPException(status_code=400, detail="A task needs a message (or turns).")
        if len(turns) > 4:
            raise HTTPException(status_code=400, detail="Custom tasks support at most 4 turns.")
        if _task_chars(entry) > max_task_chars:
            raise HTTPException(
                status_code=400,
                detail=f"Task text is too long (max {max_task_chars} characters).",
            )
        try:
            expected = validate_expected_checks(dict(payload.expected or {}))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        entry["expected"] = expected

        custom = store.list_custom()
        existing_ids = {item["id"] for item in custom}
        if len(custom) >= max_custom_tasks:
            raise HTTPException(
                status_code=400,
                detail=f"Custom task limit reached ({max_custom_tasks}). Delete one before adding more.",
            )

        if payload.id and payload.id.strip():
            task_id = slugify_id(payload.id)
            if not task_id:
                raise HTTPException(status_code=400, detail="Task id has no usable characters.")
            if task_id in existing_ids:
                raise HTTPException(status_code=409, detail=f"Task id '{task_id}' already exists.")
        else:
            task_id = f"custom-{uuid.uuid4().hex[:8]}"

        metadata = dict(entry["metadata"] or {})
        metadata.setdefault("category", "custom")
        entry["metadata"] = metadata
        entry["id"] = task_id
        entry["custom"] = True
        entry["imported"] = False
        entry["suite"] = "custom"
        entry["ref"] = f"custom:{task_id}"
        entry["tier_tags"] = []
        store.add_custom(entry)
        return {"task": entry}

    @app.delete("/api/tasks/{task_id}")
    async def delete_task(task_id: str) -> dict[str, Any]:
        if not store.delete_custom(task_id):
            raise HTTPException(status_code=404, detail="Custom task not found.")
        return {"success": True}

    @app.get("/api/runs")
    async def list_runs(
        limit: int = Query(default=50, ge=1, le=200),
    ) -> dict[str, Any]:
        return {"runs": store.list_runs()[:limit]}

    @app.get("/api/runs/{run_id}")
    async def get_run(run_id: str) -> dict[str, Any]:
        record = store.get_run(run_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        return record

    @app.post("/api/runs")
    async def create_run(payload: RunRequest, request: Request) -> dict[str, Any]:
        found = _find_task_for_run(payload.suite, payload.task_id)
        if found is None:
            where = f" in suite '{payload.suite}'" if payload.suite else ""
            raise HTTPException(
                status_code=404,
                detail=f"Task '{payload.task_id}' not found{where}.",
            )
        entry, suite_context = found
        if not entry.get("message") and not entry.get("turns"):
            raise HTTPException(status_code=400, detail="Task has no message to run.")
        agent_config = next(
            (item for item in store.list_agents() if item["id"] == payload.agent_id), None
        )
        if agent_config is None:
            raise HTTPException(status_code=404, detail=f"Agent '{payload.agent_id}' not found.")
        use_judge = bool(payload.judge and suite_context.get("judge"))

        await _acquire_run_slot(request)
        try:
            task = _build_single_task(entry)
            result = await _execute_task(
                task,
                agent_id=payload.agent_id,
                agent_config=agent_config,
                suite_context=suite_context,
                judge=use_judge,
                judge_threshold=payload.judge_threshold,
            )
            run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
            summary = summarize_result(result)
            record = {
                "id": run_id,
                "label": (payload.label or "").strip() or f"{task.id} \u00b7 {_utc_now()[:19]} UTC",
                "created_at": _utc_now(),
                "task_id": task.id,
                "task_suite": suite_context.get("id"),
                "task_prompt": task.input.get("message") or "",
                "task_turns": task.input.get("turns"),
                "agent_id": payload.agent_id,
                "agent_name": agent_config.get("name") or payload.agent_id,
                "judge": use_judge,
                "judge_threshold": payload.judge_threshold,
                "agent": result.agent,
                "suite": result.suite,
                "summary": summary,
                "result": result.model_dump(mode="json"),
            }
            store.save_run(record)
            return record
        finally:
            await _release_run_slot()

    @app.get("/api/compare")
    async def compare(
        baseline: str = Query(...),
        candidate: str = Query(...),
    ) -> dict[str, Any]:
        base_record = store.get_run(baseline)
        if base_record is None:
            raise HTTPException(status_code=404, detail="Baseline run not found.")
        cand_record = store.get_run(candidate)
        if cand_record is None:
            raise HTTPException(status_code=404, detail="Candidate run not found.")
        try:
            base_result = RunResult.model_validate(base_record["result"])
            cand_result = RunResult.model_validate(cand_record["result"])
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Saved run is malformed: {exc}") from exc
        report = compare_runs(
            [base_result],
            [cand_result],
            baseline_label=str(base_record.get("label") or baseline),
            candidate_label=str(cand_record.get("label") or candidate),
        )
        return {
            "baseline": {
                "id": base_record["id"],
                "label": base_record.get("label"),
                "task_id": base_record.get("task_id"),
                "task_suite": base_record.get("task_suite"),
                "created_at": base_record.get("created_at"),
                "summary": base_record.get("summary"),
            },
            "candidate": {
                "id": cand_record["id"],
                "label": cand_record.get("label"),
                "task_id": cand_record.get("task_id"),
                "task_suite": cand_record.get("task_suite"),
                "created_at": cand_record.get("created_at"),
                "summary": cand_record.get("summary"),
            },
            "report": report.model_dump(mode="json"),
        }

    return app


app = create_app()
