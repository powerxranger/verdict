"""Tests for declarative check validation and evaluation."""

from __future__ import annotations

import pytest

from verdict.schemas import Task, Trace
from verdict.suites.generic import GenericSuite, validate_declarative_checks


def _score(expected_checks: list[dict], output, *, metadata: dict | None = None):
    task = Task(
        id="t1",
        input={"message": "Do the thing"},
        expected={"checks": expected_checks},
    )
    trace = Trace(
        task_id=task.id,
        input=task.input,
        output=output,
        expected=task.expected,
        metadata=metadata or {},
    )
    suite = GenericSuite(task, suite_name="my-suite")
    assert suite.name == "my-suite"
    return {item.name: item for item in suite.score(task, trace)}


def test_validate_declarative_checks_accepts_supported_shapes() -> None:
    checks = [
        {"name": "a", "type": "equals", "path": "output.x", "value": 1},
        {"name": "b", "type": "last_equals", "path": "metadata.intents", "value": "new_trip"},
        {"name": "c", "type": "truthy", "path": "output.plan"},
        {"name": "d", "type": "min_length", "path": "output.answer", "min": 10},
        {"name": "e", "type": "array_length_equals", "path": "output.items", "value": 2},
        {"name": "f", "type": "array_length_min", "path": "output.items", "min": 1},
        {"name": "f2", "type": "array_length_max", "path": "output.items", "max": 5},
        {"name": "g", "type": "contains_all", "path": "$text", "values": ["Paris"], "fold": True},
        {"name": "g2", "type": "not_contains", "path": "output.items", "values": ["peanut"], "fold": True},
        {"name": "g3", "type": "max_value", "path": "output.time_minutes", "value": 10},
        {"name": "h", "type": "non_empty", "paths": ["output.a"], "any_of": [["output.b", "output.c"]]},
    ]
    assert validate_declarative_checks(checks) == checks


def test_validate_declarative_checks_rejects_bad_shapes() -> None:
    bad_cases = [
        "not-a-list",
        [123],
        [{"type": "nope"}],
        [{"name": "a", "type": "equals", "path": "output.x"}],
        [{"name": "a", "type": "min_length", "path": "output.x", "min": -1}],
        [{"name": "a", "type": "array_length_equals", "path": "output.x", "value": "2"}],
        [{"name": "a", "type": "array_length_max", "path": "output.x", "max": -1}],
        [{"name": "a", "type": "max_value", "path": "output.x", "value": "10"}],
        [{"name": "a", "type": "contains_all", "values": []}],
        [{"name": "a", "type": "not_contains", "values": []}],
        [{"name": "a", "type": "non_empty"}],
        [{"name": "a", "type": "equals", "path": "output.x", "value": 1, "name": ""}],
    ]
    for checks in bad_cases:
        with pytest.raises(ValueError):
            validate_declarative_checks(checks)


def test_declarative_checks_pass_on_expected_output() -> None:
    checks = [
        {"name": "response_type_ok", "type": "equals", "path": "output.response_type", "value": "plan"},
        {"name": "intent_type_ok", "type": "last_equals", "path": "metadata.intents", "value": "new_trip"},
        {"name": "plan_present", "type": "truthy", "path": "output.plan"},
        {"name": "answer_present", "type": "min_length", "path": "output.answer", "min": 10},
        {"name": "itinerary_day_count", "type": "array_length_equals", "path": "output.plan.days", "value": 2},
        {"name": "min_days", "type": "array_length_min", "path": "output.plan.days", "min": 1},
        {"name": "max_days", "type": "array_length_max", "path": "output.plan.days", "max": 2},
        {"name": "time_ok", "type": "max_value", "path": "output.time_minutes", "value": 10},
        {"name": "no_peanut", "type": "not_contains", "path": "output.ingredients", "values": ["peanut"], "fold": True},
        {
            "name": "destinations_covered",
            "type": "contains_all",
            "path": "$text",
            "values": ["Reykjavik", "Paris"],
            "fold": True,
        },
        {
            "name": "plan_sections_complete",
            "type": "non_empty",
            "paths": ["output.plan.overview", "output.plan.days"],
            "any_of": [["output.plan.flights", "output.plan.train"]],
        },
    ]
    output = {
        "response_type": "plan",
        "answer": "Two days in Reykjavík and Paris with a full plan.",
        "time_minutes": 8,
        "ingredients": ["rice", "beans"],
        "plan": {
            "overview": "Nordic and French cities",
            "days": [{"title": "Day 1"}, {"title": "Day 2"}],
            "train": {"summary": "Rail pass"},
        },
    }
    metrics = _score(checks, output, metadata={"intents": ["new_trip"]})

    assert set(metrics) == {
        "output_present",
        "response_type_ok",
        "intent_type_ok",
        "plan_present",
        "answer_present",
        "itinerary_day_count",
        "min_days",
        "max_days",
        "time_ok",
        "no_peanut",
        "destinations_covered",
        "plan_sections_complete",
    }
    assert all(item.passed for item in metrics.values())


def test_declarative_checks_report_failures_and_partial_scores() -> None:
    checks = [
        {"name": "response_type_ok", "type": "equals", "path": "output.response_type", "value": "plan"},
        {"name": "intent_type_ok", "type": "last_equals", "path": "metadata.intents", "value": "new_trip"},
        {"name": "plan_present", "type": "truthy", "path": "output.plan"},
        {"name": "answer_present", "type": "min_length", "path": "output.answer", "min": 40},
        {"name": "itinerary_day_count", "type": "array_length_equals", "path": "output.plan.days", "value": 3},
        {"name": "max_days", "type": "array_length_max", "path": "output.plan.days", "max": 0},
        {"name": "time_ok", "type": "max_value", "path": "output.time_minutes", "value": 5},
        {"name": "no_peanut", "type": "not_contains", "path": "output.ingredients", "values": ["peanut", "almond"], "fold": True},
        {
            "name": "destinations_covered",
            "type": "contains_all",
            "path": "$text",
            "values": ["Paris", "Lyon"],
            "fold": True,
        },
        {
            "name": "plan_sections_complete",
            "type": "non_empty",
            "paths": ["output.plan.overview"],
            "any_of": [["output.plan.flights", "output.plan.train"]],
        },
        {"name": "missing_path_check", "type": "equals", "path": "output.nope", "value": 1},
    ]
    output = {
        "response_type": "conversation",
        "answer": "Short answer.",
        "time_minutes": 12,
        "ingredients": ["peanut butter", "toast"],
        "plan": {"overview": "Something", "days": [{"title": "Day 1"}]},
    }
    metrics = _score(checks, output, metadata={"intents": ["off_topic"]})

    assert metrics["output_present"].passed is True
    assert metrics["response_type_ok"].passed is False
    assert metrics["intent_type_ok"].passed is False
    assert metrics["plan_present"].passed is True
    assert metrics["answer_present"].passed is False
    assert metrics["itinerary_day_count"].passed is False
    assert metrics["max_days"].passed is False
    assert metrics["time_ok"].passed is False
    assert metrics["no_peanut"].passed is False
    assert metrics["no_peanut"].score == pytest.approx(0.5)
    assert "peanut" in (metrics["no_peanut"].detail or "")
    assert metrics["destinations_covered"].passed is False
    assert metrics["destinations_covered"].score == 0.0
    assert "missing" in (metrics["destinations_covered"].detail or "")
    assert metrics["plan_sections_complete"].passed is False
    assert metrics["plan_sections_complete"].score == pytest.approx(0.5)
    assert metrics["missing_path_check"].passed is False


def test_declarative_checks_fail_with_agent_error() -> None:
    checks = [
        {"name": "a", "type": "equals", "path": "output.x", "value": 1},
        {"name": "b", "type": "truthy", "path": "output.y"},
    ]
    task = Task(id="t1", input={"message": "hi"}, expected={"checks": checks})
    trace = Trace(
        task_id=task.id,
        input=task.input,
        output=None,
        expected=task.expected,
        metadata={"error": "Agent stream ended without a complete event."},
    )
    metrics = {item.name: item for item in GenericSuite(task).score(task, trace)}
    assert set(metrics) == {"output_present", "a", "b"}
    assert all(item.passed is False for item in metrics.values())
    assert all("complete event" in (item.detail or "") for item in metrics.values())


def test_unknown_check_type_fails_metric_not_run() -> None:
    metrics = _score([{"name": "weird", "type": "unsupported", "path": "output.x"}], {"x": 1})
    assert metrics["weird"].passed is False
    assert "unsupported check type" in (metrics["weird"].detail or "")
