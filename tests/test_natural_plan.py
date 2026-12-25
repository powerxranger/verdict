"""Tests for the Natural Plan adapter and official-style metrics."""

from __future__ import annotations

import json
from pathlib import Path

from verdict.benchmarks.natural_plan import (
    calendar_matches,
    parse_calendar_response,
    parse_text_plan,
    validate_meeting_plan,
)
from verdict.schemas import Trace
from verdict.suites.natural_plan import NaturalPlanSuite

FIXTURES = Path(__file__).parent / "fixtures"


def _meeting_fixture() -> dict:
    return json.loads((FIXTURES / "meeting_planning.json").read_text(encoding="utf-8"))


def _calendar_fixture() -> dict:
    return json.loads((FIXTURES / "calendar_scheduling.json").read_text(encoding="utf-8"))


def test_meeting_golden_plan_scores_full() -> None:
    obj = next(iter(_meeting_fixture().values()))

    score = validate_meeting_plan(
        obj["golden_plan"],
        obj["constraints"],
        obj["dist_matrix"],
    )

    assert score == 1


def test_meeting_invalid_plan_scores_zero() -> None:
    obj = next(iter(_meeting_fixture().values()))

    score = validate_meeting_plan(
        ["You meet Stephanie for 120 minutes from 10:30AM to 12:30PM."],
        obj["constraints"],
        obj["dist_matrix"],
    )

    assert score == 0


def test_parse_text_plan_drops_solution_prefix() -> None:
    steps = parse_text_plan(
        "SOLUTION:You start at Marina District at 9:00AM. "
        "You travel to Mission District in 20 minutes and arrive at 9:20AM."
    )

    assert steps == [
        "You start at Marina District at 9:00AM",
        "You travel to Mission District in 20 minutes and arrive at 9:20AM",
    ]


def test_calendar_parser() -> None:
    assert parse_calendar_response(
        "SOLUTION: Here is the proposed time: Monday, 14:30 - 15:30"
    ) == ("Monday", 14.5, 15.5)
    assert calendar_matches(
        "Monday, 14:30 - 15:30",
        "Here is the proposed time: Monday, 14:30 - 15:30",
    )


def test_calendar_parser_handles_en_dash_and_verbose_output() -> None:
    response = (
        "Let's check Monday, 9:00 - 10:00 first. "
        "After reasoning, the final proposal is Monday, 14:30 – 15:30."
    )

    assert parse_calendar_response(response) == ("Monday", 14.5, 15.5)
    assert calendar_matches(response, "Monday, 14:30 - 15:30")


def test_calendar_parser_strict_uses_first_match() -> None:
    response = "Monday, 9:00 - 10:00 then Monday, 14:30 - 15:30"

    assert parse_calendar_response(response, strict=True) == ("Monday", 9.0, 10.0)
    assert parse_calendar_response(response) == ("Monday", 14.5, 15.5)


def test_meeting_suite_scores_golden_trace() -> None:
    suite = NaturalPlanSuite(
        data_dir=FIXTURES,
        subset="meeting",
        prompt_field="prompt_0shot",
    )
    task = suite.tasks(limit=1)[0]
    golden = task.expected["golden_plan"]
    trace = Trace(
        task_id=task.id,
        input=task.input,
        output="SOLUTION:" + " ".join(golden),
    )

    metrics = suite.score(task, trace)
    by_name = {metric.name: metric for metric in metrics}

    assert by_name["meeting_accuracy"].passed is True
    assert by_name["valid_meetings"].score == 1.0
    assert by_name["meeting_recall"].score == 1.0
    assert by_name["meeting_gap"].score == 0.0


def test_meeting_suite_partial_credit() -> None:
    suite = NaturalPlanSuite(
        data_dir=FIXTURES,
        subset="meeting",
        prompt_field="prompt_0shot",
    )
    task = suite.tasks(limit=1)[0]
    trace = Trace(
        task_id=task.id,
        input=task.input,
        output="SOLUTION:You start at Marina District at 9:00AM.",
    )

    metrics = suite.score(task, trace)
    by_name = {metric.name: metric for metric in metrics}

    assert by_name["meeting_accuracy"].passed is False
    assert by_name["valid_meetings"].score == 0.0
    assert by_name["meeting_recall"].score == 0.0
    assert by_name["meeting_gap"].score == 1.0


def test_calendar_suite_scores_golden_trace() -> None:
    suite = NaturalPlanSuite(
        data_dir=FIXTURES,
        subset="calendar",
        prompt_field="prompt_0shot",
    )
    task = suite.tasks(limit=1)[0]
    golden = task.expected["golden_plan"]
    trace = Trace(
        task_id=task.id,
        input=task.input,
        output=golden,
    )

    metrics = suite.score(task, trace)

    assert metrics[0].name == "calendar_accuracy"
    assert metrics[0].passed is True
