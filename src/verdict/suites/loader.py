"""Declarative suite loading, validation, and scoring.

A suite JSON file bundles tasks, declarative checks, tiers, and an optional LLM
judge rubric. The same loader powers both the Workbench import endpoint and the
CLI ``verdict run --suite-file`` path.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from verdict.judge import validate_judge_config
from verdict.schemas import MetricResult, Task, Trace
from verdict.suites.generic import GenericSuite, validate_declarative_checks


def slugify_id(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower()).strip("-")
    return slug[:64].strip("-")


def validate_expected_checks(expected: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a task's expected block (legacy + declarative checks)."""
    if not isinstance(expected, dict):
        raise ValueError("expected must be an object.")
    cleaned = dict(expected or {})
    for key in ("must_mention", "must_not_mention"):
        if cleaned.get(key) is None:
            continue
        raw = cleaned[key]
        if not isinstance(raw, list):
            raise ValueError(f"expected.{key} must be a list of strings.")
        terms = [str(item).strip() for item in raw if str(item).strip()]
        if len(terms) > 50:
            raise ValueError(f"expected.{key} supports at most 50 terms.")
        if any(len(term) > 200 for term in terms):
            raise ValueError(f"expected.{key} terms must be 200 characters or fewer.")
        cleaned[key] = terms
    regex = cleaned.get("regex")
    if regex is not None and regex != "":
        if not isinstance(regex, str):
            raise ValueError("expected.regex must be a string.")
        if len(regex) > 500:
            raise ValueError("expected.regex must be 500 characters or fewer.")
        try:
            re.compile(regex)
        except re.error as exc:
            raise ValueError(f"expected.regex is not a valid regex: {exc}") from exc
    elif "regex" in cleaned:
        cleaned.pop("regex", None)
    fields = cleaned.get("fields")
    if fields is not None:
        if not isinstance(fields, dict):
            raise ValueError(
                "expected.fields must be an object mapping output paths to values."
            )
        if len(fields) > 50:
            raise ValueError("expected.fields supports at most 50 paths.")
        for path in fields:
            if not str(path).strip() or len(str(path)) > 200:
                raise ValueError(
                    "expected.fields keys must be non-empty paths of 200 characters or fewer."
                )
    if cleaned.get("checks") is not None:
        cleaned["checks"] = validate_declarative_checks(cleaned["checks"])
    return cleaned


def normalize_suite(payload: dict[str, Any], *, max_task_chars: int = 4000) -> dict[str, Any]:
    """Validate a suite JSON payload and normalize it for storage/execution."""
    if not isinstance(payload, dict):
        raise ValueError("Suite payload must be a JSON object.")
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("Suites need a non-empty name.")
    raw_id = str(payload.get("id") or name)
    suite_id = slugify_id(raw_id)
    if not suite_id:
        raise ValueError("Suite name has no usable characters.")
    if suite_id == "custom":
        raise ValueError("Suite id 'custom' is reserved.")

    raw_tiers = payload.get("tiers") or {}
    if not isinstance(raw_tiers, dict):
        raise ValueError("suite.tiers must be an object.")
    tiers: dict[str, list[str]] = {}
    for tier_name, ids in raw_tiers.items():
        if not isinstance(ids, list):
            raise ValueError(f"suite.tiers.{tier_name} must be a list of task ids.")
        tiers[str(tier_name)] = [str(item) for item in ids]

    judge_config: dict[str, Any] | None = None
    if payload.get("judge") is not None:
        judge_config = validate_judge_config(payload.get("judge"))

    raw_tasks = payload.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError("suite.tasks must be a non-empty list.")
    if len(raw_tasks) > 500:
        raise ValueError("Suites support at most 500 tasks.")

    normalized_tasks: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, raw_task in enumerate(raw_tasks, start=1):
        if not isinstance(raw_task, dict):
            raise ValueError(f"tasks[{index}] must be an object.")
        task_id = str(raw_task.get("id") or "").strip()
        if not task_id or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", task_id):
            raise ValueError(
                f"tasks[{index}].id must be a non-empty id using letters, numbers, '.', '_' or '-'."
            )
        if task_id in seen_ids:
            raise ValueError(f"Duplicate task id in suite: '{task_id}'.")
        seen_ids.add(task_id)

        raw_turns = raw_task.get("turns") or []
        if not isinstance(raw_turns, list):
            raise ValueError(f"Task '{task_id}': turns must be a list.")
        turns = [str(item).strip() for item in raw_turns if str(item).strip()]
        message = str(raw_task.get("message") or "").strip()
        if turns and not message:
            message = turns[0]
        if not message and not turns:
            raise ValueError(f"Task '{task_id}' needs a message or turns.")
        if len(turns) > 4:
            raise ValueError(f"Task '{task_id}' supports at most 4 turns.")
        chars = sum(len(item) for item in turns) if turns else len(message)
        if chars > max_task_chars:
            raise ValueError(
                f"Task '{task_id}' text is too long (max {max_task_chars} characters)."
            )
        expected = validate_expected_checks(raw_task.get("expected") or {})
        raw_metadata = raw_task.get("metadata") or {}
        if not isinstance(raw_metadata, dict):
            raise ValueError(f"Task '{task_id}': metadata must be an object.")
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

    has_showcase = any(
        bool((task.get("metadata") or {}).get("public_sample"))
        for task in normalized_tasks
    )
    if has_showcase:
        for task in normalized_tasks:
            metadata = dict(task.get("metadata") or {})
            metadata.setdefault("public_sample", False)
            task["metadata"] = metadata

    return {
        "id": suite_id,
        "name": name,
        "description": str(payload.get("description") or ""),
        "tiers": tiers,
        "judge": judge_config,
        "tasks": normalized_tasks,
    }


def suite_summary(suite: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": suite.get("id"),
        "name": suite.get("name"),
        "description": suite.get("description") or "",
        "task_count": len(suite.get("tasks") or []),
        "tiers": suite.get("tiers") or {},
        "has_judge": bool(suite.get("judge")),
    }


class DeclarativeSuite:
    """A Suite-protocol wrapper around a normalized suite config."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.name = str(config["id"])
        self.judge: dict[str, Any] | None = config.get("judge")
        self.tiers: dict[str, list[str]] = config.get("tiers") or {}
        self._tasks: list[Task] = [
            Task(
                id=str(item["id"]),
                input={
                    "message": str(item.get("message") or ""),
                    **(
                        {"turns": list(item["turns"])}
                        if isinstance(item.get("turns"), list) and item["turns"]
                        else {}
                    ),
                },
                expected=item.get("expected") or {},
                metadata=item.get("metadata") or {},
            )
            for item in config.get("tasks") or []
        ]

    @classmethod
    def from_payload(
        cls, payload: dict[str, Any], *, max_task_chars: int = 4000
    ) -> "DeclarativeSuite":
        return cls(normalize_suite(payload, max_task_chars=max_task_chars))

    @classmethod
    def from_file(
        cls, path: str | Path, *, max_task_chars: int = 4000
    ) -> "DeclarativeSuite":
        source = Path(path)
        if not source.exists():
            raise FileNotFoundError(f"Suite file not found: {source}")
        payload = json.loads(source.read_text(encoding="utf-8"))
        return cls.from_payload(payload, max_task_chars=max_task_chars)

    def select(
        self,
        *,
        task_ids: list[str] | None = None,
        tier: str | None = None,
        only_failed_ids: set[str] | None = None,
    ) -> "DeclarativeSuite":
        tasks = list(self.config.get("tasks") or [])
        if tier:
            allowed = set(self.tiers.get(tier) or [])
            if not allowed:
                available = ", ".join(sorted(self.tiers)) or "none"
                raise ValueError(
                    f"Unknown suite tier '{tier}' (available: {available})."
                )
            tasks = [item for item in tasks if item["id"] in allowed]
        if task_ids:
            known = {item["id"] for item in self.config.get("tasks") or []}
            unknown = [task_id for task_id in task_ids if task_id not in known]
            if unknown:
                raise ValueError("Unknown task id(s): " + ", ".join(unknown))
            wanted = set(task_ids)
            tasks = [item for item in tasks if item["id"] in wanted]
        if only_failed_ids is not None:
            tasks = [item for item in tasks if item["id"] in only_failed_ids]
        return DeclarativeSuite({**self.config, "tasks": tasks})

    def tasks(self, limit: int | None = None) -> list[Task]:
        return self._tasks[:limit] if limit is not None else list(self._tasks)

    def score(self, task: Task, trace: Trace) -> list[MetricResult]:
        return GenericSuite(task, suite_name=self.name).score(task, trace)
