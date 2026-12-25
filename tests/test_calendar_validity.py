"""Tests for calendar constraint validation."""

from __future__ import annotations

from verdict.benchmarks.natural_plan import (
    calendar_constraints_valid,
    parse_allowed_days,
    parse_busy_intervals,
    parse_duration_hours,
    parse_work_hours,
)

PROMPT = """You are an expert at scheduling meetings.

TASK: You need to schedule a meeting for Michelle, Steven and Jerry for one hour between the work hours of 9:00 to 17:00 on Monday.

Here are the existing schedules for everyone during the day:
Michelle has meetings on Monday during 11:00 to 12:00;
Steven has blocked their calendar on Monday during 9:00 to 9:30, 11:30 to 12:00, 13:30 to 14:00, 15:30 to 16:00;
Jerry has blocked their calendar on Monday during 9:00 to 9:30, 10:00 to 11:00, 11:30 to 12:30, 13:00 to 14:30, 15:30 to 16:00, 16:30 to 17:00;

Find a time that works for everyone's schedule and constraints.
"""


def test_parse_work_hours_and_duration() -> None:
    assert parse_work_hours(PROMPT) == (9.0, 17.0)
    assert parse_duration_hours(PROMPT) == 1.0
    assert parse_duration_hours("... for half an hour ...") == 0.5
    assert parse_duration_hours("... for 30 minutes ...") == 0.5


def test_parse_allowed_days() -> None:
    assert parse_allowed_days(PROMPT) == ["Monday"]


def test_parse_busy_intervals() -> None:
    schedule = parse_busy_intervals(PROMPT)

    assert set(schedule) == {"Michelle", "Steven", "Jerry"}
    assert schedule["Michelle"]["Monday"] == [(11.0, 12.0)]
    assert schedule["Jerry"]["Monday"][0] == (9.0, 9.5)


def test_valid_slot() -> None:
    valid, detail = calendar_constraints_valid(
        "Here is the proposed time: Monday, 14:30 - 15:30",
        PROMPT,
    )

    assert valid, detail


def test_slot_overlapping_busy_interval_is_invalid() -> None:
    valid, detail = calendar_constraints_valid(
        "Here is the proposed time: Monday, 13:30 - 14:30",
        PROMPT,
    )

    assert not valid
    assert "overlaps" in detail


def test_wrong_duration_is_invalid() -> None:
    valid, detail = calendar_constraints_valid(
        "Here is the proposed time: Monday, 14:30 - 15:00",
        PROMPT,
    )

    assert not valid
    assert "slot length" in detail


def test_outside_work_hours_is_invalid() -> None:
    valid, detail = calendar_constraints_valid(
        "Here is the proposed time: Monday, 17:00 - 18:00",
        PROMPT,
    )

    assert not valid
    assert "outside work hours" in detail


def test_wrong_day_is_invalid() -> None:
    valid, detail = calendar_constraints_valid(
        "Here is the proposed time: Tuesday, 14:30 - 15:30",
        PROMPT,
    )

    assert not valid
    assert "allowed days" in detail


def test_free_calendar_has_no_busy_intervals() -> None:
    prompt = """TASK: You need to schedule a meeting for Alex and Sam for half an hour between the work hours of 9:00 to 17:00 on Monday.

Here are the existing schedules for everyone during the day:
Alex's calendar is wide open the entire day.
Sam is free the entire day.

Find a time that works for everyone's schedule and constraints.
"""

    schedule = parse_busy_intervals(prompt)
    assert schedule == {"Alex": {}, "Sam": {}}

    valid, detail = calendar_constraints_valid("Monday, 9:00 - 9:30", prompt)
    assert valid, detail


def test_duration_ignores_few_shot_examples() -> None:
    prompt = """You are an expert at scheduling meetings.

TASK: You need to schedule a meeting for Ada and Ben for one hour on Monday.
SOLUTION: Here is the proposed time: Monday, 10:00 - 11:00

TASK: You need to schedule a meeting for Cal and Dee for half an hour on Monday.
Here are the existing schedules for everyone during the day:
Cal is free the entire day.
Dee is free the entire day.
SOLUTION:
"""

    assert parse_duration_hours(prompt) == 0.5


def test_multi_day_busy_intervals() -> None:
    prompt = """TASK: You need to schedule a meeting for Bruce and Jessica for half an hour between the work hours of 9:00 to 17:00 on either Monday or Tuesday.

Here are the existing schedules for everyone during the days:
Bruce has blocked their calendar on Monday during 9:30 to 10:00, Tuesday during 12:00 to 12:30;
Jessica has meetings on Monday during 9:00 to 17:00, Tuesday during 9:30 to 12:30;

Find a time that works for everyone's schedule and constraints.
"""

    schedule = parse_busy_intervals(prompt)

    assert schedule["Bruce"]["Monday"] == [(9.5, 10.0)]
    assert schedule["Bruce"]["Tuesday"] == [(12.0, 12.5)]
    assert "Monday" in parse_allowed_days(prompt)
    assert "Tuesday" in parse_allowed_days(prompt)

    valid, detail = calendar_constraints_valid("Tuesday, 12:30 - 13:00", prompt)
    assert valid, detail
