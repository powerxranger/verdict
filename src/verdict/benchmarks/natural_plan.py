"""Natural Plan metrics adapted from the official evaluation scripts.

Source: https://github.com/google-deepmind/natural-plan
License: Apache License 2.0. See the upstream repository for the original
evaluation code and dataset license.

The upstream meeting metric counts how many valid meetings a plan schedules and
compares that count with the golden plan. The calendar metric parses a proposed
time range and compares it with the golden solution.
"""

from __future__ import annotations

import datetime
import re
from typing import Any, Sequence


def _time(time_str: str) -> datetime.datetime:
    return datetime.datetime.strptime(time_str.strip(), "%I:%M%p")


def parse_text_plan(plan: str) -> list[str]:
    """Split a model response into plan steps, dropping the SOLUTION prefix."""
    prefix = "SOLUTION:"
    if prefix in plan:
        plan = plan[plan.find(prefix) + len(prefix) :].strip()

    return [step.strip() for step in plan.split(".") if step.strip()]


def process_constraints(
    constraints: Sequence[Sequence[Any]],
) -> dict[str, dict[str, Any]]:
    """Convert person constraints into a lookup keyed by person name."""
    processed: dict[str, dict[str, Any]] = {}

    for name, location, times, meeting_time in constraints:
        start_raw, end_raw = (part.strip() for part in times.split("to"))
        processed[name] = {
            "location": location,
            "start_time": _time(start_raw),
            "end_time": _time(end_raw),
            "meeting_time": int(meeting_time),
        }

    return processed


def validate_meeting_plan(
    plan: Sequence[str],
    constraints: Sequence[Sequence[Any]],
    dist_matrix: dict[str, dict[str, int]],
) -> int:
    """Return the number of valid meetings in a plan.

    This mirrors the upstream ``validator_from_text``: travel time is added,
    waiting cannot move backwards, a person cannot be met twice, and a meeting
    is valid only at the right location and within the person's availability.
    """
    start_location, initial_time = constraints[0]
    processed = process_constraints(constraints[1:])
    met: set[str] = set()
    score = 0
    current_location = start_location
    current_time = _time(initial_time)

    for step in plan:
        try:
            if step.startswith("You start"):
                continue

            if step.startswith("You travel"):
                destination = step.split("travel to ", 1)[1].split(" in", 1)[0].strip()
                current_time += datetime.timedelta(
                    minutes=dist_matrix[current_location][destination]
                )
                current_location = destination
                continue

            if step.startswith("You wait"):
                raw_end = step.split("wait until ", 1)[1].split(".", 1)[0].strip()
                end_time = _time(raw_end)
                if end_time <= current_time:
                    break
                current_time = end_time
                continue

            if step.startswith("You meet"):
                person = step.split("meet ", 1)[1].split(" for", 1)[0].strip()

                if person in met:
                    break

                met.add(person)
                new_time = current_time + datetime.timedelta(
                    minutes=processed[person]["meeting_time"]
                )

                if (
                    current_location == processed[person]["location"]
                    and current_time >= processed[person]["start_time"]
                    and new_time <= processed[person]["end_time"]
                ):
                    score += 1
                    current_time = new_time
                else:
                    break

                continue

            break

        except (KeyError, ValueError, IndexError):
            break

    return score


_TIME_RANGE_RE = re.compile(r"[A-Za-z]+, [0-9]+:[0-9]+[ \t]*-[ \t]*[0-9]+:[0-9]+")


def _hour_to_num(hour_str: str) -> float:
    hour, minute = hour_str.split(":")
    return float(hour) + (0.5 if minute == "30" else 0.0)


def parse_calendar_response(
    response: str,
    *,
    strict: bool = False,
) -> tuple[str, float, float]:
    """Parse a proposed time range like ``Monday, 14:30 - 15:30``.

    The official parser takes the first hyphenated match. Modern models often
    add reasoning and use en dashes, so the default mode normalizes dashes and
    takes the last match (usually the final proposed time). Pass
    ``strict=True`` to mirror the official parser.
    """
    normalized = response.replace("–", "-").replace("—", "-")
    matches = _TIME_RANGE_RE.findall(normalized)

    if not matches:
        return "", -1.0, -1.0

    time_str = matches[0] if strict else matches[-1]
    day, hour_str = (part.strip() for part in time_str.split(","))
    start_raw, end_raw = (part.strip() for part in hour_str.split("-"))

    return day, _hour_to_num(start_raw), _hour_to_num(end_raw)


def calendar_matches(response: str, golden: str, *, strict: bool = False) -> bool:
    """Return True when the proposed day and time range match the golden plan."""
    return parse_calendar_response(response, strict=strict) == parse_calendar_response(
        golden, strict=strict
    )


# ---------------------------------------------------------------------------
# Calendar constraint validation
# ---------------------------------------------------------------------------

_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
_TIME = r"([0-9]{1,2}:[0-9]{2})"
_INTERVAL_RE = re.compile(rf"{_TIME}\s*to\s*{_TIME}")
_PERSON_RE = re.compile(
    r"^([A-Z][A-Za-z'\-]*(?:\s+[A-Z][A-Za-z'\-]*)*)"
    r"(?:'s calendar is| is free| is busy| has meetings| has blocked)"
)
_WORK_HOURS_RE = re.compile(r"work hours of\s*([0-9]{1,2}:[0-9]{2})\s*to\s*([0-9]{1,2}:[0-9]{2})")
_DURATION_RE = re.compile(
    r"for\s+(one|two|three|half an|an|a|[0-9]+(?:\.[0-9]+)?)\s*(hour|hours|minutes?|min)",
    re.IGNORECASE,
)
_WORD_NUMBERS = {
    "one": 1.0,
    "two": 2.0,
    "three": 3.0,
    "an": 1.0,
    "a": 1.0,
    "half an": 0.5,
}


def _to_hours(time_str: str) -> float:
    hour, minute = (int(part) for part in time_str.split(":"))
    return hour + minute / 60.0


def _final_task(prompt: str) -> str:
    """Return the final task in a prompt, ignoring few-shot examples."""
    if "TASK:" in prompt:
        return prompt.split("TASK:")[-1]
    return prompt


def parse_work_hours(prompt: str) -> tuple[float, float]:
    """Return the allowed work window for the final task."""
    match = _WORK_HOURS_RE.search(_final_task(prompt))
    if not match:
        return 9.0, 17.0
    return _to_hours(match.group(1)), _to_hours(match.group(2))


def parse_duration_hours(prompt: str) -> float:
    """Return the requested meeting duration in hours."""
    match = _DURATION_RE.search(_final_task(prompt))
    if not match:
        return 1.0

    amount, unit = match.group(1).lower(), match.group(2).lower()
    value = _WORD_NUMBERS.get(amount)
    if value is None:
        value = float(amount)

    if unit.startswith("min"):
        return value / 60.0
    return value


def parse_allowed_days(prompt: str) -> list[str]:
    """Return the days mentioned in the final task's task line."""
    task = _final_task(prompt)
    task_line = next(
        (line for line in task.splitlines() if "schedule a meeting" in line.lower()),
        task,
    )
    return [day for day in _DAYS if day in task_line]


def parse_busy_intervals(prompt: str) -> dict[str, dict[str, list[tuple[float, float]]]]:
    """Parse each person's busy intervals from the final task."""
    task = _final_task(prompt)
    people: dict[str, dict[str, list[tuple[float, float]]]] = {}

    for line in task.splitlines():
        line = line.strip()
        if not line:
            continue

        match = _PERSON_RE.match(line)
        if not match:
            continue

        person = match.group(1)
        people.setdefault(person, {})

        # A calendar that is wide open or free has no busy intervals.
        if "calendar is" in line or "is free" in line:
            continue

        # Split on day names so multi-day schedules are attributed correctly.
        parts = re.split(r"(Monday|Tuesday|Wednesday|Thursday|Friday)", line)
        for index in range(1, len(parts) - 1, 2):
            day = parts[index]
            segment = parts[index + 1]
            intervals = [
                (_to_hours(start), _to_hours(end))
                for start, end in _INTERVAL_RE.findall(segment)
            ]
            people[person].setdefault(day, []).extend(intervals)

    return people


def calendar_constraints_valid(response: str, prompt: str) -> tuple[bool, str]:
    """Check whether a proposed time satisfies hard scheduling constraints.

    This is deliberately separate from the benchmark's exact-match metric: a
    valid but different time is not a benchmark match, but it is not a broken
    schedule either.

    Hard constraints checked:
    - day is one of the allowed days
    - start and end fall inside the work window
    - the duration matches the requested duration
    - the slot does not overlap any participant's busy interval
    """
    day, start, end = parse_calendar_response(response)
    if start < 0 or end < 0:
        return False, "could not parse a proposed time"

    allowed_days = parse_allowed_days(prompt)
    if allowed_days and day not in allowed_days:
        return False, f"day {day!r} is not in allowed days {allowed_days}"

    work_start, work_end = parse_work_hours(prompt)
    if start < work_start or end > work_end:
        return False, f"slot {start}-{end} is outside work hours {work_start}-{work_end}"

    duration = parse_duration_hours(prompt)
    if abs((end - start) - duration) > 1e-6:
        return False, f"slot length {end - start}h does not match requested {duration}h"

    for person, schedule in parse_busy_intervals(prompt).items():
        for busy_start, busy_end in schedule.get(day, []):
            if start < busy_end and end > busy_start:
                return False, f"slot overlaps {person}'s busy interval {busy_start}-{busy_end}"

    return True, "slot satisfies hard constraints"

