"""Roamly AI travel-planning suite with deterministic checks.

Tasks live in ``data/roamly/tasks.json``. Each task is a natural-language travel
request plus the expectations Verdict checks on Roamly's structured response:

- response type (``plan`` for trip requests, ``conversation`` for off-topic,
  advice, or clarification turns)
- multi-turn response type sequences (for example conversation then plan after
  Roamly asks for a missing origin or duration)
- answer present and non-trivial
- structured plan present with all core sections
- itinerary day count matches the requested trip length
- requested destinations appear in the plan
- requested key points (for example a follow-up edit) appear in the result
- router intent (``intent_type`` or a multi-turn ``turn_intents`` sequence)
  matches the expected intent, for example ``infeasible`` or
  ``edit_itinerary``

Tasks may define ``message`` for single-turn runs or ``turns`` for multi-turn
runs that stay on one Roamly thread.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Optional, Union

from verdict.metrics import metric
from verdict.schemas import MetricResult, Task, Trace

DEFAULT_TASKS_PATH = Path("data/roamly/tasks.json")


def _fold(text: str) -> str:
    """Lowercase and strip accents so Reykjavik matches Reykjavík."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


def _fold_place(text: Any) -> str:
    """Normalize a city/location string for return-logistics comparisons."""
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    ascii_text = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_text.lower()).split())


def _stay_matches_city(hotel: dict[str, Any], city: str) -> bool:
    target = _fold_place(city)
    if not target:
        return False
    for key in ("city", "location"):
        folded = _fold_place(hotel.get(key))
        if folded and (target in folded or folded in target):
            return True
    return False


def _return_logistics_metric(plan: dict[str, Any]) -> MetricResult:
    """Check that multi-city stays end at the flight-home city when it is a base.

    Not applicable (passes) when flights did not report a return city, when the
    stays are single-city, or when the return city is the first base (round-trip
    hub) or not one of the hotel bases.
    """
    flights = plan.get("flights") if isinstance(plan.get("flights"), dict) else {}
    return_city = str(flights.get("return_city") or "").strip()
    hotels = plan.get("hotels") if isinstance(plan.get("hotels"), list) else []
    stays = [
        hotel
        for hotel in hotels
        if isinstance(hotel, dict) and hotel.get("nights")
    ]
    if not return_city:
        return metric(
            "final_night_at_return_city",
            passed=True,
            score=1.0,
            detail="n/a: flights did not report a return city",
        )
    if len(stays) < 2:
        return metric(
            "final_night_at_return_city",
            passed=True,
            score=1.0,
            detail=f"n/a: single-city stays (return city {return_city!r})",
        )
    final_stay = stays[-1]
    final_city = str(final_stay.get("city") or final_stay.get("location") or "unknown")
    if _stay_matches_city(final_stay, return_city):
        passed = True
        detail = f"return_city={return_city!r} final_stay={final_city!r}"
    elif _stay_matches_city(stays[0], return_city):
        passed = True
        detail = (
            f"round-trip hub {return_city!r}; final stay {final_city!r} allowed"
        )
    elif not any(_stay_matches_city(hotel, return_city) for hotel in stays):
        passed = True
        detail = (
            f"return_city={return_city!r} is not a hotel base; "
            f"final stay {final_city!r} allowed"
        )
    else:
        passed = False
        detail = f"return_city={return_city!r} but final stay is {final_city!r}"
    return metric(
        "final_night_at_return_city",
        passed=passed,
        score=1.0 if passed else 0.0,
        detail=detail,
    )


def _combined_text(result: dict[str, Any]) -> str:
    """All user-visible plan text, lowercased and accent-folded."""
    pieces: list[str] = []
    for key in ("answer", "destination", "itinerary"):
        value = result.get(key)
        if isinstance(value, str):
            pieces.append(value)

    plan = result.get("plan")
    if isinstance(plan, dict):
        for key in (
            "destination_title",
            "overview_summary",
            "duration_label",
            "estimated_budget",
        ):
            value = plan.get(key)
            if isinstance(value, str):
                pieces.append(value)
        for day in plan.get("itinerary_days") or []:
            if not isinstance(day, dict):
                continue
            for key in ("title", "morning", "afternoon", "evening"):
                value = day.get(key)
                if isinstance(value, str):
                    pieces.append(value)
            for highlight in day.get("highlights") or []:
                pieces.append(str(highlight))

    return _fold("\n".join(pieces))


def _key_points_text(result: dict[str, Any]) -> str:
    """User-visible text used for ``must_mention`` checks.

    Includes transit and hotel sections in addition to :func:`_combined_text`
    so follow-up edits that change a stay or transport mode can be verified
    from the structured plan as well as the answer prose.
    """
    pieces = [_combined_text(result)]
    plan = result.get("plan")
    if isinstance(plan, dict):
        flights = plan.get("flights") if isinstance(plan.get("flights"), dict) else {}
        for key in (
            "summary",
            "mode_recommendation",
            "train_option",
            "road_option",
            "season_tips",
        ):
            value = flights.get(key)
            if isinstance(value, str):
                pieces.append(value)
        for hotel in plan.get("hotels") or []:
            if not isinstance(hotel, dict):
                continue
            for key in ("name", "tier", "city", "location", "description"):
                value = hotel.get(key)
                if isinstance(value, str):
                    pieces.append(value)
        for key in ("recommendations", "followup_suggestions"):
            for item in plan.get(key) or []:
                if isinstance(item, str):
                    pieces.append(item)
    return _fold("\n".join(pieces))


def _router_intents(trace: Trace) -> list[str]:
    """Router intents in turn order, taken from completed router steps."""
    intents: list[str] = []
    for step in trace.steps:
        if step.name != "router":
            continue
        intent = (step.metadata or {}).get("intent_type")
        if isinstance(intent, str) and intent:
            intents.append(intent)
    return intents


def _plan_sections(plan: dict[str, Any]) -> dict[str, bool]:
    flights = plan.get("flights") if isinstance(plan.get("flights"), dict) else {}
    transit_present = bool(
        flights.get("summary")
        or flights.get("train_option")
        or flights.get("road_option")
        or flights.get("airlines")
        or flights.get("duration")
        or flights.get("mode_recommendation")
    )
    weather = plan.get("weather") if isinstance(plan.get("weather"), dict) else {}
    weather_present = bool(
        weather.get("forecast_summary")
        or weather.get("current_conditions")
        or weather.get("packing_list")
    )
    return {
        "overview_summary": bool(str(plan.get("overview_summary") or "").strip()),
        "estimated_budget": bool(str(plan.get("estimated_budget") or "").strip()),
        "itinerary_days": bool(plan.get("itinerary_days")),
        "hotels": bool(plan.get("hotels")),
        "transit": transit_present,
        "weather": weather_present,
        "recommendations": bool(plan.get("recommendations")),
        "followup_suggestions": bool(plan.get("followup_suggestions")),
    }


class RoamlySuite:
    """Score Roamly AI travel-planning runs with deterministic checks."""

    name = "roamly"

    def __init__(
        self,
        data_path: Optional[Union[str, Path]] = None,
        *,
        task_ids: Optional[list[str]] = None,
        only_failed_ids: Optional[set[str]] = None,
        tier: Optional[str] = None,
    ) -> None:
        self.data_path = Path(data_path) if data_path else DEFAULT_TASKS_PATH
        self.task_ids = list(task_ids) if task_ids else None
        self.only_failed_ids = (
            set(only_failed_ids) if only_failed_ids is not None else None
        )
        self.tier = tier

    def tasks(self, limit: int | None = None) -> list[Task]:
        if not self.data_path.exists():
            raise FileNotFoundError(
                f"Roamly suite tasks not found at {self.data_path}."
            )

        payload = json.loads(self.data_path.read_text(encoding="utf-8"))
        raw_entries = payload["tasks"] if isinstance(payload, dict) else payload
        entries = list(raw_entries)

        if self.tier:
            tiers = payload.get("tiers", {}) if isinstance(payload, dict) else {}
            allowed = set(tiers.get(self.tier, []))
            if not allowed:
                available = ", ".join(sorted(tiers)) or "none"
                raise ValueError(
                    f"Unknown roamly tier '{self.tier}' (available: {available})."
                )
            entries = [entry for entry in entries if entry["id"] in allowed]

        if self.task_ids:
            known_ids = {entry["id"] for entry in raw_entries}
            unknown = [
                task_id for task_id in self.task_ids if task_id not in known_ids
            ]
            if unknown:
                raise ValueError(
                    "Unknown roamly task id(s): " + ", ".join(unknown)
                )
            wanted = set(self.task_ids)
            entries = [entry for entry in entries if entry["id"] in wanted]

        if self.only_failed_ids is not None:
            entries = [
                entry for entry in entries if entry["id"] in self.only_failed_ids
            ]

        tasks: list[Task] = []
        for entry in entries:
            turns = entry.get("turns")
            if isinstance(turns, list) and turns:
                input_data: dict[str, Any] = {
                    "message": turns[0],
                    "turns": [str(item) for item in turns],
                }
            else:
                input_data = {"message": entry["message"]}
            tasks.append(
                Task(
                    id=entry["id"],
                    input=input_data,
                    expected=entry.get("expected", {}),
                    metadata=entry.get("metadata", {}),
                )
            )
        return tasks[:limit] if limit is not None else tasks

    def score(self, task: Task, trace: Trace) -> list[MetricResult]:
        expected = task.expected or {}
        expected_type = str(expected.get("response_type", "plan"))
        result = trace.output if isinstance(trace.output, dict) else None
        expected_turns = expected.get("turn_response_types")
        expected_intent = expected.get("intent_type")
        expected_turn_intents = expected.get("turn_intents")
        must_mention = [str(item) for item in (expected.get("must_mention") or [])]

        if result is None:
            detail = str(
                (trace.metadata or {}).get("error")
                or f"no result payload (output={type(trace.output).__name__})"
            )
            names = ["response_type_ok", "answer_present"]
            if expected_intent:
                names.append("intent_type_ok")
            if expected_turn_intents:
                names.append("turn_intents_ok")
            if expected_turns:
                names.append("turn_sequence_ok")
            if must_mention:
                names.append("key_points_covered")
            if expected_type == "plan":
                names += [
                    "plan_present",
                    "itinerary_day_count",
                    "destinations_covered",
                    "plan_sections_complete",
                    "final_night_at_return_city",
                ]
            return [
                metric(name, passed=False, score=0.0, detail=detail) for name in names
            ]

        metrics: list[MetricResult] = []
        got_type = result.get("response_type")
        metrics.append(
            metric(
                "response_type_ok",
                passed=got_type == expected_type,
                score=1.0 if got_type == expected_type else 0.0,
                detail=f"expected={expected_type!r} got={got_type!r}",
            )
        )

        router_intents = _router_intents(trace)
        if expected_intent:
            got_intent = router_intents[-1] if router_intents else None
            metrics.append(
                metric(
                    "intent_type_ok",
                    passed=got_intent == expected_intent,
                    score=1.0 if got_intent == expected_intent else 0.0,
                    detail=f"expected={expected_intent!r} got={got_intent!r}",
                )
            )

        if expected_turn_intents:
            wanted_intents = [str(item) for item in expected_turn_intents]
            intents_match = router_intents == wanted_intents
            metrics.append(
                metric(
                    "turn_intents_ok",
                    passed=intents_match,
                    score=1.0 if intents_match else 0.0,
                    detail=f"expected={wanted_intents} got={router_intents}",
                )
            )

        if expected_turns:
            got_turns = list((trace.metadata or {}).get("response_types") or [])
            turns_match = got_turns == list(expected_turns)
            metrics.append(
                metric(
                    "turn_sequence_ok",
                    passed=turns_match,
                    score=1.0 if turns_match else 0.0,
                    detail=f"expected={list(expected_turns)} got={got_turns}",
                )
            )

        answer = result.get("answer")
        answer_text = answer.strip() if isinstance(answer, str) else ""
        has_answer = len(answer_text) >= 40
        metrics.append(
            metric(
                "answer_present",
                passed=has_answer,
                score=1.0 if has_answer else 0.0,
                detail=f"answer_chars={len(answer_text)}",
            )
        )

        if must_mention:
            haystack = _key_points_text(result)
            found = [term for term in must_mention if _fold(term) in haystack]
            missing = [term for term in must_mention if term not in found]
            metrics.append(
                metric(
                    "key_points_covered",
                    passed=not missing,
                    score=len(found) / len(must_mention),
                    detail=(
                        f"found={found}"
                        + (f" missing={missing}" if missing else "")
                    ),
                )
            )

        if expected_type != "plan":
            return metrics

        plan = result.get("plan") if isinstance(result.get("plan"), dict) else None
        if not plan:
            return metrics + [
                metric(
                    "plan_present",
                    passed=False,
                    score=0.0,
                    detail="plan is missing or not an object",
                ),
                metric(
                    "itinerary_day_count",
                    passed=False,
                    score=0.0,
                    detail="missing plan",
                ),
                metric(
                    "destinations_covered",
                    passed=False,
                    score=0.0,
                    detail="missing plan",
                ),
                metric(
                    "plan_sections_complete",
                    passed=False,
                    score=0.0,
                    detail="missing plan",
                ),
                metric(
                    "final_night_at_return_city",
                    passed=False,
                    score=0.0,
                    detail="missing plan",
                ),
            ]

        metrics.append(
            metric(
                "plan_present",
                passed=True,
                score=1.0,
                detail="structured plan returned",
            )
        )

        days = plan.get("itinerary_days") if isinstance(plan.get("itinerary_days"), list) else []
        actual_days = len(days)
        expected_days = expected.get("days")
        if expected_days:
            expected_count = int(expected_days)
            day_score = min(actual_days, expected_count) / max(
                actual_days, expected_count, 1
            )
            metrics.append(
                metric(
                    "itinerary_day_count",
                    passed=actual_days == expected_count,
                    score=day_score,
                    detail=f"expected={expected_count} got={actual_days}",
                )
            )
        else:
            metrics.append(
                metric(
                    "itinerary_day_count",
                    passed=actual_days > 0,
                    score=1.0 if actual_days > 0 else 0.0,
                    detail=f"got={actual_days} days",
                )
            )

        destinations = [str(item) for item in (expected.get("destinations") or [])]
        if destinations:
            haystack = _combined_text(result)
            found = [name for name in destinations if _fold(name) in haystack]
            metrics.append(
                metric(
                    "destinations_covered",
                    passed=len(found) == len(destinations),
                    score=len(found) / len(destinations),
                    detail=f"found={found} expected={destinations}",
                )
            )
        else:
            metrics.append(
                metric(
                    "destinations_covered",
                    passed=True,
                    score=1.0,
                    detail="no destinations expected",
                )
            )

        sections = _plan_sections(plan)
        present = sum(1 for ok in sections.values() if ok)
        missing = [name for name, ok in sections.items() if not ok]
        metrics.append(
            metric(
                "plan_sections_complete",
                passed=not missing,
                score=present / len(sections),
                detail=(
                    f"{present}/{len(sections)} sections"
                    + (f", missing={missing}" if missing else "")
                ),
            )
        )
        metrics.append(_return_logistics_metric(plan))
        return metrics
