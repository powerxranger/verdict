"""Declarative scoring for arbitrary HTTP agents.

Expected checks supported in a task's ``expected`` block:
- must_mention: list[str]  (all terms should appear in the output text)
- must_not_mention: list[str]  (none should appear)
- regex: regex pattern the output text should match
- fields: mapping of dotted output paths to expected values
Without any checks, the suite only verifies that a non-empty output was returned.
"""

from __future__ import annotations

import json
import re
from typing import Any

from verdict.metrics import metric
from verdict.schemas import MetricResult, Task, Trace


def _output_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for key in ("answer", "text", "response", "output", "message"):
            candidate = value.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(value)


def _field_value(value: Any, path: str) -> tuple[bool, Any]:
    current = value
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return False, None
    return True, current


class GenericSuite:
    """Score one task with declarative checks from its expected block."""

    name = "custom"

    def __init__(self, task: Task) -> None:
        self.task = task

    def tasks(self, limit: int | None = None) -> list[Task]:
        if limit is not None and limit < 1:
            return []
        return [self.task]

    def score(self, task: Task, trace: Trace) -> list[MetricResult]:
        expected = task.expected or {}
        text = _output_text(trace.output)
        error = (trace.metadata or {}).get("error")
        metrics: list[MetricResult] = [
            metric(
                "output_present",
                passed=bool(text) and not error,
                score=1.0 if (text and not error) else 0.0,
                detail=str(error) if error else f"output_chars={len(text)}",
            )
        ]
        if not text and error:
            return metrics

        folded = text.lower()
        must_mention = [str(term) for term in (expected.get("must_mention") or []) if str(term).strip()]
        if must_mention:
            found = [term for term in must_mention if term.lower() in folded]
            missing = [term for term in must_mention if term not in found]
            metrics.append(
                metric(
                    "key_points_covered",
                    passed=not missing,
                    score=len(found) / len(must_mention),
                    detail=f"found={found}" + (f" missing={missing}" if missing else ""),
                )
            )

        forbidden = [str(term) for term in (expected.get("must_not_mention") or []) if str(term).strip()]
        if forbidden:
            present = [term for term in forbidden if term.lower() in folded]
            metrics.append(
                metric(
                    "forbidden_terms_absent",
                    passed=not present,
                    score=1.0 if not present else 0.0,
                    detail=f"present={present}" if present else "none found",
                )
            )

        pattern = expected.get("regex")
        if isinstance(pattern, str) and pattern.strip():
            try:
                matched = re.search(pattern, text, re.IGNORECASE) is not None
                detail = f"pattern={pattern!r}"
            except re.error as exc:
                matched = False
                detail = f"invalid regex: {exc}"
            metrics.append(
                metric(
                    "regex_matched",
                    passed=matched,
                    score=1.0 if matched else 0.0,
                    detail=detail,
                )
            )

        fields = expected.get("fields")
        if isinstance(fields, dict) and fields:
            failed: list[str] = []
            for path, wanted in fields.items():
                found, actual = _field_value(trace.output, str(path))
                if not found or actual != wanted:
                    failed.append(f"{path}: expected {wanted!r}, got {actual!r}")
            metrics.append(
                metric(
                    "fields_match",
                    passed=not failed,
                    score=(len(fields) - len(failed)) / len(fields),
                    detail="; ".join(failed) if failed else f"{len(fields)} fields matched",
                )
            )
        return metrics
