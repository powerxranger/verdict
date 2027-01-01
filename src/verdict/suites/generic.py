"""Declarative scoring for generic HTTP agents.

A task's ``expected`` block can contain legacy convenience checks:

- ``must_mention`` / ``must_not_mention`` — list of terms
- ``regex`` — case-insensitive regex over the output text
- ``fields`` — mapping of dotted output paths to expected values

and/or a generic ``checks`` list:

- ``equals`` / ``last_equals`` — dotted path value (or last list item) equality
- ``truthy`` — path exists and is non-empty
- ``min_length`` — string at path has at least ``min`` characters
- ``array_length_equals`` / ``array_length_min`` / ``array_length_max`` — list length constraints
- ``max_value`` — numeric value at ``path`` is at most ``value``
- ``contains_all`` — every value appears in the text at ``path``
  (``$text`` means the flattened output text; ``fold`` strips accents + case)
- ``not_contains`` — none of ``values`` appears in the text at ``path``
  (``$text`` means the flattened output text; ``fold`` strips accents + case)
- ``non_empty`` — all ``paths`` non-empty and at least one path in each
  ``any_of`` group non-empty

Dotted paths are resolved against ``{"output": trace.output,
"metadata": trace.metadata}``.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

from verdict.metrics import metric
from verdict.schemas import MetricResult, Task, Trace

_MISSING = object()
SUPPORTED_CHECKS = {
    "equals",
    "last_equals",
    "truthy",
    "min_length",
    "array_length_equals",
    "array_length_min",
    "array_length_max",
    "max_value",
    "contains_all",
    "not_contains",
    "non_empty",
}


def validate_declarative_checks(checks: Any) -> list[dict[str, Any]]:
    """Validate a task's declarative ``expected.checks`` list."""
    if not isinstance(checks, list):
        raise ValueError("expected.checks must be a list of check objects.")
    if len(checks) > 100:
        raise ValueError("expected.checks supports at most 100 checks.")
    for index, check in enumerate(checks, start=1):
        if not isinstance(check, dict):
            raise ValueError(f"expected.checks[{index}] must be an object.")
        kind = check.get("type")
        if kind not in SUPPORTED_CHECKS:
            raise ValueError(
                f"expected.checks[{index}] has unsupported type {kind!r} "
                f"(supported: {', '.join(sorted(SUPPORTED_CHECKS))})."
            )
        name = check.get("name")
        if name is not None and (not isinstance(name, str) or not name.strip()):
            raise ValueError(f"expected.checks[{index}].name must be a non-empty string.")
        if kind in {"equals", "last_equals"}:
            if not isinstance(check.get("path"), str) or not check["path"].strip():
                raise ValueError(f"expected.checks[{index}].path is required.")
            if "value" not in check:
                raise ValueError(f"expected.checks[{index}].value is required.")
        elif kind == "truthy":
            if not isinstance(check.get("path"), str) or not check["path"].strip():
                raise ValueError(f"expected.checks[{index}].path is required.")
        elif kind == "min_length":
            if not isinstance(check.get("path"), str) or not check["path"].strip():
                raise ValueError(f"expected.checks[{index}].path is required.")
            min_len = check.get("min")
            if isinstance(min_len, bool) or not isinstance(min_len, (int, float)) or min_len < 0:
                raise ValueError(f"expected.checks[{index}].min must be a non-negative number.")
        elif kind in {"array_length_equals", "array_length_min", "array_length_max"}:
            if not isinstance(check.get("path"), str) or not check["path"].strip():
                raise ValueError(f"expected.checks[{index}].path is required.")
            key = {
                "array_length_equals": "value",
                "array_length_min": "min",
                "array_length_max": "max",
            }[kind]
            raw = check.get(key)
            if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
                raise ValueError(f"expected.checks[{index}].{key} must be a non-negative integer.")
        elif kind == "max_value":
            if not isinstance(check.get("path"), str) or not check["path"].strip():
                raise ValueError(f"expected.checks[{index}].path is required.")
            raw = check.get("value")
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError(f"expected.checks[{index}].value must be a number.")
        elif kind in {"contains_all", "not_contains"}:
            path = check.get("path", "$text")
            if not isinstance(path, str) or not path.strip():
                raise ValueError(f"expected.checks[{index}].path must be a non-empty string.")
            values = check.get("values")
            if not isinstance(values, list) or not values:
                raise ValueError(f"expected.checks[{index}].values must be a non-empty list.")
            if any(not isinstance(item, str) or not item.strip() for item in values):
                raise ValueError(f"expected.checks[{index}].values must contain non-empty strings.")
        elif kind == "non_empty":
            paths = check.get("paths") or []
            any_of = check.get("any_of") or []
            if not isinstance(paths, list) or any(
                not isinstance(path, str) or not path.strip() for path in paths
            ):
                raise ValueError(f"expected.checks[{index}].paths must be a list of strings.")
            if not isinstance(any_of, list) or any(
                not isinstance(group, list)
                or any(not isinstance(path, str) or not path.strip() for path in group)
                for group in any_of
            ):
                raise ValueError(
                    f"expected.checks[{index}].any_of must be a list of string lists."
                )
            if not paths and not any_of:
                raise ValueError(
                    f"expected.checks[{index}] needs paths and/or any_of entries."
                )
    return checks


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    folded = "".join(char for char in decomposed if not unicodedata.combining(char))
    return folded.lower()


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


def _collect_strings(value: Any, parts: list[str]) -> None:
    if isinstance(value, str):
        if value.strip():
            parts.append(value)
    elif isinstance(value, dict):
        for item in value.values():
            _collect_strings(item, parts)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _collect_strings(item, parts)


def _text_blob(value: Any) -> str:
    parts: list[str] = []
    _collect_strings(value, parts)
    return "\n".join(parts)


def _resolve_path(context: dict[str, Any], path: str) -> Any:
    current: Any = context
    for part in path.split("."):
        if isinstance(current, dict):
            if part not in current:
                return _MISSING
            current = current[part]
        elif isinstance(current, list):
            if not part.isdigit():
                return _MISSING
            index = int(part)
            if index < 0 or index >= len(current):
                return _MISSING
            current = current[index]
        else:
            return _MISSING
    return current


def _is_non_empty(value: Any) -> bool:
    if value is _MISSING or value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict, set)):
        return bool(value)
    return bool(value)


def _path_value(context: dict[str, Any], path: str) -> Any:
    if path == "$text":
        return _text_blob(context.get("output"))
    return _resolve_path(context, path)


def _evaluate_check(
    check: dict[str, Any],
    context: dict[str, Any],
    *,
    index: int,
) -> MetricResult:
    kind = str(check.get("type") or "")
    name = str(check.get("name") or kind or f"check_{index}")
    try:
        if kind == "equals":
            path = str(check["path"])
            wanted = check.get("value")
            actual = _resolve_path(context, path)
            found = actual is not _MISSING
            passed = found and actual == wanted
            detail = f"expected={wanted!r} got={actual!r}" if found else f"missing path {path!r}"
            return metric(name, passed=passed, score=1.0 if passed else 0.0, detail=detail)

        if kind == "last_equals":
            path = str(check["path"])
            wanted = check.get("value")
            actual = _resolve_path(context, path)
            if actual is _MISSING:
                return metric(
                    name,
                    passed=False,
                    score=0.0,
                    detail=f"missing path {path!r}",
                )
            if not isinstance(actual, list) or not actual:
                return metric(
                    name,
                    passed=False,
                    score=0.0,
                    detail=f"path {path!r} is not a non-empty list: {actual!r}",
                )
            passed = actual[-1] == wanted
            return metric(
                name,
                passed=passed,
                score=1.0 if passed else 0.0,
                detail=f"expected last={wanted!r} got={actual[-1]!r}",
            )

        if kind == "truthy":
            path = str(check["path"])
            actual = _resolve_path(context, path)
            passed = _is_non_empty(actual)
            detail = (
                f"missing path {path!r}"
                if actual is _MISSING
                else ("non-empty" if passed else f"empty value: {actual!r}")
            )
            return metric(name, passed=passed, score=1.0 if passed else 0.0, detail=detail)

        if kind == "min_length":
            path = str(check["path"])
            minimum = int(check["min"])
            actual = _resolve_path(context, path)
            if not isinstance(actual, str):
                return metric(
                    name,
                    passed=False,
                    score=0.0,
                    detail=f"path {path!r} is not a string: {actual!r}",
                )
            length = len(actual.strip())
            passed = length >= minimum
            return metric(
                name,
                passed=passed,
                score=1.0 if passed else 0.0,
                detail=f"length={length} min={minimum}",
            )

        if kind in {"array_length_equals", "array_length_min", "array_length_max"}:
            path = str(check["path"])
            actual = _resolve_path(context, path)
            if not isinstance(actual, list):
                return metric(
                    name,
                    passed=False,
                    score=0.0,
                    detail=f"path {path!r} is not a list: {actual!r}",
                )
            length = len(actual)
            if kind == "array_length_equals":
                wanted = int(check["value"])
                passed = length == wanted
                detail = f"expected={wanted} got={length}"
            elif kind == "array_length_min":
                minimum = int(check["min"])
                passed = length >= minimum
                detail = f"min={minimum} got={length}"
            else:
                maximum = int(check["max"])
                passed = length <= maximum
                detail = f"max={maximum} got={length}"
            return metric(name, passed=passed, score=1.0 if passed else 0.0, detail=detail)

        if kind == "max_value":
            path = str(check["path"])
            wanted = float(check["value"])
            actual = _resolve_path(context, path)
            if isinstance(actual, bool) or not isinstance(actual, (int, float)):
                return metric(
                    name,
                    passed=False,
                    score=0.0,
                    detail=f"path {path!r} is not a number: {actual!r}",
                )
            passed = float(actual) <= wanted
            detail = f"expected<={check['value']!r} got={actual!r}"
            return metric(name, passed=passed, score=1.0 if passed else 0.0, detail=detail)

        if kind == "contains_all":
            path = str(check.get("path") or "$text")
            values = [str(item) for item in check.get("values") or []]
            fold = bool(check.get("fold"))
            raw = _path_value(context, path)
            if raw is _MISSING:
                return metric(
                    name,
                    passed=False,
                    score=0.0,
                    detail=f"missing path {path!r}",
                )
            haystack = raw if isinstance(raw, str) else _text_blob(raw)
            haystack_folded = _fold(haystack) if fold else haystack.lower()
            found: list[str] = []
            missing: list[str] = []
            for value in values:
                needle = _fold(value) if fold else value.lower()
                if needle in haystack_folded:
                    found.append(value)
                else:
                    missing.append(value)
            passed = not missing
            score = len(found) / len(values) if values else 1.0
            detail = f"found={found}" + (f" missing={missing}" if missing else "")
            return metric(name, passed=passed, score=score, detail=detail)

        if kind == "not_contains":
            path = str(check.get("path") or "$text")
            values = [str(item) for item in check.get("values") or []]
            fold = bool(check.get("fold"))
            raw = _path_value(context, path)
            if raw is _MISSING:
                return metric(
                    name,
                    passed=False,
                    score=0.0,
                    detail=f"missing path {path!r}",
                )
            haystack = raw if isinstance(raw, str) else _text_blob(raw)
            haystack_folded = _fold(haystack) if fold else haystack.lower()
            present: list[str] = []
            absent: list[str] = []
            for value in values:
                needle = _fold(value) if fold else value.lower()
                if needle in haystack_folded:
                    present.append(value)
                else:
                    absent.append(value)
            passed = not present
            score = len(absent) / len(values) if values else 1.0
            detail = f"present={present}" if present else "none found"
            return metric(name, passed=passed, score=score, detail=detail)

        if kind == "non_empty":
            paths = [str(path) for path in check.get("paths") or []]
            any_of = [
                [str(path) for path in group]
                for group in (check.get("any_of") or [])
            ]
            missing: list[str] = []
            total = 0
            matched = 0
            for path in paths:
                total += 1
                if _is_non_empty(_resolve_path(context, path)):
                    matched += 1
                else:
                    missing.append(path)
            for group in any_of:
                total += 1
                if any(_is_non_empty(_resolve_path(context, path)) for path in group):
                    matched += 1
                else:
                    missing.append("any_of(" + ", ".join(group) + ")")
            passed = not missing and total > 0
            score = (matched / total) if total else 1.0
            detail = (
                f"{matched}/{total} sections"
                + (f", missing={missing}" if missing else "")
            )
            return metric(name, passed=passed, score=score, detail=detail)

        return metric(
            name,
            passed=False,
            score=0.0,
            detail=f"unsupported check type: {kind!r}",
        )
    except Exception as exc:  # malformed checks should fail a metric, not a run
        return metric(
            name,
            passed=False,
            score=0.0,
            detail=f"check error: {type(exc).__name__}: {exc}",
        )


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

    def __init__(self, task: Task, *, suite_name: str | None = None) -> None:
        self.task = task
        if suite_name:
            self.name = suite_name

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

        raw_checks = expected.get("checks") if isinstance(expected, dict) else None
        checks = [item for item in raw_checks if isinstance(item, dict)] if isinstance(raw_checks, list) else []

        if not text and error:
            if not checks:
                return metrics
            for index, check in enumerate(checks, start=1):
                name = str(check.get("name") or check.get("type") or f"check_{index}")
                metrics.append(
                    metric(name, passed=False, score=0.0, detail=str(error))
                )
            return metrics

        if not text and not error and not checks:
            return metrics

        folded = text.lower()
        must_mention = [
            str(term)
            for term in (expected.get("must_mention") or [])
            if str(term).strip()
        ]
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

        forbidden = [
            str(term)
            for term in (expected.get("must_not_mention") or [])
            if str(term).strip()
        ]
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

        context = {"output": trace.output, "metadata": trace.metadata or {}}
        for index, check in enumerate(checks, start=1):
            metrics.append(_evaluate_check(check, context, index=index))
        return metrics
