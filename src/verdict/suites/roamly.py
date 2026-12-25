"""Roamly AI travel-planning suite with deterministic checks.

Tasks live in ``data/roamly/tasks.json``. Each task is a natural-language travel
request plus the expectations Verdict checks on Roamly's structured response:

- response type (``plan`` for trip requests, ``conversation`` for off-topic or
  advice questions)
- answer present and non-trivial
- structured plan present with all core sections
- itinerary day count matches the requested trip length
- requested destinations appear in the plan
"""

from __future__ import annotations

import json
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

    def __init__(self, data_path: Optional[Union[str, Path]] = None) -> None:
        self.data_path = Path(data_path) if data_path else DEFAULT_TASKS_PATH

    def tasks(self, limit: int | None = None) -> list[Task]:
        if not self.data_path.exists():
            raise FileNotFoundError(
                f"Roamly suite tasks not found at {self.data_path}."
            )

        payload = json.loads(self.data_path.read_text(encoding="utf-8"))
        entries = payload["tasks"] if isinstance(payload, dict) else payload
        tasks = [
            Task(
                id=entry["id"],
                input={"message": entry["message"]},
                expected=entry.get("expected", {}),
                metadata=entry.get("metadata", {}),
            )
            for entry in entries
        ]
        return tasks[:limit] if limit is not None else tasks

    def score(self, task: Task, trace: Trace) -> list[MetricResult]:
        expected = task.expected or {}
        expected_type = str(expected.get("response_type", "plan"))
        result = trace.output if isinstance(trace.output, dict) else None

        if result is None:
            detail = str(
                (trace.metadata or {}).get("error")
                or f"no result payload (output={type(trace.output).__name__})"
            )
            failed = [
                metric("response_type_ok", passed=False, score=0.0, detail=detail),
                metric("answer_present", passed=False, score=0.0, detail=detail),
            ]
            if expected_type == "plan":
                failed += [
                    metric("plan_present", passed=False, score=0.0, detail=detail),
                    metric(
                        "itinerary_day_count", passed=False, score=0.0, detail=detail
                    ),
                    metric(
                        "destinations_covered", passed=False, score=0.0, detail=detail
                    ),
                    metric(
                        "plan_sections_complete",
                        passed=False,
                        score=0.0,
                        detail=detail,
                    ),
                ]
            return failed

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
        return metrics
