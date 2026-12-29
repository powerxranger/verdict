"""Compare two eval runs and detect regressions."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from verdict.metrics import result_passed
from verdict.report import format_rate
from verdict.schemas import RunResult
from verdict.splits import split_breakdown


class MetricDelta(BaseModel):
    """Aggregate metric change between two runs."""

    name: str
    baseline_passed: int | None = None
    baseline_scored: int | None = None
    candidate_passed: int | None = None
    candidate_scored: int | None = None
    pass_rate_delta: float | None = None
    baseline_mean_score: float | None = None
    candidate_mean_score: float | None = None
    mean_score_delta: float | None = None
    baseline_count: int = 0
    candidate_count: int = 0


class TaskChange(BaseModel):
    """Per-task change between two runs."""

    task_id: str
    change: Literal["regression", "improvement", "unchanged", "added", "removed"]
    baseline_passed: int = 0
    baseline_runs: int = 0
    candidate_passed: int = 0
    candidate_runs: int = 0
    baseline_failed_metrics: list[str] = Field(default_factory=list)
    candidate_failed_metrics: list[str] = Field(default_factory=list)


class CostLatency(BaseModel):
    """Cost and latency changes between two runs."""

    baseline_mean_latency_ms: float | None = None
    candidate_mean_latency_ms: float | None = None
    latency_delta_ms: float | None = None
    baseline_mean_cost_usd: float | None = None
    candidate_mean_cost_usd: float | None = None
    cost_delta_usd: float | None = None
    baseline_total_cost_usd: float | None = None
    candidate_total_cost_usd: float | None = None


class SplitDelta(BaseModel):
    """Pass rate comparison for a held-out/showcase split."""

    split: str
    baseline_runs: int = 0
    baseline_passed: int = 0
    baseline_pass_rate: float | None = None
    candidate_runs: int = 0
    candidate_passed: int = 0
    candidate_pass_rate: float | None = None
    pass_rate_delta: float | None = None


class CompareReport(BaseModel):
    """Full comparison report."""

    baseline: str
    candidate: str
    baseline_runs: int
    candidate_runs: int
    metric_deltas: list[MetricDelta]
    task_changes: list[TaskChange]
    split_deltas: list[SplitDelta] = Field(default_factory=list)
    regressions: int
    improvements: int
    unchanged: int
    added: int
    removed: int
    cost_latency: CostLatency
    generated_at: str


def load_results(path: str | Path) -> list[RunResult]:
    """Load a JSONL run file produced by `verdict run`."""
    path = Path(path)
    return [
        RunResult.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _metric_stats(results: list[RunResult]) -> dict[str, dict[str, float | int | None]]:
    stats: dict[str, dict[str, float | int]] = defaultdict(
        lambda: {
            "passed": 0,
            "scored": 0,
            "score_sum": 0.0,
            "score_count": 0,
            "count": 0,
        }
    )

    for result in results:
        for metric in result.metrics:
            entry = stats[metric.name]
            entry["count"] += 1

            if metric.passed is not None:
                entry["scored"] += 1
                entry["passed"] += int(metric.passed)

            if metric.score is not None:
                entry["score_count"] += 1
                entry["score_sum"] += metric.score

    output: dict[str, dict[str, float | int | None]] = {}
    for name, entry in stats.items():
        output[name] = {
            "passed": entry["passed"],
            "scored": entry["scored"],
            "pass_rate": entry["passed"] / entry["scored"] if entry["scored"] else None,
            "mean_score": (
                entry["score_sum"] / entry["score_count"]
                if entry["score_count"]
                else None
            ),
            "count": entry["count"],
        }

    return output


def _task_stats(results: list[RunResult]) -> dict[str, dict[str, object]]:
    grouped: dict[str, list[RunResult]] = defaultdict(list)
    for result in results:
        grouped[result.task_id].append(result)

    stats: dict[str, dict[str, object]] = {}
    for task_id, runs in grouped.items():
        passed = sum(1 for result in runs if result_passed(result))
        failed_metrics = sorted(
            {
                metric.name
                for result in runs
                for metric in result.metrics
                if metric.passed is False
            }
        )
        stats[task_id] = {
            "runs": len(runs),
            "passed": passed,
            "rate": passed / len(runs),
            "failed_metrics": failed_metrics,
        }

    return stats


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def compare_runs(
    baseline: list[RunResult],
    candidate: list[RunResult],
    *,
    baseline_label: str = "baseline",
    candidate_label: str = "candidate",
) -> CompareReport:
    """Compare two lists of run results and classify task-level changes."""
    baseline_metrics = _metric_stats(baseline)
    candidate_metrics = _metric_stats(candidate)
    baseline_tasks = _task_stats(baseline)
    candidate_tasks = _task_stats(candidate)

    metric_deltas: list[MetricDelta] = []
    for name in sorted(set(baseline_metrics) | set(candidate_metrics)):
        base = baseline_metrics.get(name, {})
        cand = candidate_metrics.get(name, {})

        base_rate = base.get("pass_rate")
        cand_rate = cand.get("pass_rate")
        base_score = base.get("mean_score")
        cand_score = cand.get("mean_score")

        metric_deltas.append(
            MetricDelta(
                name=name,
                baseline_passed=base.get("passed"),
                baseline_scored=base.get("scored"),
                candidate_passed=cand.get("passed"),
                candidate_scored=cand.get("scored"),
                pass_rate_delta=(
                    cand_rate - base_rate
                    if cand_rate is not None and base_rate is not None
                    else None
                ),
                baseline_mean_score=base_score,
                candidate_mean_score=cand_score,
                mean_score_delta=(
                    cand_score - base_score
                    if cand_score is not None and base_score is not None
                    else None
                ),
                baseline_count=base.get("count", 0),
                candidate_count=cand.get("count", 0),
            )
        )

    task_changes: list[TaskChange] = []
    for task_id in sorted(set(baseline_tasks) | set(candidate_tasks)):
        base = baseline_tasks.get(task_id)
        cand = candidate_tasks.get(task_id)

        if base is None:
            task_changes.append(
                TaskChange(
                    task_id=task_id,
                    change="added",
                    candidate_passed=int(cand["passed"]),
                    candidate_runs=int(cand["runs"]),
                    candidate_failed_metrics=list(cand["failed_metrics"]),
                )
            )
            continue

        if cand is None:
            task_changes.append(
                TaskChange(
                    task_id=task_id,
                    change="removed",
                    baseline_passed=int(base["passed"]),
                    baseline_runs=int(base["runs"]),
                    baseline_failed_metrics=list(base["failed_metrics"]),
                )
            )
            continue

        base_rate = float(base["rate"])
        cand_rate = float(cand["rate"])

        if cand_rate < base_rate:
            change = "regression"
        elif cand_rate > base_rate:
            change = "improvement"
        else:
            change = "unchanged"

        task_changes.append(
            TaskChange(
                task_id=task_id,
                change=change,
                baseline_passed=int(base["passed"]),
                baseline_runs=int(base["runs"]),
                candidate_passed=int(cand["passed"]),
                candidate_runs=int(cand["runs"]),
                baseline_failed_metrics=list(base["failed_metrics"]),
                candidate_failed_metrics=list(cand["failed_metrics"]),
            )
        )

    counts = defaultdict(int)
    for change in task_changes:
        counts[change.change] += 1

    baseline_latency = [
        float(result.trace.latency_ms)
        for result in baseline
        if result.trace.latency_ms is not None
    ]
    candidate_latency = [
        float(result.trace.latency_ms)
        for result in candidate
        if result.trace.latency_ms is not None
    ]
    baseline_cost = [
        float(result.trace.cost_usd)
        for result in baseline
        if result.trace.cost_usd is not None
    ]
    candidate_cost = [
        float(result.trace.cost_usd)
        for result in candidate
        if result.trace.cost_usd is not None
    ]

    base_mean_latency = _mean(baseline_latency)
    cand_mean_latency = _mean(candidate_latency)
    base_mean_cost = _mean(baseline_cost)
    cand_mean_cost = _mean(candidate_cost)

    base_splits = {row["split"]: row for row in split_breakdown(baseline)}
    cand_splits = {row["split"]: row for row in split_breakdown(candidate)}
    split_deltas: list[SplitDelta] = []
    for label in ("held_out", "showcase"):
        if label not in base_splits and label not in cand_splits:
            continue
        base_row = base_splits.get(label, {})
        cand_row = cand_splits.get(label, {})
        base_rate = base_row.get("pass_rate")
        cand_rate = cand_row.get("pass_rate")
        split_deltas.append(
            SplitDelta(
                split=label,
                baseline_runs=int(base_row.get("runs", 0)),
                baseline_passed=int(base_row.get("passed", 0)),
                baseline_pass_rate=base_rate,
                candidate_runs=int(cand_row.get("runs", 0)),
                candidate_passed=int(cand_row.get("passed", 0)),
                candidate_pass_rate=cand_rate,
                pass_rate_delta=(
                    cand_rate - base_rate
                    if cand_rate is not None and base_rate is not None
                    else None
                ),
            )
        )

    return CompareReport(
        baseline=baseline_label,
        candidate=candidate_label,
        baseline_runs=len(baseline),
        candidate_runs=len(candidate),
        metric_deltas=metric_deltas,
        task_changes=task_changes,
        split_deltas=split_deltas,
        regressions=counts["regression"],
        improvements=counts["improvement"],
        unchanged=counts["unchanged"],
        added=counts["added"],
        removed=counts["removed"],
        cost_latency=CostLatency(
            baseline_mean_latency_ms=base_mean_latency,
            candidate_mean_latency_ms=cand_mean_latency,
            latency_delta_ms=(
                cand_mean_latency - base_mean_latency
                if cand_mean_latency is not None and base_mean_latency is not None
                else None
            ),
            baseline_mean_cost_usd=base_mean_cost,
            candidate_mean_cost_usd=cand_mean_cost,
            cost_delta_usd=(
                cand_mean_cost - base_mean_cost
                if cand_mean_cost is not None and base_mean_cost is not None
                else None
            ),
            baseline_total_cost_usd=sum(baseline_cost) if baseline_cost else None,
            candidate_total_cost_usd=sum(candidate_cost) if candidate_cost else None,
        ),
        generated_at=datetime.now(timezone.utc).isoformat(),
    )


def _format_rate_fields(passed: int | None, scored: int | None) -> str:
    if passed is None or scored is None:
        return "-"
    return format_rate(passed, scored)


def _format_pp(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value * 100:+.1f} pp"


def _format_value(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:.1f}"


def _format_score(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:.3f}"


def _format_score_delta(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:+.3f}"


def _format_delta(value: float | None, suffix: str = "") -> str:
    if value is None:
        return "-"
    return f"{value:+.1f}{suffix}"


def _format_usd(value: float | None, *, signed: bool = False) -> str:
    """Format USD amounts without collapsing sub-cent LLM costs to 0.0."""
    if value is None:
        return "-"
    sign = "+" if signed and value > 0 else ""
    magnitude = abs(value)
    if magnitude == 0:
        return f"{sign}0" if signed else "0"
    decimals = 6 if magnitude < 0.01 else 4
    return f"{sign}{value:.{decimals}f}"


def _task_rate(change: TaskChange, side: str) -> str:
    passed = getattr(change, f"{side}_passed")
    runs = getattr(change, f"{side}_runs")
    return format_rate(passed, runs) if runs else "-"


def write_compare_markdown(report: CompareReport, path: str | Path) -> Path:
    """Write a human-readable comparison report."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        "# Verdict Compare",
        "",
        f"- Baseline: `{report.baseline}` ({report.baseline_runs} runs)",
        f"- Candidate: `{report.candidate}` ({report.candidate_runs} runs)",
        f"- Regressions: **{report.regressions}**",
        f"- Improvements: **{report.improvements}**",
        f"- Unchanged: {report.unchanged}",
        f"- Added: {report.added}",
        f"- Removed: {report.removed}",
        "",
        "## Metric deltas",
        "",
        "| Metric | Baseline pass | Candidate pass | Delta pass | Baseline score | Candidate score | Delta score |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]

    for delta in report.metric_deltas:
        lines.append(
            f"| `{delta.name}` | "
            f"{_format_rate_fields(delta.baseline_passed, delta.baseline_scored)} | "
            f"{_format_rate_fields(delta.candidate_passed, delta.candidate_scored)} | "
            f"{_format_pp(delta.pass_rate_delta)} | "
            f"{_format_score(delta.baseline_mean_score)} | "
            f"{_format_score(delta.candidate_mean_score)} | "
            f"{_format_score_delta(delta.mean_score_delta)} |"
        )

    if report.split_deltas:
        lines += [
            "",
            "## Eval split",
            "",
            "| Split | Baseline | Candidate | Delta |",
            "|---|---:|---:|---:|",
        ]
        for split in report.split_deltas:
            label = "Held-out" if split.split == "held_out" else "Showcase"
            lines.append(
                f"| {label} | "
                f"{_format_rate_fields(split.baseline_passed, split.baseline_runs)} | "
                f"{_format_rate_fields(split.candidate_passed, split.candidate_runs)} | "
                f"{_format_pp(split.pass_rate_delta)} |"
            )

    def _task_table(title: str, changes: list[TaskChange]) -> list[str]:
        if not changes:
            return ["", f"## {title}", "", "None."]

        rows = [
            "",
            f"## {title}",
            "",
            "| Task | Baseline | Candidate | New failed metrics |",
            "|---|---:|---:|---|",
        ]
        for change in changes:
            failed = ", ".join(f"`{name}`" for name in change.candidate_failed_metrics)
            rows.append(
                f"| `{change.task_id}` | {_task_rate(change, 'baseline')} | "
                f"{_task_rate(change, 'candidate')} | {failed or '-'} |"
            )
        return rows

    lines += _task_table(
        "Regressions",
        [change for change in report.task_changes if change.change == "regression"],
    )
    lines += _task_table(
        "Improvements",
        [change for change in report.task_changes if change.change == "improvement"],
    )

    added = [change for change in report.task_changes if change.change == "added"]
    removed = [change for change in report.task_changes if change.change == "removed"]
    if added or removed:
        lines += ["", "## Added / removed tasks", ""]
        lines += [f"- Added: `{change.task_id}`" for change in added]
        lines += [f"- Removed: `{change.task_id}`" for change in removed]

    cost = report.cost_latency
    lines += [
        "",
        "## Cost and latency",
        "",
        "| Metric | Baseline | Candidate | Delta |",
        "|---|---:|---:|---:|",
        f"| Mean latency (ms) | {_format_value(cost.baseline_mean_latency_ms)} | "
        f"{_format_value(cost.candidate_mean_latency_ms)} | "
        f"{_format_delta(cost.latency_delta_ms)} |",
        f"| Mean cost (USD) | {_format_usd(cost.baseline_mean_cost_usd)} | "
        f"{_format_usd(cost.candidate_mean_cost_usd)} | "
        f"{_format_usd(cost.cost_delta_usd, signed=True)} |",
        f"| Total cost (USD) | {_format_usd(cost.baseline_total_cost_usd)} | "
        f"{_format_usd(cost.candidate_total_cost_usd)} | - |",
    ]

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
