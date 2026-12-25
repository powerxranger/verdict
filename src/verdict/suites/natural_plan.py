"""Natural Plan adapter using the official dataset and metrics.

The official benchmark is available at:
https://github.com/google-deepmind/natural-plan

Verdict reads the official JSON files directly:

    data/natural_plan/meeting_planning.json
    data/natural_plan/calendar_scheduling.json

Use the meeting planning and calendar scheduling subsets to keep the public
benchmark non-travel.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Optional, Union

from verdict.benchmarks.natural_plan import (
    calendar_constraints_valid,
    calendar_matches,
    parse_text_plan,
    validate_meeting_plan,
)
from verdict.metrics import metric
from verdict.schemas import MetricResult, Task, Trace


class NaturalPlanSuite:
    """Score Natural Plan tasks with the official benchmark metrics."""

    name = "natural_plan"

    def __init__(
        self,
        data_dir: Optional[Union[str, Path]] = None,
        subset: str = "meeting",
        prompt_field: str = "prompt_5shot",
        stratify: bool = False,
    ) -> None:
        if subset not in {"meeting", "calendar"}:
            raise ValueError("subset must be 'meeting' or 'calendar'")

        self.subset = subset
        self.prompt_field = prompt_field
        self.stratify = stratify
        self.data_dir = Path(data_dir) if data_dir else Path("data/natural_plan")
        self.path = self.data_dir / (
            "meeting_planning.json" if subset == "meeting" else "calendar_scheduling.json"
        )

    def tasks(self, limit: int | None = None) -> list[Task]:
        if not self.path.exists():
            raise FileNotFoundError(
                f"Natural Plan data not found at {self.path}. "
                "Run `uv run python scripts/download_natural_plan.py` "
                "or see data/natural_plan/README.md."
            )

        data = json.loads(self.path.read_text(encoding="utf-8"))
        tasks: list[Task] = []

        for key, obj in data.items():
            if self.subset == "meeting":
                system_prompt = (
                    "You are solving a meeting planning benchmark. "
                    "Return only the final plan, starting with 'SOLUTION:'. "
                    "Use the exact step format shown in the examples."
                )
            else:
                system_prompt = (
                    "You are solving a calendar scheduling benchmark. "
                    "Return only the final answer in this exact format, "
                    "with no reasoning:\n"
                    "Here is the proposed time: Day, HH:MM - HH:MM"
                )

            tasks.append(
                Task(
                    id=f"{self.subset}-{key}",
                    input={
                        "prompt": obj[self.prompt_field],
                        "system_prompt": system_prompt,
                    },
                    expected={
                        "golden_plan": obj["golden_plan"],
                        "constraints": obj.get("constraints"),
                        "dist_matrix": obj.get("dist_matrix"),
                        "num_people": obj.get("num_people"),
                        "num_days": obj.get("num_days"),
                    },
                    metadata={
                        "subset": self.subset,
                        "num_people": obj.get("num_people"),
                        "num_days": obj.get("num_days"),
                    },
                )
            )

        return self._sample(tasks, limit)

    def _sample(self, tasks: list[Task], limit: int | None) -> list[Task]:
        if limit is None:
            return tasks

        if not self.stratify:
            return tasks[:limit]

        groups: dict[tuple[int, int], list[Task]] = defaultdict(list)
        for task in tasks:
            key = (
                int(task.metadata.get("num_people") or 0),
                int(task.metadata.get("num_days") or 0),
            )
            groups[key].append(task)

        keys = sorted(groups)
        sampled: list[Task] = []

        while len(sampled) < limit and any(groups.values()):
            for key in keys:
                if groups[key] and len(sampled) < limit:
                    sampled.append(groups[key].pop(0))

        return sampled

    def score(self, task: Task, trace: Trace) -> list[MetricResult]:
        expected = task.expected or {}
        output = trace.output if isinstance(trace.output, str) else json.dumps(trace.output)

        if self.subset == "meeting":
            constraints = expected["constraints"]
            dist_matrix = expected["dist_matrix"]
            golden_plan = expected["golden_plan"]

            golden_score = validate_meeting_plan(golden_plan, constraints, dist_matrix)
            score = validate_meeting_plan(parse_text_plan(output), constraints, dist_matrix)
            passed = score == golden_score
            recall = score / golden_score if golden_score else 0.0
            gap = golden_score - score

            return [
                metric(
                    "meeting_accuracy",
                    passed=passed,
                    score=1.0 if passed else 0.0,
                    detail=f"valid_meetings={score} golden_meetings={golden_score}",
                ),
                metric(
                    "valid_meetings",
                    score=float(score),
                    detail=f"golden_meetings={golden_score}",
                ),
                metric(
                    "meeting_recall",
                    score=recall,
                    detail=f"{score}/{golden_score} valid meetings scheduled",
                ),
                metric(
                    "meeting_gap",
                    score=float(gap),
                    detail=f"missed {gap} meeting(s) versus the golden plan",
                ),
            ]

        golden = expected["golden_plan"]
        passed = calendar_matches(output, golden)
        valid, validity_detail = calendar_constraints_valid(output, task.input["prompt"])

        return [
            metric(
                "calendar_accuracy",
                passed=passed,
                score=1.0 if passed else 0.0,
                detail=f"expected={golden!r} got={output!r}",
            ),
            metric(
                "calendar_constraints_valid",
                passed=valid,
                score=1.0 if valid else 0.0,
                detail=validity_detail,
            ),
        ]
