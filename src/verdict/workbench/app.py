"""Thin FastAPI wrapper around the Verdict runner.

Designed as the backend for the Verdict Eval Workbench: connect HTTP agents,
import declarative suites, add custom tasks, run one task live, inspect its
trace/metrics/judge output, and compare saved runs. Agent and judge API keys
stay on the server; the browser only talks to this API.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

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
from verdict.workbench.storage import WorkbenchStorage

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

    # Headline judge metric: prefer the aggregated metric with overall_5 metadata
    # (works for custom metric names), then the default plan_quality metric, then
    # a judge-error metric; never pick an individual judge_<criterion> sub-score.
    judge_metric = next(
        (m for m in result.metrics if (m.metadata or {}).get("overall_5") is not None),
        None,
    )
    if judge_metric is None:
        judge_metric = next((m for m in result.metrics if m.name == "plan_quality"), None)
    if judge_metric is None:
        judge_metric = next(
            (
                m
                for m in result.metrics
                if not m.name.startswith("judge_")
                and (
                    (m.detail or "").startswith("judge error")
                    or "error" in (m.metadata or {})
                )
            ),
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
    passed = det_passed and judge_passed is not False and judge_error is None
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
    agent_id: str | None = None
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


class AgentUpdateIn(BaseModel):
    name: str | None = None
    base_url: str | None = None
    description: str | None = None
    website_url: str | None = None
    api_key: str | None = None
    clear_api_key: bool = False
    auth_header: str | None = None
    auth_scheme: str | None = None
    stream: bool | None = None


class BatchRequest(BaseModel):
    suite: str
    agent_id: str
    judge: bool = False
    judge_threshold: float = Field(default=3.5, ge=1.0, le=5.0)
    tier: str | None = None
    task_ids: list[str] | None = None
    label: str | None = None


class AgentIn(BaseModel):
    id: str | None = None
    name: str
    base_url: str
    description: str | None = None
    website_url: str | None = None
    api_key: str | None = None
    auth_header: str = "Authorization"
    auth_scheme: str = "Bearer"
    stream: bool = False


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
                "agent_id": suite.get("agent_id"),
                "suite": suite["id"],
                "ref": f"{suite['id']}:{task['id']}",
                "tier_tags": task.get("tier_tags") or [],
            }
        )
    return entries


def _validate_website_url(value: str | None) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Website URL must be an http:// or https:// URL.")
    return cleaned


def _hash_owner_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _sanitize_agent(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry.get("id"),
        "name": entry.get("name"),
        "description": entry.get("description") or "",
        "website_url": entry.get("website_url") or "",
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


def _batch_summary(job: dict[str, Any]) -> dict[str, Any]:
    results = [item for item in (job.get("results") or []) if isinstance(item, dict)]
    completed = len(results)
    passed = sum(1 for item in results if item.get("passed"))
    judge_scores = [
        float(item["judge_score_5"])
        for item in results
        if isinstance(item.get("judge_score_5"), (int, float))
    ]
    latencies = [
        float(item["latency_ms"])
        for item in results
        if isinstance(item.get("latency_ms"), (int, float))
    ]
    costs = [
        float(item["cost_usd"])
        for item in results
        if isinstance(item.get("cost_usd"), (int, float))
    ]
    return {
        "total": int(job.get("total") or 0),
        "completed": completed,
        "passed": passed,
        "failed": completed - passed,
        "pass_rate": (passed / completed) if completed else None,
        "judge_avg_5": (sum(judge_scores) / len(judge_scores)) if judge_scores else None,
        "latency_ms_total": sum(latencies),
        "cost_usd_total": sum(costs),
        "errors": sum(1 for item in results if item.get("error")),
    }


def create_app(*, data_dir: Path | None = None) -> FastAPI:
    """Create a workbench app with isolated storage (handy for tests)."""
    store = WorkbenchStorage(data_dir or _data_dir())
    per_ip_limit = int(os.getenv("WORKBENCH_RUNS_PER_HOUR", "12"))
    global_limit = int(os.getenv("WORKBENCH_GLOBAL_RUNS_PER_HOUR", "60"))
    max_concurrent = max(1, int(os.getenv("WORKBENCH_MAX_CONCURRENT_RUNS", "1")))
    max_custom_tasks = max(1, int(os.getenv("WORKBENCH_MAX_CUSTOM_TASKS", "50")))
    max_task_chars = max(200, int(os.getenv("WORKBENCH_MAX_TASK_CHARS", "4000")))
    batch_max_tasks = max(1, int(os.getenv("WORKBENCH_BATCH_MAX_TASKS", "50")))
    submission_per_hour = max(1, int(os.getenv("WORKBENCH_SUBMISSIONS_PER_HOUR", "5")))
    batch_per_hour = max(1, int(os.getenv("WORKBENCH_BATCHES_PER_HOUR", "8")))
    batch_global_per_hour = max(1, int(os.getenv("WORKBENCH_GLOBAL_BATCHES_PER_HOUR", "12")))
    max_concurrent_batches = max(1, int(os.getenv("WORKBENCH_MAX_CONCURRENT_BATCHES", "1")))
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
    batch_events: deque[float] = deque()
    batch_ip_events: dict[str, deque[float]] = defaultdict(deque)
    active_batches = 0
    batch_jobs: dict[str, dict[str, Any]] = {}
    batch_tasks: set[asyncio.Task[Any]] = set()
    submission_ip_events: dict[str, deque[float]] = defaultdict(deque)

    # Mark batches left running by a previous process as interrupted.
    for stale in store.list_batches():
        if stale.get("status") in {"queued", "running"}:
            stale["status"] = "interrupted"
            stale["error"] = "Batch interrupted by a service restart."
            stale["completed_at"] = stale.get("completed_at") or _utc_now()
            stale["summary"] = _batch_summary(stale)
            store.save_batch(stale)

    def _prune(events: deque[float], now: float) -> None:
        while events and now - events[0] > window_seconds:
            events.popleft()

    def _client_key(request: Request) -> str:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    def _owner_valid(entry: dict[str, Any], request: Request) -> bool:
        stored_hash = str(entry.get("owner_token_hash") or "")
        if not stored_hash:
            return False
        raw = request.headers.get("x-agent-owner-tokens", "")
        for token in (part.strip() for part in raw.split(",")):
            if not token:
                continue
            if hmac.compare_digest(_hash_owner_token(token), stored_hash):
                return True
        return False

    def _can_manage_agent(agent_id: str, request: Request) -> bool:
        entry = next((item for item in store.list_agents() if item["id"] == agent_id), None)
        return bool(entry and _owner_valid(entry, request))

    def _require_manage_agent(agent_id: str, request: Request) -> None:
        if not _can_manage_agent(agent_id, request):
            raise HTTPException(status_code=401, detail="Agent owner token required.")

    async def _acquire_submission_slot(request: Request) -> None:
        ip = _client_key(request)
        async with rate_lock:
            now = time.monotonic()
            _prune(submission_ip_events[ip], now)
            if len(submission_ip_events[ip]) >= submission_per_hour:
                retry_after = max(1, int(window_seconds - (now - submission_ip_events[ip][0])))
                raise HTTPException(
                    status_code=429,
                    detail=f"Submission limit reached for this client. Try again in about {retry_after // 60 + 1} minutes.",
                    headers={"Retry-After": str(retry_after)},
                )
            submission_ip_events[ip].append(now)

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

    async def _acquire_batch_slot(request: Request) -> None:
        nonlocal active_batches
        ip = _client_key(request)
        async with rate_lock:
            now = time.monotonic()
            _prune(batch_events, now)
            _prune(batch_ip_events[ip], now)
            if active_batches >= max_concurrent_batches:
                raise HTTPException(
                    status_code=429,
                    detail="Another batch run is already in progress. Try again when it finishes.",
                )
            if len(batch_events) >= batch_global_per_hour:
                retry_after = max(1, int(window_seconds - (now - batch_events[0])))
                raise HTTPException(
                    status_code=429,
                    detail=f"Demo-wide batch limit reached. Try again in about {retry_after // 60 + 1} minutes.",
                    headers={"Retry-After": str(retry_after)},
                )
            if len(batch_ip_events[ip]) >= batch_per_hour:
                retry_after = max(1, int(window_seconds - (now - batch_ip_events[ip][0])))
                raise HTTPException(
                    status_code=429,
                    detail=f"Batch limit reached for this client. Try again in about {retry_after // 60 + 1} minutes.",
                    headers={"Retry-After": str(retry_after)},
                )
            batch_events.append(now)
            batch_ip_events[ip].append(now)
            active_batches += 1

    async def _release_batch_slot() -> None:
        nonlocal active_batches
        async with rate_lock:
            active_batches = max(0, active_batches - 1)

    def _suite_summaries(agent_id: str | None = None) -> list[dict[str, Any]]:
        return [
            {**suite_summary(item), "agent_id": item.get("agent_id")}
            for item in store.list_suites()
            if not agent_id or item.get("agent_id") == agent_id
        ]

    @staticmethod
    def _batch_headline_stats(batch: dict[str, Any]) -> dict[str, Any]:
        results = [item for item in (batch.get("results") or []) if isinstance(item, dict)]
        run_count = len(results)
        passed_runs = sum(1 for item in results if item.get("passed"))
        judge_scores = [
            float(item["judge_score_5"])
            for item in results
            if isinstance(item.get("judge_score_5"), (int, float))
        ]
        return {
            "id": batch.get("id"),
            "created_at": batch.get("created_at"),
            "run_count": run_count,
            "passed_runs": passed_runs,
            "pass_rate": (passed_runs / run_count) if run_count else None,
            "judge_avg_5": (sum(judge_scores) / len(judge_scores)) if judge_scores else None,
        }

    def _latest_full_batch_stats(
        agent_id: str, suites: list[dict[str, Any]]
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
        """Latest completed full-suite batch, latest judged full-suite batch, previous full-suite batch."""
        suite_sizes = {
            str(item.get("id")): len(item.get("tasks") or [])
            for item in suites
            if item.get("id")
        }
        if not suite_sizes:
            return None, None, None
        full: list[dict[str, Any]] = []
        for batch in store.list_batches():
            if str(batch.get("agent_id") or "") != agent_id:
                continue
            if batch.get("status") != "completed":
                continue
            expected = suite_sizes.get(str(batch.get("suite") or ""))
            results = [item for item in (batch.get("results") or []) if isinstance(item, dict)]
            if not expected or len(results) != expected:
                continue
            full.append(batch)
        if not full:
            return None, None, None
        full.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        judged = next((batch for batch in full if batch.get("judge")), None)
        previous = full[1] if len(full) > 1 else None
        return full[0], judged, previous

    def _agent_payload(entry: dict[str, Any]) -> dict[str, Any]:
        agent_id = str(entry.get("id"))
        suites = [item for item in store.list_suites() if item.get("agent_id") == agent_id]
        custom = [item for item in store.list_custom() if item.get("agent_id") == agent_id]
        runs = store.list_runs(agent_id=agent_id)
        all_passed = sum(1 for item in runs if (item.get("summary") or {}).get("passed"))
        all_judge_scores = [
            float((item.get("summary") or {})["judge_score_5"])
            for item in runs
            if isinstance((item.get("summary") or {}).get("judge_score_5"), (int, float))
        ]
        headline_batch, judged_batch, previous_batch = _latest_full_batch_stats(agent_id, suites)
        stats_basis = "all_runs"
        run_count = len(runs)
        passed_runs = all_passed
        judge_scores = all_judge_scores
        if headline_batch is not None:
            # Headline numbers describe the latest complete run of the agent's
            # current suite; older batches stay in history but do not drag the
            # public score down after the agent improves.
            results = [
                item for item in (headline_batch.get("results") or []) if isinstance(item, dict)
            ]
            run_count = len(results)
            passed_runs = sum(1 for item in results if item.get("passed"))
            stats_basis = "latest_full_batch"
            if judged_batch is not None:
                judge_scores = [
                    float(item["judge_score_5"])
                    for item in (judged_batch.get("results") or [])
                    if isinstance(item, dict)
                    and isinstance(item.get("judge_score_5"), (int, float))
                ]
        payload = _sanitize_agent(entry)
        payload.update(
            {
                "suite_count": len(suites),
                "task_count": sum(len(item.get("tasks") or []) for item in suites) + len(custom),
                "run_count": run_count,
                "passed_runs": passed_runs,
                "pass_rate": (passed_runs / run_count) if run_count else None,
                "judge_avg_5": (sum(judge_scores) / len(judge_scores)) if judge_scores else None,
                "last_run_at": runs[0].get("created_at") if runs else None,
                "total_run_count": len(runs),
                "stats_basis": stats_basis,
                "latest_batch_id": headline_batch.get("id") if headline_batch else None,
                "latest_batch_at": headline_batch.get("created_at") if headline_batch else None,
                "previous_full_batch": (
                    _batch_headline_stats(previous_batch)
                    if headline_batch is not None and previous_batch is not None
                    else None
                ),
            }
        )
        return payload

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
                    return entry, {
                        "id": "custom",
                        "judge": None,
                        "agent_id": item.get("agent_id"),
                    }
            if suite_id == "custom":
                return None
        suites = store.list_suites()
        candidates = [item for item in suites if item["id"] == suite_id] if suite_id else suites
        for suite in candidates:
            for entry in _imported_suite_entries(suite):
                if entry["id"] == task_id:
                    return entry, {
                        "id": suite["id"],
                        "judge": suite.get("judge"),
                        "agent_id": suite.get("agent_id"),
                    }
        return None

    async def _execute_entry(
        entry: dict[str, Any],
        suite_context: dict[str, Any],
        agent_config: dict[str, Any],
        *,
        judge: bool,
        judge_threshold: float,
        label: str | None = None,
        batch_id: str | None = None,
    ) -> tuple[dict[str, Any], RunResult]:
        task = _build_single_task(entry)
        result = await _execute_task(
            task,
            agent_id=str(agent_config["id"]),
            agent_config=agent_config,
            suite_context=suite_context,
            judge=judge,
            judge_threshold=judge_threshold,
        )
        run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        summary = summarize_result(result)
        record = {
            "id": run_id,
            "label": (label or "").strip() or f"{task.id} \u00b7 {_utc_now()[:19]} UTC",
            "created_at": _utc_now(),
            "task_id": task.id,
            "task_suite": suite_context.get("id"),
            "task_prompt": task.input.get("message") or "",
            "task_turns": task.input.get("turns"),
            "agent_id": str(agent_config["id"]),
            "agent_name": agent_config.get("name") or str(agent_config["id"]),
            "judge": judge,
            "judge_threshold": judge_threshold,
            "agent": result.agent,
            "suite": result.suite,
            "summary": summary,
            "result": result.model_dump(mode="json"),
        }
        if batch_id:
            record["batch_id"] = batch_id
        store.save_run(record)
        return record, result

    async def _run_batch(
        job_id: str,
        suite_cfg: dict[str, Any],
        entries: list[dict[str, Any]],
        agent_config: dict[str, Any],
        *,
        judge: bool,
        judge_threshold: float,
        label: str,
    ) -> None:
        job = batch_jobs[job_id]
        job["status"] = "running"
        job["started_at"] = _utc_now()
        store.save_batch(job)
        suite_context = {"id": suite_cfg["id"], "judge": suite_cfg.get("judge")}
        try:
            for entry in entries:
                if job.get("cancel_requested"):
                    job["status"] = "cancelled"
                    job["cancelled_at"] = _utc_now()
                    break
                task_id = entry["id"]
                job["current_task_id"] = task_id
                store.save_batch(job)
                try:
                    record, _result = await _execute_entry(
                        entry,
                        suite_context,
                        agent_config,
                        judge=judge,
                        judge_threshold=judge_threshold,
                        label=f"{label} \u00b7 {task_id}",
                        batch_id=job_id,
                    )
                    summary = record["summary"]
                    item = {
                        "run_id": record["id"],
                        "task_id": task_id,
                        "passed": summary.get("passed"),
                        "deterministic_passed": summary.get("deterministic_passed"),
                        "deterministic_passed_count": summary.get("deterministic_passed_count"),
                        "deterministic_total": summary.get("deterministic_total"),
                        "judge_score_5": summary.get("judge_score_5"),
                        "judge_passed": summary.get("judge_passed"),
                        "failed_metrics": summary.get("failed_metrics") or [],
                        "latency_ms": summary.get("latency_ms"),
                        "cost_usd": summary.get("cost_usd"),
                        "error": None,
                    }
                except Exception as exc:
                    detail = (
                        str(exc.detail)
                        if isinstance(exc, HTTPException)
                        else f"{type(exc).__name__}: {exc}"
                    )
                    item = {
                        "run_id": None,
                        "task_id": task_id,
                        "passed": False,
                        "deterministic_passed": False,
                        "deterministic_passed_count": 0,
                        "deterministic_total": 0,
                        "judge_score_5": None,
                        "judge_passed": None,
                        "failed_metrics": [],
                        "latency_ms": None,
                        "cost_usd": None,
                        "error": detail,
                    }
                job["results"].append(item)
                job["completed"] = len(job["results"])
                job["passed"] = sum(1 for result in job["results"] if result.get("passed"))
                job["current_task_id"] = None
                job["summary"] = _batch_summary(job)
                store.save_batch(job)
                await asyncio.sleep(0)
            else:
                job["status"] = "completed"
                job["completed_at"] = _utc_now()
        except Exception as exc:
            job["status"] = "failed"
            job["error"] = f"{type(exc).__name__}: {exc}"
            job["completed_at"] = _utc_now()
        finally:
            job["current_task_id"] = None
            job["summary"] = _batch_summary(job)
            store.save_batch(job)
            await _release_batch_slot()

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "judge_available": _judge_available(),
        }

    @app.get("/api/agents/{agent_id}/verify-owner")
    async def verify_owner(agent_id: str, request: Request) -> dict[str, Any]:
        entry = next((item for item in store.list_agents() if item["id"] == agent_id), None)
        if entry is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        if not _owner_valid(entry, request):
            raise HTTPException(status_code=401, detail="Invalid owner token.")
        return {"ok": True, "agent_id": agent_id}

    @app.get("/api/config")
    async def config() -> dict[str, Any]:
        return {
            "judge_available": _judge_available(),
            "storage": store.backend_name,
            "durable": store.durable,
            "limits": {
                "runs_per_hour_per_ip": per_ip_limit,
                "runs_per_hour_global": global_limit,
                "max_concurrent_runs": max_concurrent,
                "max_custom_tasks": max_custom_tasks,
                "batches_per_hour_per_ip": batch_per_hour,
                "max_batch_tasks": batch_max_tasks,
                "max_concurrent_batches": max_concurrent_batches,
                "submissions_per_hour_per_ip": submission_per_hour,
            },
        }

    @app.get("/api/suites")
    async def list_suites(agent_id: str | None = None) -> dict[str, Any]:
        return {"suites": _suite_summaries(agent_id)}

    @app.post("/api/suites/import", status_code=201)
    async def import_suite(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        agent_id = str(payload.get("agent_id") or "").strip()
        agent = next((item for item in store.list_agents() if item["id"] == agent_id), None)
        if agent is None:
            raise HTTPException(
                status_code=400,
                detail="suite.agent_id must reference an existing agent.",
            )
        _require_manage_agent(agent_id, request)
        try:
            suite = normalize_suite(payload, max_task_chars=max_task_chars)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        suite["agent_id"] = agent_id
        existing = store.list_suites()
        if not any(item.get("id") == suite["id"] for item in existing) and len(existing) >= 20:
            raise HTTPException(
                status_code=400,
                detail="Suite limit reached (20). Delete one before importing more.",
            )
        store.save_suite(suite)
        return {
            "suite": {**suite_summary(suite), "agent_id": agent_id},
            "task_count": len(suite["tasks"]),
        }

    @app.delete("/api/suites/{suite_id}")
    async def delete_suite(suite_id: str, request: Request) -> dict[str, Any]:
        suite = next((item for item in store.list_suites() if item["id"] == suite_id), None)
        if suite_id == "custom" or suite is None:
            raise HTTPException(status_code=404, detail="Imported suite not found.")
        _require_manage_agent(str(suite.get("agent_id") or ""), request)
        store.delete_suite(suite_id)
        return {"success": True}

    @app.get("/api/agents")
    async def list_agents() -> dict[str, Any]:
        return {"agents": [_agent_payload(entry) for entry in store.list_agents()]}

    @app.get("/api/agents/{agent_id}")
    async def get_agent(agent_id: str) -> dict[str, Any]:
        entry = next((item for item in store.list_agents() if item["id"] == agent_id), None)
        if entry is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        return {"agent": _agent_payload(entry)}

    @app.post("/api/agents/submit", status_code=201)
    async def submit_agent(payload: AgentIn, request: Request) -> dict[str, Any]:
        """Public agent submission: returns a one-time owner token for management."""
        await _acquire_submission_slot(request)
        name = payload.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Agent name is required.")
        try:
            base_url = validate_agent_url(payload.base_url, resolve=False)
            website_url = _validate_website_url(payload.website_url)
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
        owner_token = "vo_" + secrets.token_urlsafe(32)
        entry = {
            "id": agent_id,
            "name": name,
            "description": (payload.description or "").strip(),
            "website_url": website_url,
            "base_url": base_url,
            "api_key": payload.api_key.strip() if payload.api_key else None,
            "auth_header": (payload.auth_header or "Authorization").strip() or "Authorization",
            "auth_scheme": (payload.auth_scheme or "").strip(),
            "stream": bool(payload.stream),
            "owner_token_hash": _hash_owner_token(owner_token),
        }
        store.add_agent(entry)
        return {
            "agent": _agent_payload(entry),
            "owner_token": owner_token,
            "owner_token_once": True,
        }

    @app.delete("/api/agents/{agent_id}")
    async def delete_agent(agent_id: str, request: Request) -> dict[str, Any]:
        existing = next((item for item in store.list_agents() if item["id"] == agent_id), None)
        if existing is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        _require_manage_agent(agent_id, request)
        store.delete_agent(agent_id)
        return {"success": True}

    @app.put("/api/agents/{agent_id}")
    async def update_agent(agent_id: str, payload: AgentUpdateIn, request: Request) -> dict[str, Any]:
        existing = next((item for item in store.list_agents() if item["id"] == agent_id), None)
        if existing is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        _require_manage_agent(agent_id, request)
        updated = dict(existing)
        if payload.name is not None:
            name = payload.name.strip()
            if not name:
                raise HTTPException(status_code=400, detail="Agent name is required.")
            updated["name"] = name
        if payload.base_url is not None:
            try:
                updated["base_url"] = validate_agent_url(payload.base_url, resolve=False)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        if payload.description is not None:
            updated["description"] = payload.description.strip()
        if payload.website_url is not None:
            try:
                updated["website_url"] = _validate_website_url(payload.website_url)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        if payload.auth_header is not None:
            updated["auth_header"] = payload.auth_header.strip() or "Authorization"
        if payload.auth_scheme is not None:
            updated["auth_scheme"] = payload.auth_scheme.strip()
        if payload.stream is not None:
            updated["stream"] = bool(payload.stream)
        if payload.clear_api_key:
            updated["api_key"] = None
        elif payload.api_key is not None and payload.api_key.strip():
            updated["api_key"] = payload.api_key.strip()
        store.add_agent(updated)
        return {"agent": _sanitize_agent(updated)}

    @app.post("/api/agents/{agent_id}/test")
    async def test_agent(agent_id: str, request: Request) -> dict[str, Any]:
        entry = next((item for item in store.list_agents() if item["id"] == agent_id), None)
        if entry is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        _require_manage_agent(agent_id, request)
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
    async def list_tasks(agent_id: str | None = None) -> dict[str, Any]:
        all_tasks: list[dict[str, Any]] = []
        suites = [
            item
            for item in store.list_suites()
            if not agent_id or item.get("agent_id") == agent_id
        ]
        for suite in suites:
            all_tasks.extend(_imported_suite_entries(suite))
        for entry in store.list_custom():
            if agent_id and entry.get("agent_id") != agent_id:
                continue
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
            "suites": _suite_summaries(agent_id),
            "tasks": all_tasks,
        }

    @app.post("/api/tasks", status_code=201)
    async def create_task(payload: CustomTaskIn, request: Request) -> dict[str, Any]:
        agent_id = (payload.agent_id or "").strip()
        if not agent_id or not any(item["id"] == agent_id for item in store.list_agents()):
            raise HTTPException(
                status_code=400,
                detail="agent_id must reference an existing agent.",
            )
        _require_manage_agent(agent_id, request)
        raw_turns = payload.turns or []
        turns = [str(item).strip() for item in raw_turns if str(item).strip()]
        message = (payload.message or "").strip()
        if turns and not message:
            message = turns[0]
        if message and not turns:
            turns = []
        entry: dict[str, Any] = {
            "id": "",
            "agent_id": agent_id,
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
    async def delete_task(task_id: str, request: Request) -> dict[str, Any]:
        entry = next((item for item in store.list_custom() if item.get("id") == task_id), None)
        if entry is None:
            raise HTTPException(status_code=404, detail="Custom task not found.")
        _require_manage_agent(str(entry.get("agent_id") or ""), request)
        store.delete_custom(task_id)
        return {"success": True}

    @app.get("/api/runs")
    async def list_runs(
        limit: int = Query(default=50, ge=1, le=200),
        agent_id: str | None = None,
    ) -> dict[str, Any]:
        runs = store.list_runs(agent_id=agent_id or None, limit=limit)
        return {"runs": runs}

    @app.get("/api/runs/{run_id}")
    async def get_run(run_id: str) -> dict[str, Any]:
        record = store.get_run(run_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        return record

    @app.delete("/api/runs/{run_id}")
    async def delete_run(run_id: str, request: Request) -> dict[str, Any]:
        record = store.get_run(run_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        _require_manage_agent(str(record.get("agent_id") or ""), request)
        store.delete("run", run_id)
        return {"success": True}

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
        owner_agent = suite_context.get("agent_id")
        if owner_agent and owner_agent != payload.agent_id:
            raise HTTPException(
                status_code=400,
                detail=f"Task belongs to agent '{owner_agent}', not '{payload.agent_id}'.",
            )
        use_judge = bool(payload.judge and suite_context.get("judge"))
        if use_judge and not _can_manage_agent(payload.agent_id, request):
            raise HTTPException(
                status_code=401,
                detail="Judge scoring requires the agent owner token.",
            )

        await _acquire_run_slot(request)
        try:
            record, _result = await _execute_entry(
                entry,
                suite_context,
                agent_config,
                judge=use_judge,
                judge_threshold=payload.judge_threshold,
                label=payload.label,
            )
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

    @app.post("/api/batches", status_code=202)
    async def create_batch(payload: BatchRequest, request: Request) -> dict[str, Any]:
        suite = next((item for item in store.list_suites() if item["id"] == payload.suite), None)
        if suite is None:
            raise HTTPException(
                status_code=404,
                detail=f"Suite '{payload.suite}' not found. Import a suite first.",
            )
        agent_config = next(
            (item for item in store.list_agents() if item["id"] == payload.agent_id), None
        )
        if agent_config is None:
            raise HTTPException(status_code=404, detail=f"Agent '{payload.agent_id}' not found.")
        _require_manage_agent(payload.agent_id, request)
        owner_agent = suite.get("agent_id")
        if owner_agent != payload.agent_id:
            raise HTTPException(
                status_code=400,
                detail=f"Suite '{suite['id']}' is not assigned to agent '{payload.agent_id}'.",
            )
        suite_tasks = list(suite.get("tasks") or [])
        tasks = list(suite_tasks)
        if payload.tier:
            allowed = set((suite.get("tiers") or {}).get(payload.tier) or [])
            if not allowed:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unknown tier '{payload.tier}' for suite '{suite['id']}'.",
                )
            tasks = [item for item in tasks if item["id"] in allowed]
        if payload.task_ids:
            known = {item["id"] for item in suite_tasks}
            unknown = [task_id for task_id in payload.task_ids if task_id not in known]
            if unknown:
                raise HTTPException(
                    status_code=400,
                    detail="Unknown task id(s): " + ", ".join(unknown),
                )
            wanted = set(payload.task_ids)
            tasks = [item for item in tasks if item["id"] in wanted]
        if not tasks:
            raise HTTPException(status_code=400, detail="No tasks selected for this batch.")
        if len(tasks) > batch_max_tasks:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Batch limited to {batch_max_tasks} tasks. Choose a tier or specify task_ids."
                ),
            )
        use_judge = bool(payload.judge and suite.get("judge"))
        if use_judge and not _judge_available():
            raise HTTPException(
                status_code=400,
                detail="Judge is not configured on the server (missing LLM API key).",
            )

        await _acquire_batch_slot(request)
        batch_id = f"batch_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        label = (payload.label or "").strip() or f"{suite.get('name') or suite['id']} \u00b7 {payload.tier or 'all tasks'}"
        job: dict[str, Any] = {
            "id": batch_id,
            "created_at": _utc_now(),
            "label": label,
            "suite": suite["id"],
            "suite_name": suite.get("name") or suite["id"],
            "agent_id": str(agent_config["id"]),
            "agent_name": agent_config.get("name") or str(agent_config["id"]),
            "judge": use_judge,
            "judge_threshold": payload.judge_threshold,
            "tier": payload.tier,
            "status": "queued",
            "total": len(tasks),
            "completed": 0,
            "passed": 0,
            "current_task_id": None,
            "results": [],
            "summary": _batch_summary({"results": []}),
            "error": None,
        }
        batch_jobs[batch_id] = job
        store.save_batch(job)
        entries = _imported_suite_entries({**suite, "tasks": tasks})
        try:
            background = asyncio.create_task(
                _run_batch(
                    batch_id,
                    suite,
                    entries,
                    agent_config,
                    judge=use_judge,
                    judge_threshold=payload.judge_threshold,
                    label=label,
                )
            )
        except Exception:
            await _release_batch_slot()
            raise
        batch_tasks.add(background)
        background.add_done_callback(batch_tasks.discard)
        return job

    @app.get("/api/batches")
    async def list_batches(
        limit: int = Query(default=25, ge=1, le=100),
        agent_id: str | None = None,
    ) -> dict[str, Any]:
        merged: dict[str, dict[str, Any]] = {
            str(item["id"]): item for item in store.list_batches() if item.get("id")
        }
        merged.update(batch_jobs)
        jobs = list(merged.values())
        if agent_id:
            jobs = [job for job in jobs if job.get("agent_id") == agent_id]
        ordered = sorted(
            jobs,
            key=lambda item: str(item.get("created_at") or ""),
            reverse=True,
        )
        return {
            "batches": [
                {key: value for key, value in job.items() if key != "results"}
                for job in ordered[:limit]
            ]
        }

    @app.get("/api/batches/{batch_id}")
    async def get_batch(batch_id: str) -> dict[str, Any]:
        job = batch_jobs.get(batch_id) or store.get_batch(batch_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Batch not found.")
        return job

    @app.post("/api/batches/{batch_id}/cancel")
    async def cancel_batch(batch_id: str, request: Request) -> dict[str, Any]:
        job = batch_jobs.get(batch_id)
        if job is None:
            persisted = store.get_batch(batch_id)
            if persisted is None:
                raise HTTPException(status_code=404, detail="Batch not found.")
            _require_manage_agent(str(persisted.get("agent_id") or ""), request)
            return persisted
        _require_manage_agent(str(job.get("agent_id") or ""), request)
        if job.get("status") in {"queued", "running"}:
            job["cancel_requested"] = True
            store.save_batch(job)
        return job

    @app.delete("/api/batches/{batch_id}")
    async def delete_batch(batch_id: str, request: Request) -> dict[str, Any]:
        job = batch_jobs.get(batch_id)
        persisted = job or store.get_batch(batch_id)
        if persisted is None:
            raise HTTPException(status_code=404, detail="Batch not found.")
        _require_manage_agent(str(persisted.get("agent_id") or ""), request)
        if job is not None and job.get("status") in {"queued", "running"}:
            raise HTTPException(
                status_code=409,
                detail="Cancel the running batch before deleting it.",
            )
        deleted = store.delete_batch(batch_id)
        batch_jobs.pop(batch_id, None)
        if not deleted:
            raise HTTPException(status_code=404, detail="Batch not found.")
        return {"success": True}

    return app


app = create_app()
