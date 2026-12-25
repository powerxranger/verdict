"""Small deterministic metric helpers."""

from __future__ import annotations

from typing import Any

from verdict.schemas import MetricResult, RunResult


def metric(
    name: str,
    *,
    passed: bool | None = None,
    score: float | None = None,
    detail: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> MetricResult:
    """Build a MetricResult without repeating keyword arguments."""
    return MetricResult(
        name=name,
        passed=passed,
        score=score,
        detail=detail,
        metadata=metadata or {},
    )


def exact_match(output: Any, expected: Any) -> bool:
    """Return True when output and expected are identical."""
    return output == expected


def contains_all(text: str, terms: list[str], case_insensitive: bool = True) -> bool:
    """Return True when every term appears in text."""
    haystack = text.lower() if case_insensitive else text
    return all(
        (term.lower() if case_insensitive else term) in haystack
        for term in terms
    )


def numeric_within(value: float, target: float, tolerance: float) -> bool:
    """Return True when value is within tolerance of target."""
    return abs(value - target) <= tolerance


def result_passed(result: RunResult) -> bool:
    """Return True when every scored metric on a run passed."""
    passed_metrics = [metric for metric in result.metrics if metric.passed is not None]
    return bool(passed_metrics) and all(metric.passed for metric in passed_metrics)
