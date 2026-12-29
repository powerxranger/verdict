"""Human calibration for LLM-judge scores.

Human labels are a JSON file mapping task ids to an overall 1-5 score, for
example::

    {"task-1": 4, "task-2": 3, "task-3": 5}

(The file may also be a list of ``{"task_id": ..., "score": ...}`` objects.)
The calibration report compares those labels with the judge's headline overall
score: mean absolute error, exact and within-one agreement, Spearman rank
correlation, and quadratic weighted kappa (ratings rounded to integers).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from verdict.schemas import RunResult


def _coerce_score(value: Any) -> float:
    if isinstance(value, dict):
        value = value.get("score", value.get("overall"))
    score = float(value)
    if not 1.0 <= score <= 5.0:
        raise ValueError(f"human label must be between 1 and 5, got {value!r}")
    return score


def load_labels(path: str | Path) -> dict[str, float]:
    """Load human 1-5 scores keyed by task id."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    labels: dict[str, float] = {}

    if isinstance(data, dict):
        items = data.get("labels") if isinstance(data.get("labels"), (dict, list)) else data
        if isinstance(items, dict):
            for task_id, value in items.items():
                if str(task_id).startswith("_"):
                    continue  # allow "_comment" style metadata keys
                labels[str(task_id)] = _coerce_score(value)
            return labels
        data = items

    if isinstance(data, list):
        for entry in data:
            if not isinstance(entry, dict) or "task_id" not in entry:
                raise ValueError("each label entry needs a 'task_id'")
            labels[str(entry["task_id"])] = _coerce_score(entry)
        return labels

    raise ValueError("labels file must be a mapping or a list of {task_id, score}")


def judge_overall(result: RunResult) -> float | None:
    """Return the judge's raw 1-5 overall score, or None when not judged."""
    for metric_result in result.metrics:
        metadata = metric_result.metadata or {}
        if metadata.get("overall_5") is not None:
            return float(metadata["overall_5"])
    for metric_result in result.metrics:
        if metric_result.name != "plan_quality":
            continue
        if metric_result.score is not None:
            return float(metric_result.score) * 5.0
    return None


def mean_absolute_error(human: list[float], judge: list[float]) -> float | None:
    if not human:
        return None
    return sum(abs(a - b) for a, b in zip(human, judge)) / len(human)


def exact_agreement(human: list[float], judge: list[float]) -> float | None:
    if not human:
        return None
    return sum(1 for a, b in zip(human, judge) if abs(a - b) < 1e-9) / len(human)


def within_one_agreement(human: list[float], judge: list[float]) -> float | None:
    if not human:
        return None
    return sum(1 for a, b in zip(human, judge) if abs(a - b) <= 1.0) / len(human)


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda index: values[index])
    ranks = [0.0] * len(values)
    index = 0
    while index < len(order):
        end = index
        while end + 1 < len(order) and values[order[end + 1]] == values[order[index]]:
            end += 1
        average_rank = (index + end) / 2.0 + 1.0
        for position in range(index, end + 1):
            ranks[order[position]] = average_rank
        index = end + 1
    return ranks


def spearman_rank(human: list[float], judge: list[float]) -> float | None:
    """Spearman rank correlation with average ranks for ties."""
    if len(human) < 2 or len(human) != len(judge):
        return None
    rank_h = _ranks(human)
    rank_j = _ranks(judge)
    mean_h = sum(rank_h) / len(rank_h)
    mean_j = sum(rank_j) / len(rank_j)
    numerator = sum((a - mean_h) * (b - mean_j) for a, b in zip(rank_h, rank_j))
    denom_h = sum((a - mean_h) ** 2 for a in rank_h) ** 0.5
    denom_j = sum((b - mean_j) ** 2 for b in rank_j) ** 0.5
    if denom_h == 0 or denom_j == 0:
        return None
    return numerator / (denom_h * denom_j)


def quadratic_weighted_kappa(
    human: list[float],
    judge: list[float],
    *,
    min_rating: int = 1,
    max_rating: int = 5,
) -> float | None:
    """Quadratic weighted kappa after rounding ratings to integers."""
    if len(human) < 2 or len(human) != len(judge):
        return None
    size = max_rating - min_rating + 1
    observed = [[0] * size for _ in range(size)]
    for human_value, judge_value in zip(human, judge):
        h_index = min(max(int(round(human_value)) - min_rating, 0), size - 1)
        j_index = min(max(int(round(judge_value)) - min_rating, 0), size - 1)
        observed[h_index][j_index] += 1

    total = len(human)
    hist_human = [sum(row) for row in observed]
    hist_judge = [sum(observed[i][j] for i in range(size)) for j in range(size)]

    numerator = 0.0
    denominator = 0.0
    for i in range(size):
        for j in range(size):
            weight = ((i - j) ** 2) / ((size - 1) ** 2)
            numerator += weight * observed[i][j]
            denominator += weight * (hist_human[i] * hist_judge[j]) / total

    if denominator == 0:
        return 1.0 if numerator == 0 else None
    return 1.0 - numerator / denominator


def build_calibration(
    labels: dict[str, float], results: list[RunResult]
) -> dict[str, Any]:
    """Pair human labels with judge scores and compute agreement statistics."""
    rows: list[dict[str, Any]] = []
    unjudged: list[str] = []
    missing_predictions = [
        task_id for task_id in labels if all(r.task_id != task_id for r in results)
    ]

    for result in results:
        if result.task_id not in labels:
            continue
        judge = judge_overall(result)
        if judge is None:
            unjudged.append(result.task_id)
            continue
        human = labels[result.task_id]
        rows.append(
            {
                "task_id": result.task_id,
                "human": human,
                "judge": round(judge, 4),
                "judge_rounded": int(round(judge)),
                "abs_error": round(abs(human - judge), 4),
            }
        )

    human_scores = [row["human"] for row in rows]
    judge_scores = [row["judge"] for row in rows]

    def _round(value: float | None, places: int = 4) -> float | None:
        return None if value is None else round(value, places)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "n": len(rows),
        "missing_labels": [
            result.task_id
            for result in results
            if result.task_id not in labels
        ],
        "missing_predictions": missing_predictions,
        "unjudged": unjudged,
        "metrics": {
            "mae": _round(mean_absolute_error(human_scores, judge_scores)),
            "exact_agreement": _round(exact_agreement(human_scores, judge_scores)),
            "within_one_agreement": _round(
                within_one_agreement(human_scores, judge_scores)
            ),
            "spearman": _round(spearman_rank(human_scores, judge_scores)),
            "quadratic_weighted_kappa": _round(
                quadratic_weighted_kappa(human_scores, judge_scores)
            ),
        },
        "rows": rows,
    }


def _fmt_pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.1%}"


def _fmt_num(value: float | None, places: int = 3) -> str:
    return "-" if value is None else f"{value:.{places}f}"


def format_calibration_markdown(report: dict[str, Any]) -> str:
    metrics = report["metrics"]
    lines = [
        "# Verdict Judge Calibration",
        "",
        f"- Paired items: **{report['n']}**",
        f"- Mean absolute error: **{_fmt_num(metrics['mae'], 2)}** (1-5 scale)",
        f"- Exact agreement: {_fmt_pct(metrics['exact_agreement'])}",
        f"- Within 1 point: {_fmt_pct(metrics['within_one_agreement'])}",
        f"- Spearman rank correlation: {_fmt_num(metrics['spearman'])}",
        f"- Quadratic weighted kappa (rounded): {_fmt_num(metrics['quadratic_weighted_kappa'])}",
        "",
        "## Per-task scores",
        "",
        "| Task | Human | Judge | Rounded | Abs error |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in report["rows"]:
        lines.append(
            f"| `{row['task_id']}` | {row['human']:.0f} | {row['judge']:.2f} | "
            f"{row['judge_rounded']} | {row['abs_error']:.2f} |"
        )

    if report["n"] == 0:
        lines += ["", "_No paired human/judge scores found._"]

    notes: list[str] = []
    if report["missing_labels"]:
        notes.append(
            "Unlabeled tasks: " + ", ".join(f"`{item}`" for item in report["missing_labels"])
        )
    if report["missing_predictions"]:
        notes.append(
            "Labels without a prediction: "
            + ", ".join(f"`{item}`" for item in report["missing_predictions"])
        )
    if report["unjudged"]:
        notes.append(
            "Tasks without a judge score: " + ", ".join(f"`{item}`" for item in report["unjudged"])
        )
    if notes:
        lines += ["", "## Notes", ""] + [f"- {note}" for note in notes]

    return "\n".join(lines) + "\n"
