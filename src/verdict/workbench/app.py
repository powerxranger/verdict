"""Thin FastAPI wrapper around the Verdict Roamly runner.

Designed as the backend for the Roamly Eval Workbench: browse suite tasks,
add custom tasks, run one task live, inspect its trace/metrics/judge output,
and compare saved runs. Roamly and judge API keys stay on the server; the
browser only talks to this API.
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
from verdict.agents.roamly import DEFAULT_ROAMLY_URL, RoamlyAgent
from verdict.compare import compare_runs
from verdict.judge import (
    PlanJudge,
    RubricJudge,
    judge_results,
    validate_judge_config,
)
from verdict.runner import run_suite
from verdict.schemas import RunResult, Task, Trace
from verdict.suites.generic import GenericSuite, validate_declarative_checks
from verdict.suites.roamly import RoamlySuite

# Local dev loads repo-root .env; deployed environments set vars directly.
load_dotenv()

DEFAULT_TASKS_PATH = (
    Path(__file__).resolve().parents[3] / "data" / "roamly" / "tasks.json"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _tasks_path() -> Path:
    override = os.getenv("VERDICT_ROAMLY_TASKS")
    if override:
        return Path(override)
    if DEFAULT_TASKS_PATH.exists():
        return DEFAULT_TASKS_PATH
    cwd_path = Path("data/roamly/tasks.json")
    return cwd_path if cwd_path.exists() else DEFAULT_TASKS_PATH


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


def _slugify_task_id(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower()).strip("-")
    return slug[:64].strip("-")


def _validate_expected_checks(expected: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a task's expected block (legacy + declarative checks)."""
    cleaned = dict(expected or {})
    response_type = cleaned.get("response_type")
    if response_type is not None and response_type not in {"plan", "conversation"}:
        raise HTTPException(
            status_code=400,
            detail="expected.response_type must be 'plan', 'conversation', or omitted.",
        )
    for key in ("must_mention", "must_not_mention"):
        if cleaned.get(key) is None:
            continue
        raw = cleaned[key]
        if not isinstance(raw, list):
            raise HTTPException(status_code=400, detail=f"expected.{key} must be a list of strings.")
        terms = [str(item).strip() for item in raw if str(item).strip()]
        if len(terms) > 50:
            raise HTTPException(
                status_code=400, detail=f"expected.{key} supports at most 50 terms."
            )
        if any(len(term) > 200 for term in terms):
            raise HTTPException(
                status_code=400,
                detail=f"expected.{key} terms must be 200 characters or fewer.",
            )
        cleaned[key] = terms
    regex = cleaned.get("regex")
    if regex is not None and regex != "":
        if not isinstance(regex, str):
            raise HTTPException(status_code=400, detail="expected.regex must be a string.")
        if len(regex) > 500:
            raise HTTPException(
                status_code=400, detail="expected.regex must be 500 characters or fewer."
            )
        try:
            re.compile(regex)
        except re.error as exc:
            raise HTTPException(
                status_code=400,
                detail=f"expected.regex is not a valid regex: {exc}",
            ) from exc
    elif "regex" in cleaned:
        cleaned.pop("regex", None)
    fields = cleaned.get("fields")
    if fields is not None:
        if not isinstance(fields, dict):
            raise HTTPException(
                status_code=400,
                detail="expected.fields must be an object mapping output paths to values.",
            )
        if len(fields) > 50:
            raise HTTPException(
                status_code=400, detail="expected.fields supports at most 50 paths."
            )
        for path in fields:
            if not str(path).strip() or len(str(path)) > 200:
                raise HTTPException(
                    status_code=400,
                    detail="expected.fields keys must be non-empty paths of 200 characters or fewer.",
                )
    if cleaned.get("checks") is not None:
        try:
            cleaned["checks"] = validate_declarative_checks(cleaned["checks"])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return cleaned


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


def _entry_from_task(
    task: Task,
    *,
    custom: bool,
    tier_tags: list[str],
    suite: str = "roamly",
    imported: bool = False,
) -> dict[str, Any]:
    turns = task.input.get("turns")
    return {
        "id": task.id,
        "message": task.input.get("message") or "",
        "turns": turns if isinstance(turns, list) else None,
        "expected": task.expected or {},
        "metadata": task.metadata or {},
        "custom": custom,
        "imported": imported,
        "suite": suite,
        "ref": f"{suite}:{task.id}",
        "tier_tags": tier_tags,
    }


class _SingleTaskSuite:
    """Suite adapter that exposes one task while reusing Roamly scoring."""

    name = "roamly"

    def __init__(self, scorer: RoamlySuite, task: Task) -> None:
        self.scorer = scorer
        self.task = task

    def tasks(self, limit: int | None = None) -> list[Task]:
        if limit is not None and limit < 1:
            return []
        return [self.task]

    def score(self, task: Task, trace: Trace):
        return self.scorer.score(task, trace)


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
    agent_id: str = "roamly"
    judge: bool = True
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

    def _read_custom(self) -> list[dict[str, Any]]:
        if not self.custom_path.exists():
            return []
        try:
            payload = json.loads(self.custom_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return payload if isinstance(payload, list) else []

    def _write_custom(self, entries: list[dict[str, Any]]) -> None:
        tmp = self.custom_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.custom_path)

    def list_custom(self) -> list[dict[str, Any]]:
        return self._read_custom()

    def add_custom(self, entry: dict[str, Any]) -> None:
        entries = self._read_custom()
        entries.append(entry)
        self._write_custom(entries)

    def delete_custom(self, task_id: str) -> bool:
        entries = self._read_custom()
        remaining = [item for item in entries if item.get("id") != task_id]
        if len(remaining) == len(entries):
            return False
        self._write_custom(remaining)
        return True

    def _read_agents(self) -> list[dict[str, Any]]:
        if not self.agents_path.exists():
            return []
        try:
            payload = json.loads(self.agents_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return payload if isinstance(payload, list) else []

    def _write_agents(self, entries: list[dict[str, Any]]) -> None:
        tmp = self.agents_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.agents_path)

    def list_agents(self) -> list[dict[str, Any]]:
        return self._read_agents()

    def add_agent(self, entry: dict[str, Any]) -> None:
        entries = self._read_agents()
        entries.append(entry)
        self._write_agents(entries)

    def delete_agent(self, agent_id: str) -> bool:
        entries = self._read_agents()
        remaining = [item for item in entries if item.get("id") != agent_id]
        if len(remaining) == len(entries):
            return False
        self._write_agents(remaining)
        return True

    def _read_suites(self) -> list[dict[str, Any]]:
        if not self.suites_path.exists():
            return []
        try:
            payload = json.loads(self.suites_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return payload if isinstance(payload, list) else []

    def _write_suites(self, entries: list[dict[str, Any]]) -> None:
        tmp = self.suites_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.suites_path)

    def list_suites(self) -> list[dict[str, Any]]:
        return self._read_suites()

    def save_suite(self, entry: dict[str, Any]) -> None:
        entries = [item for item in self._read_suites() if item.get("id") != entry.get("id")]
        entries.append(entry)
        self._write_suites(entries)

    def delete_suite(self, suite_id: str) -> bool:
        entries = self._read_suites()
        remaining = [item for item in entries if item.get("id") != suite_id]
        if len(remaining) == len(entries):
            return False
        self._write_suites(remaining)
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
                    "agent_id": record.get("agent_id", "roamly"),
                    "agent_name": record.get("agent_name", record.get("agent", "roamly")),
                    "judge": record.get("judge"),
                    "summary": record.get("summary"),
                }
            )
        records.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return records


def _load_builtin_entries() -> tuple[list[dict[str, Any]], dict[str, list[str]], str]:
    path = _tasks_path()
    if not path.exists():
        raise HTTPException(status_code=500, detail=f"Roamly tasks file not found at {path}.")
    raw = json.loads(path.read_text(encoding="utf-8"))
    tiers = raw.get("tiers", {}) if isinstance(raw, dict) else {}
    description = str(raw.get("description") or "") if isinstance(raw, dict) else ""
    tasks = RoamlySuite(data_path=path).tasks()
    entries = []
    for task in tasks:
        tags = [name for name, ids in tiers.items() if task.id in set(ids or [])]
        entries.append(_entry_from_task(task, custom=False, tier_tags=tags))
    return entries, tiers, description


def _build_single_task(entry: dict[str, Any]) -> Task:
    return _entry_to_task(entry)


def _suite_summary(suite: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": suite.get("id"),
        "name": suite.get("name"),
        "description": suite.get("description") or "",
        "task_count": len(suite.get("tasks") or []),
        "tiers": suite.get("tiers") or {},
        "has_judge": bool(suite.get("judge")),
        "imported": bool(suite.get("imported", True)),
        "built_in": bool(suite.get("built_in", False)),
    }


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


def _normalize_imported_suite(
    payload: dict[str, Any],
    *,
    max_task_chars: int,
) -> dict[str, Any]:
    """Validate a suite JSON payload and normalize it for storage."""
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Suite payload must be a JSON object.")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Suites need a non-empty name.")
    raw_id = str(payload.get("id") or name)
    suite_id = _slugify_task_id(raw_id)
    if not suite_id:
        raise HTTPException(status_code=400, detail="Suite name has no usable characters.")
    if suite_id in {"roamly", "custom"}:
        raise HTTPException(
            status_code=400,
            detail=f"Suite id '{suite_id}' is reserved.",
        )

    raw_tiers = payload.get("tiers") or {}
    if not isinstance(raw_tiers, dict):
        raise HTTPException(status_code=400, detail="suite.tiers must be an object.")
    tiers: dict[str, list[str]] = {}
    for tier_name, ids in raw_tiers.items():
        if not isinstance(ids, list):
            raise HTTPException(
                status_code=400, detail=f"suite.tiers.{tier_name} must be a list of task ids."
            )
        tiers[str(tier_name)] = [str(item) for item in ids]

    judge_config: dict[str, Any] | None = None
    if payload.get("judge") is not None:
        try:
            judge_config = validate_judge_config(payload.get("judge"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    raw_tasks = payload.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise HTTPException(status_code=400, detail="suite.tasks must be a non-empty list.")
    if len(raw_tasks) > 500:
        raise HTTPException(status_code=400, detail="Suites support at most 500 tasks.")

    normalized_tasks: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, raw_task in enumerate(raw_tasks, start=1):
        if not isinstance(raw_task, dict):
            raise HTTPException(
                status_code=400, detail=f"tasks[{index}] must be an object."
            )
        task_id = str(raw_task.get("id") or "").strip()
        if not task_id or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", task_id):
            raise HTTPException(
                status_code=400,
                detail=f"tasks[{index}].id must be a non-empty id using letters, numbers, '.', '_' or '-'.",
            )
        if task_id in seen_ids:
            raise HTTPException(
                status_code=400, detail=f"Duplicate task id in suite: '{task_id}'."
            )
        seen_ids.add(task_id)

        raw_turns = raw_task.get("turns") or []
        if not isinstance(raw_turns, list):
            raise HTTPException(status_code=400, detail=f"Task '{task_id}': turns must be a list.")
        turns = [str(item).strip() for item in raw_turns if str(item).strip()]
        message = str(raw_task.get("message") or "").strip()
        if turns and not message:
            message = turns[0]
        if not message and not turns:
            raise HTTPException(
                status_code=400, detail=f"Task '{task_id}' needs a message or turns."
            )
        if len(turns) > 4:
            raise HTTPException(
                status_code=400, detail=f"Task '{task_id}' supports at most 4 turns."
            )
        chars = sum(len(item) for item in turns) if turns else len(message)
        if chars > max_task_chars:
            raise HTTPException(
                status_code=400,
                detail=f"Task '{task_id}' text is too long (max {max_task_chars} characters).",
            )
        raw_expected = raw_task.get("expected") or {}
        if not isinstance(raw_expected, dict):
            raise HTTPException(
                status_code=400, detail=f"Task '{task_id}': expected must be an object."
            )
        expected = _validate_expected_checks(raw_expected)
        raw_metadata = raw_task.get("metadata") or {}
        if not isinstance(raw_metadata, dict):
            raise HTTPException(
                status_code=400, detail=f"Task '{task_id}': metadata must be an object."
            )
        tier_tags = [tier for tier, ids in tiers.items() if task_id in set(ids)]
        normalized_tasks.append(
            {
                "id": task_id,
                "message": message,
                "turns": turns or None,
                "expected": expected,
                "metadata": raw_metadata,
                "tier_tags": tier_tags,
            }
        )

    return {
        "id": suite_id,
        "name": name,
        "description": str(payload.get("description") or ""),
        "tiers": tiers,
        "judge": judge_config,
        "tasks": normalized_tasks,
        "imported": True,
        "built_in": False,
    }


def _sanitize_agent(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry.get("id"),
        "name": entry.get("name"),
        "adapter": entry.get("adapter", "http"),
        "base_url": entry.get("base_url"),
        "auth_header": entry.get("auth_header", "Authorization"),
        "auth_scheme": entry.get("auth_scheme", "Bearer"),
        "stream": bool(entry.get("stream", False)),
        "built_in": bool(entry.get("built_in")),
        "has_auth": bool(entry.get("api_key")),
    }


def _builtin_roamly_agent(roamly_url: str | None) -> dict[str, Any]:
    return {
        "id": "roamly",
        "name": "Roamly AI",
        "adapter": "roamly",
        "base_url": roamly_url or DEFAULT_ROAMLY_URL,
        "stream": True,
        "built_in": True,
        "api_key": None,
    }


def _judge_applicable(agent_config: dict[str, Any], suite_context: dict[str, Any]) -> bool:
    if suite_context.get("judge"):
        return True
    return agent_config.get("adapter") == "roamly"


async def _execute_task(
    task: Task,
    *,
    agent_id: str,
    agent_config: dict[str, Any],
    suite_context: dict[str, Any],
    judge: bool,
    judge_threshold: float,
    roamly_url: str | None = None,
) -> RunResult:
    legacy_roamly = bool(suite_context.get("legacy"))
    is_roamly_agent = agent_config.get("adapter") == "roamly" or agent_id == "roamly"
    if is_roamly_agent:
        agent: Any = RoamlyAgent(
            base_url=roamly_url or agent_config.get("base_url"),
            timeout=float(os.getenv("WORKBENCH_ROAMLY_TIMEOUT", "240")),
        )
    else:
        try:
            agent = HttpAgent(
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

    if legacy_roamly:
        suite: Any = _SingleTaskSuite(RoamlySuite(data_path=_tasks_path()), task)
    else:
        suite = GenericSuite(task, suite_name=str(suite_context.get("id") or "custom"))

    judge_client: Any = None
    if judge:
        try:
            judge_config = suite_context.get("judge")
            if judge_config:
                judge_client = RubricJudge(
                    criteria=list(judge_config["criteria"]),
                    system_prompt=str(judge_config["system_prompt"]),
                    metric_name=str(judge_config.get("metric") or "plan_quality"),
                    when=list(judge_config.get("when") or []),
                    model=os.getenv("VERDICT_JUDGE_MODEL") or None,
                    threshold=judge_threshold,
                )
            elif is_roamly_agent:
                judge_client = PlanJudge(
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
        if judge_client is not None:
            await judge_client.aclose()


def create_app(*, data_dir: Path | None = None) -> FastAPI:
    """Create a workbench app with isolated storage (handy for tests)."""
    store = WorkbenchStore(data_dir or _data_dir())
    per_ip_limit = int(os.getenv("WORKBENCH_RUNS_PER_HOUR", "12"))
    global_limit = int(os.getenv("WORKBENCH_GLOBAL_RUNS_PER_HOUR", "60"))
    max_concurrent = max(1, int(os.getenv("WORKBENCH_MAX_CONCURRENT_RUNS", "1")))
    max_custom_tasks = max(1, int(os.getenv("WORKBENCH_MAX_CUSTOM_TASKS", "50")))
    max_task_chars = max(200, int(os.getenv("WORKBENCH_MAX_TASK_CHARS", "4000")))
    rate_window_seconds = max(60.0, float(os.getenv("WORKBENCH_RATE_WINDOW_SECONDS", "3600")))
    roamly_url = os.getenv("ROAMLY_API_BASE_URL") or None

    app = FastAPI(
        title="Verdict Roamly Eval Workbench API",
        version="0.1.0",
        description="Run Roamly evals live and inspect Verdict traces, metrics, and judge scores.",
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

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "judge_available": _judge_available(),
            "roamly_base_url": roamly_url or DEFAULT_ROAMLY_URL,
        }

    @app.get("/api/config")
    async def config() -> dict[str, Any]:
        return {
            "suite": "roamly",
            "judge_available": _judge_available(),
            "roamly_base_url": roamly_url or DEFAULT_ROAMLY_URL,
            "limits": {
                "runs_per_hour_per_ip": per_ip_limit,
                "runs_per_hour_global": global_limit,
                "max_concurrent_runs": max_concurrent,
                "max_custom_tasks": max_custom_tasks,
            },
        }

    def _all_agents() -> list[dict[str, Any]]:
        return [_builtin_roamly_agent(roamly_url), *store.list_agents()]

    def _builtin_suite_summary() -> dict[str, Any]:
        builtins, tiers, description = _load_builtin_entries()
        return {
            "id": "roamly",
            "name": "Roamly AI",
            "description": description,
            "task_count": len(builtins),
            "tiers": tiers,
            "has_judge": True,
            "imported": False,
            "built_in": True,
        }

    def _suite_summaries() -> list[dict[str, Any]]:
        return [
            _builtin_suite_summary(),
            *[_suite_summary(item) for item in store.list_suites()],
        ]

    def _find_task_for_run(
        suite_id: str | None, task_id: str
    ) -> tuple[dict[str, Any], dict[str, Any]] | None:
        if suite_id in (None, "roamly"):
            builtins, _tiers, _description = _load_builtin_entries()
            for entry in builtins:
                if entry["id"] == task_id:
                    return entry, {"id": "roamly", "legacy": True, "judge": None}
            if suite_id == "roamly":
                return None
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
                    return entry, {"id": "custom", "legacy": False, "judge": None}
            if suite_id == "custom":
                return None
        suites = store.list_suites()
        candidates = [item for item in suites if item["id"] == suite_id] if suite_id else suites
        for suite in candidates:
            for entry in _imported_suite_entries(suite):
                if entry["id"] == task_id:
                    return entry, {
                        "id": suite["id"],
                        "legacy": False,
                        "judge": suite.get("judge"),
                    }
        return None

    @app.get("/api/suites")
    async def list_suites() -> dict[str, Any]:
        return {"suites": _suite_summaries()}

    @app.post("/api/suites/import", status_code=201)
    async def import_suite(payload: dict[str, Any]) -> dict[str, Any]:
        suite = _normalize_imported_suite(payload, max_task_chars=max_task_chars)
        existing = store.list_suites()
        if not any(item.get("id") == suite["id"] for item in existing) and len(existing) >= 20:
            raise HTTPException(
                status_code=400,
                detail="Suite limit reached (20). Delete one before importing more.",
            )
        store.save_suite(suite)
        return {"suite": _suite_summary(suite), "task_count": len(suite["tasks"])}

    @app.delete("/api/suites/{suite_id}")
    async def delete_suite(suite_id: str) -> dict[str, Any]:
        if suite_id in {"roamly", "custom"} or not store.delete_suite(suite_id):
            raise HTTPException(
                status_code=404,
                detail="Imported suite not found (built-in suites cannot be deleted).",
            )
        return {"success": True}

    @app.get("/api/agents")
    async def list_agents() -> dict[str, Any]:
        return {"agents": [_sanitize_agent(entry) for entry in _all_agents()]}

    @app.post("/api/agents", status_code=201)
    async def create_agent(payload: AgentIn) -> dict[str, Any]:
        name = payload.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Agent name is required.")
        try:
            base_url = validate_agent_url(payload.base_url, resolve=False)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        existing = _all_agents()
        custom = store.list_agents()
        if len(custom) >= 25:
            raise HTTPException(status_code=400, detail="Custom agent limit reached (25).")
        existing_ids = {entry["id"] for entry in existing}
        if payload.id and payload.id.strip():
            agent_id = _slugify_task_id(payload.id)
            if not agent_id:
                raise HTTPException(status_code=400, detail="Agent id has no usable characters.")
            if agent_id in existing_ids:
                raise HTTPException(status_code=409, detail=f"Agent id '{agent_id}' already exists.")
        else:
            agent_id = f"agent-{uuid.uuid4().hex[:8]}"
        entry = {
            "id": agent_id,
            "name": name,
            "adapter": "http",
            "base_url": base_url,
            "api_key": payload.api_key.strip() if payload.api_key else None,
            "auth_header": (payload.auth_header or "Authorization").strip() or "Authorization",
            "auth_scheme": (payload.auth_scheme or "").strip(),
            "stream": bool(payload.stream),
            "built_in": False,
        }
        store.add_agent(entry)
        return {"agent": _sanitize_agent(entry)}

    @app.delete("/api/agents/{agent_id}")
    async def delete_agent(agent_id: str) -> dict[str, Any]:
        if agent_id == "roamly" or not store.delete_agent(agent_id):
            raise HTTPException(
                status_code=404,
                detail="Custom agent not found (the built-in Roamly agent cannot be deleted).",
            )
        return {"success": True}

    @app.post("/api/agents/{agent_id}/test")
    async def test_agent(agent_id: str) -> dict[str, Any]:
        entry = next((item for item in _all_agents() if item["id"] == agent_id), None)
        if entry is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        if entry.get("adapter") == "roamly":
            return {
                "success": True,
                "detail": "Built-in Roamly agent uses the server-configured Roamly API.",
            }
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
        builtins, tiers, description = _load_builtin_entries()
        all_tasks = list(builtins)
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
            "suite": "roamly",
            "description": description,
            "tiers": tiers,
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
            "expected": dict(payload.expected or {}),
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

        builtins, _tiers, _description = _load_builtin_entries()
        custom = store.list_custom()
        existing_ids = {item["id"] for item in builtins} | {item["id"] for item in custom}
        if len(custom) >= max_custom_tasks:
            raise HTTPException(
                status_code=400,
                detail=f"Custom task limit reached ({max_custom_tasks}). Delete one before adding more.",
            )

        if payload.id and payload.id.strip():
            task_id = _slugify_task_id(payload.id)
            if not task_id:
                raise HTTPException(status_code=400, detail="Task id has no usable characters.")
            if task_id in existing_ids:
                raise HTTPException(status_code=409, detail=f"Task id '{task_id}' already exists.")
        else:
            task_id = f"custom-{uuid.uuid4().hex[:8]}"

        expected = _validate_expected_checks(dict(entry["expected"] or {}))
        expected.setdefault("response_type", "plan")
        if expected.get("response_type") not in {"plan", "conversation"}:
            raise HTTPException(
                status_code=400,
                detail="expected.response_type must be 'plan' or 'conversation'.",
            )
        entry["expected"] = expected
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
            raise HTTPException(
                status_code=404,
                detail="Custom task not found (built-in suite tasks cannot be deleted).",
            )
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
            (item for item in _all_agents() if item["id"] == payload.agent_id), None
        )
        if agent_config is None:
            raise HTTPException(status_code=404, detail=f"Agent '{payload.agent_id}' not found.")
        use_judge = bool(payload.judge and _judge_applicable(agent_config, suite_context))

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
                roamly_url=roamly_url,
            )
            run_id = f"run_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
            summary = summarize_result(result)
            record = {
                "id": run_id,
                "label": (payload.label or "").strip() or f"{task.id} · {_utc_now()[:19]} UTC",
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
                "created_at": base_record.get("created_at"),
                "summary": base_record.get("summary"),
            },
            "candidate": {
                "id": cand_record["id"],
                "label": cand_record.get("label"),
                "task_id": cand_record.get("task_id"),
                "created_at": cand_record.get("created_at"),
                "summary": cand_record.get("summary"),
            },
            "report": report.model_dump(mode="json"),
        }

    return app


app = create_app()
