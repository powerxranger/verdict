"""Summaries and file reports for eval runs."""

from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

from verdict.metrics import result_passed
from verdict.schemas import RunResult
from verdict.splits import split_breakdown


def wilson_interval(passed: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Return the Wilson score interval for a binomial proportion."""
    if total <= 0:
        return 0.0, 0.0

    p = passed / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    margin = (
        z
        * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
        / denominator
    )

    return max(0.0, center - margin), min(1.0, center + margin)


def format_rate(passed: int, total: int) -> str:
    """Format a pass rate with a 95% Wilson interval."""
    if total <= 0:
        return "-"

    rate = passed / total
    low, high = wilson_interval(passed, total)
    return f"{rate:.1%} ({low:.0%}-{high:.0%})"


def summarize(results: list[RunResult]) -> dict[str, dict[str, float | int | None]]:
    """Aggregate pass rates and mean scores by metric name."""
    stats: dict[str, dict[str, float | int]] = defaultdict(
        lambda: {"passed": 0, "scored": 0, "total": 0, "score_sum": 0.0, "score_count": 0}
    )

    for result in results:
        for metric in result.metrics:
            entry = stats[metric.name]
            entry["total"] += 1

            if metric.passed is not None:
                entry["scored"] += 1
                entry["passed"] += int(metric.passed)

            if metric.score is not None:
                entry["score_count"] += 1
                entry["score_sum"] += metric.score

    summary: dict[str, dict[str, float | int | None]] = {}
    for name, entry in stats.items():
        summary[name] = {
            "pass_rate": entry["passed"] / entry["scored"] if entry["scored"] else None,
            "mean_score": entry["score_sum"] / entry["score_count"] if entry["score_count"] else None,
            "count": entry["total"],
        }

    return summary


def write_jsonl(results: list[RunResult], path: str | Path) -> Path:
    """Write one JSON object per run."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as handle:
        for result in results:
            handle.write(result.model_dump_json() + "\n")

    return path


def pass_hat_k(results: list[RunResult], k: int | None = None) -> dict[str, float | int] | None:
    """Compute pass^k: the fraction of tasks where all k trials passed.

    Returns None when there is no repeated-trial data.
    """
    grouped: dict[str, list[RunResult]] = defaultdict(list)
    for result in results:
        grouped[result.task_id].append(result)

    if not grouped or all(len(runs) <= 1 for runs in grouped.values()):
        return None

    effective_k = k or min(len(runs) for runs in grouped.values())
    if effective_k <= 1:
        return None

    tasks = len(grouped)
    passed = sum(
        1
        for runs in grouped.values()
        if len(runs) >= effective_k
        and all(result_passed(result) for result in runs[:effective_k])
    )

    return {
        "k": effective_k,
        "pass_hat_k": passed / tasks if tasks else 0.0,
        "tasks": tasks,
        "passed_tasks": passed,
    }


def _consistency_lines(results: list[RunResult]) -> list[str]:
    grouped: dict[str, list[RunResult]] = defaultdict(list)
    for result in results:
        grouped[result.task_id].append(result)

    if all(len(runs) <= 1 for runs in grouped.values()):
        return []

    lines = [
        "## Consistency by task",
        "",
        "| Task | Runs | Passed | Pass rate (95% CI) |",
        "|---|---:|---:|---:|",
    ]

    for task_id, runs in grouped.items():
        passed = sum(1 for result in runs if result_passed(result))
        lines.append(
            f"| `{task_id}` | {len(runs)} | {passed} | {format_rate(passed, len(runs))} |"
        )

    lines.append("")
    return lines


def _failed_tasks_lines(results: list[RunResult]) -> list[str]:
    rows: list[tuple[str, str]] = []

    for result in results:
        failed = [metric.name for metric in result.metrics if metric.passed is False]
        if failed:
            rows.append((result.task_id, ", ".join(f"`{name}`" for name in failed)))

    if not rows:
        return ["", "## Failures", "", "No failed tasks."]

    lines = ["", "## Failed tasks", "", "| Task | Failed metrics |", "|---|---|"]
    lines.extend(f"| `{task_id}` | {failed} |" for task_id, failed in rows)
    return lines


def _trajectory_lines(results: list[RunResult]) -> list[str]:
    runs = [result for result in results if result.trace.steps or result.trace.tool_calls]
    if not runs:
        return []

    lines = [
        "",
        "## Trajectories",
        "",
        "| Task | Steps | Tool calls | Errors |",
        "|---|---:|---:|---:|",
    ]

    for result in runs:
        steps = result.trace.steps
        tools = result.trace.tool_calls
        errors = sum(1 for step in steps if step.status == "error") + sum(
            1 for call in tools if call.status == "error"
        )
        lines.append(
            f"| `{result.task_id}` | {len(steps)} | {len(tools)} | {errors} |"
        )

    lines.append("")
    return lines


def _sort_key(value: str) -> tuple[int, float | str]:
    try:
        return (0, float(value))
    except ValueError:
        return (1, value)


def _breakdown_lines(results: list[RunResult], key: str) -> list[str]:
    groups: dict[str, dict[str, int]] = defaultdict(lambda: {"runs": 0, "passed": 0})

    for result in results:
        value = result.metadata.get(key)
        if value is None:
            continue

        group = groups[str(value)]
        group["runs"] += 1
        if result_passed(result):
            group["passed"] += 1

    if not groups:
        return []

    lines = [
        f"## Breakdown by {key}",
        "",
        f"| {key} | Runs | Passed | Pass rate (95% CI) |",
        "|---|---:|---:|---:|",
    ]

    for value, stats in sorted(groups.items(), key=lambda item: _sort_key(item[0])):
        lines.append(
            f"| {value} | {stats['runs']} | {stats['passed']} | "
            f"{format_rate(stats['passed'], stats['runs'])} |"
        )

    lines.append("")
    return lines


def write_markdown(results: list[RunResult], path: str | Path) -> Path:
    """Write a human-readable summary and per-task table."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    summary = summarize(results)
    lines: list[str] = ["# Verdict Run Report", ""]
    lines.append(f"- Runs: {len(results)}")

    if results:
        lines.append(f"- Suite: `{results[0].suite}`")
        lines.append(f"- Agent: `{results[0].agent}`")

    split_rows = split_breakdown(results)
    if split_rows:
        lines += [
            "",
            "## Eval split",
            "",
            "| Split | Runs | Passed | Pass rate (95% CI) |",
            "|---|---:|---:|---:|",
        ]
        for row in split_rows:
            label = "Held-out" if row["split"] == "held_out" else "Showcase"
            lines.append(
                f"| {label} | {row['runs']} | {row['passed']} | "
                f"{format_rate(row['passed'], row['runs'])} |"
            )

    lines += [
        "",
        "## Metrics",
        "",
        "| Metric | Pass rate (95% CI) | Mean score | Count |",
        "|---|---:|---:|---:|",
    ]

    for name, stats in sorted(summary.items()):
        if stats["pass_rate"] is None:
            pass_rate = "-"
        else:
            scored = sum(
                1
                for result in results
                for metric in result.metrics
                if metric.name == name and metric.passed is not None
            )
            passed = sum(
                1
                for result in results
                for metric in result.metrics
                if metric.name == name and metric.passed is True
            )
            pass_rate = format_rate(passed, scored)

        mean_score = "-" if stats["mean_score"] is None else f"{stats['mean_score']:.3f}"
        lines.append(f"| `{name}` | {pass_rate} | {mean_score} | {stats['count']} |")

    passk = pass_hat_k(results)
    if passk:
        lines += [
            "",
            f"## Pass^{passk['k']}",
            "",
            f"- **Pass^{passk['k']}:** {passk['pass_hat_k']:.1%}",
            f"- Tasks: {passk['tasks']} ({passk['passed_tasks']} passed all trials)",
        ]

    has_trials = any(result.metadata.get("trial") is not None for result in results)

    if has_trials and len(results) <= 30:
        lines += [
            "",
            "## Per-task results by trial",
            "",
            "| Task | Trial | Passed | Failed |",
            "|---|---:|---:|---:|",
        ]
        for result in results:
            passed = sum(1 for metric in result.metrics if metric.passed is True)
            failed = sum(1 for metric in result.metrics if metric.passed is False)
            trial = result.metadata.get("trial", "")
            lines.append(f"| `{result.task_id}` | {trial} | {passed} | {failed} |")
    elif len(results) > 20:
        lines += _failed_tasks_lines(results)
    else:
        lines += ["", "## Per-task results", "", "| Task | Passed | Failed |", "|---|---:|---:|"]
        for result in results:
            passed = sum(1 for metric in result.metrics if metric.passed is True)
            failed = sum(1 for metric in result.metrics if metric.passed is False)
            lines.append(f"| `{result.task_id}` | {passed} | {failed} |")

    for key in ("num_people", "num_days", "category"):
        lines += _breakdown_lines(results, key)

    lines += _consistency_lines(results)
    lines += _trajectory_lines(results)

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
