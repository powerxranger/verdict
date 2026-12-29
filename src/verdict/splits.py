"""Held-out vs public-sample split helpers.

Some suites (currently Roamly) showcase a few tasks on the product landing
page. Those tasks are marked ``metadata.public_sample = true`` so reports and
comparisons can show the held-out headline separately from showcase prompts.
"""

from __future__ import annotations

from typing import Any

from verdict.metrics import result_passed
from verdict.schemas import RunResult

HELD_OUT = "held_out"
SHOWCASE = "showcase"


def is_public_sample(metadata: dict[str, Any] | None) -> bool:
    return bool((metadata or {}).get("public_sample"))


def split_label(metadata: dict[str, Any] | None) -> str:
    return SHOWCASE if is_public_sample(metadata) else HELD_OUT


def split_results(results: list[RunResult]) -> dict[str, list[RunResult]]:
    groups: dict[str, list[RunResult]] = {HELD_OUT: [], SHOWCASE: []}
    for result in results:
        groups[split_label(result.metadata)].append(result)
    return groups


def split_breakdown(results: list[RunResult]) -> list[dict[str, Any]]:
    """Per-split run/pass stats, or [] when the split is not meaningful.

    Returns rows for Roamly runs (even a single held-out task) and for any
    result set that explicitly carries ``public_sample`` metadata.
    """
    if not results:
        return []
    has_split_metadata = any("public_sample" in (result.metadata or {}) for result in results)
    if not has_split_metadata and results[0].suite != "roamly":
        return []

    groups = split_results(results)
    rows: list[dict[str, Any]] = []
    for label in (HELD_OUT, SHOWCASE):
        subset = groups[label]
        passed = sum(1 for result in subset if result_passed(result))
        rows.append(
            {
                "split": label,
                "runs": len(subset),
                "passed": passed,
                "pass_rate": passed / len(subset) if subset else None,
            }
        )
    return rows
