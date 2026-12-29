"""Tests for the LLM-as-judge module and human calibration."""

from __future__ import annotations

import asyncio
import json

import pytest
from pathlib import Path

from typer.testing import CliRunner

from verdict.calibration import (
    build_calibration,
    exact_agreement,
    format_calibration_markdown,
    judge_overall,
    load_labels,
    mean_absolute_error,
    quadratic_weighted_kappa,
    spearman_rank,
    within_one_agreement,
)
from verdict.cli import app
from verdict.judge import (
    RUBRIC,
    SYSTEM_PROMPT,
    PlanJudge,
    RubricJudge,
    _task_message,
    build_judge_payload,
    judge_results,
    parse_judge_response,
    parse_judge_response_for,
    validate_judge_config,
)
from verdict.report import write_jsonl
from verdict.schemas import MetricResult, RunResult, Trace


class _Usage:
    prompt_tokens = 1200
    completion_tokens = 150


class _Message:
    def __init__(self, content: str) -> None:
        self.content = content


class _Choice:
    def __init__(self, content: str) -> None:
        self.message = _Message(content)


class _Response:
    def __init__(self, content: str) -> None:
        self.choices = [_Choice(content)]
        self.usage = _Usage()


class _Completions:
    def __init__(self, content: str, *, fail_json_mode: bool = False) -> None:
        self.content = content
        self.fail_json_mode = fail_json_mode
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail_json_mode and "response_format" in kwargs:
            raise RuntimeError("response_format is not supported")
        return _Response(self.content)


class _Chat:
    def __init__(self, completions: _Completions) -> None:
        self.completions = completions


class _Client:
    def __init__(self, content: str, *, fail_json_mode: bool = False) -> None:
        self.completions = _Completions(content, fail_json_mode=fail_json_mode)
        self.chat = _Chat(self.completions)

    async def close(self) -> None:
        return None


def _judge_content(
    scores: dict[str, int] | None = None,
    *,
    wrapped: bool = False,
) -> str:
    scores = scores or {
        "itinerary_quality": 4,
        "grounding": 4,
        "personalization": 5,
        "completeness": 4,
        "clarity": 5,
    }
    rationales = {name: f"Good {name}." for name in scores}
    text = json.dumps({"scores": scores, "rationales": rationales})
    return f"```json\n{text}\n```" if wrapped else text


def _make_judge(content: str, *, fail_json_mode: bool = False, threshold: float = 3.5):
    judge = PlanJudge(
        model="deepseek-flash",
        api_key="test-key",
        base_url="http://judge.test",
        threshold=threshold,
    )
    stub = _Client(content, fail_json_mode=fail_json_mode)
    judge.client = stub
    return judge, stub


def _plan_result(task_id: str = "a", *, response_type: str = "plan") -> RunResult:
    plan = {
        "destination_title": "Rome, Italy",
        "estimated_budget": "$1,800",
        "overview_summary": "A 3-day Rome trip.",
        "flights": {"summary": "Direct flights"},
        "hotels": [{"name": "Hotel Artemide", "tier": "mid-range"}],
        "itinerary_days": [{"day_number": 1, "title": "Ancient Rome"}],
        "weather": {"forecast_summary": "Mild"},
        "recommendations": ["Book ahead"],
        "followup_suggestions": ["Add a day trip"],
    }
    output = {
        "response_type": response_type,
        "destination": "Rome",
        "answer": "Here is a complete 3-day itinerary for Rome with art, ruins, and pasta.",
        "plan": plan if response_type == "plan" else None,
    }
    return RunResult(
        suite="roamly",
        agent="roamly",
        task_id=task_id,
        trace=Trace(
            task_id=task_id,
            input={"message": "Plan a 3-day weekend in Rome"},
            output=output,
        ),
        metrics=[MetricResult(name="response_type_ok", passed=True, score=1.0)],
        metadata={"category": "plan"},
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
    )


def test_judge_prompt_defines_strict_anchors_and_defect_cap() -> None:
    assert set(RUBRIC) == {
        "itinerary_quality",
        "grounding",
        "personalization",
        "completeness",
        "clarity",
    }
    assert "5: would use as-is; nothing worth fixing." in SYSTEM_PROMPT
    assert "4: good; at most cosmetic nits" in SYSTEM_PROMPT
    assert "3: usable but needs at least one real fix." in SYSTEM_PROMPT
    assert "Cap rule:" in SYSTEM_PROMPT
    assert "the overall plan cannot be a 4 or 5" in SYSTEM_PROMPT
    assert "the score must reflect it" in SYSTEM_PROMPT
    assert "budget figures that do not add up" in SYSTEM_PROMPT
    assert "earlier requirements are still respected" in SYSTEM_PROMPT
    assert "do not default to 4" in SYSTEM_PROMPT


def test_parse_judge_response_accepts_fenced_json() -> None:
    scores, rationales = parse_judge_response(_judge_content(wrapped=True))
    assert scores["personalization"] == 5
    assert rationales["clarity"] == "Good clarity."


def test_parse_judge_response_ignores_trailing_text() -> None:
    scores, _ = parse_judge_response(
        _judge_content() + "\n\nNote: scored strictly against the rubric."
    )
    assert scores["itinerary_quality"] == 4


def test_task_message_includes_all_turns() -> None:
    message = _task_message({"message": "first", "turns": ["first", "second"]})
    assert "Turn 1: first" in message
    assert "Turn 2: second" in message
    assert _task_message({"message": "single"}) == "single"


def test_build_judge_payload_keeps_all_plan_keys() -> None:
    payload = build_judge_payload(_plan_result().trace.output)
    plan = json.loads(payload)["plan"]
    for key in (
        "flights",
        "hotels",
        "itinerary_days",
        "weather",
        "recommendations",
        "followup_suggestions",
    ):
        assert key in plan, f"compaction dropped {key}"


def test_parse_judge_response_rejects_bad_shapes() -> None:
    for bad in [
        "not json at all",
        json.dumps({"scores": {"clarity": 5}}),
        json.dumps({"scores": {name: 6 for name in ["itinerary_quality", "grounding", "personalization", "completeness", "clarity"]}}),
        json.dumps({"rationales": {}}),
    ]:
        try:
            parse_judge_response(bad)
        except ValueError:
            continue
        raise AssertionError(f"expected ValueError for {bad!r}")


def test_build_judge_payload_is_bounded() -> None:
    result = {
        "response_type": "plan",
        "destination": "Rome",
        "answer": "x" * 20000,
        "plan": {"itinerary_days": [{"title": "y" * 2000}] * 50},
    }
    payload = build_judge_payload(result, max_chars=4000)
    assert len(payload) <= 4020
    assert "Plan a 3-day weekend" not in payload


def test_judge_plan_emits_rubric_and_headline_metrics() -> None:
    judge, stub = _make_judge(_judge_content())
    result = _plan_result().trace.output

    metrics = asyncio.run(judge.judge_plan("Plan a 3-day weekend in Rome", result))
    by_name = {item.name: item for item in metrics}

    assert set(by_name) == {
        "plan_quality",
        "judge_itinerary_quality",
        "judge_grounding",
        "judge_personalization",
        "judge_completeness",
        "judge_clarity",
    }

    headline = by_name["plan_quality"]
    assert headline.passed is True  # 4.4 >= 3.5
    assert abs(headline.score - 0.88) < 1e-9
    assert "overall 4.40/5" in headline.detail
    assert headline.metadata["overall_5"] == 4.4
    assert headline.metadata["model"] == "deepseek-flash"
    assert headline.metadata["prompt_tokens"] == 1200
    assert headline.metadata["completion_tokens"] == 150
    # deepseek-flash: 1200 * $0.30/M + 150 * $1.20/M
    assert headline.metadata["cost_usd"] == 0.00054

    assert by_name["judge_itinerary_quality"].score == 0.8
    assert by_name["judge_itinerary_quality"].passed is None

    call = stub.completions.calls[0]
    assert call["response_format"] == {"type": "json_object"}
    assert call["temperature"] == 0.0
    assert "Plan a 3-day weekend in Rome" in call["messages"][1]["content"]
    assert "itinerary_quality" in call["messages"][0]["content"]


def test_judge_fails_below_threshold() -> None:
    scores = {
        "itinerary_quality": 2,
        "grounding": 2,
        "personalization": 2,
        "completeness": 2,
        "clarity": 2,
    }
    judge, _ = _make_judge(_judge_content(scores))
    metrics = asyncio.run(judge.judge_plan("Plan a trip", _plan_result().trace.output))
    headline = next(item for item in metrics if item.name == "plan_quality")
    assert headline.passed is False
    assert headline.score == 0.4


def test_judge_reports_bad_output_instead_of_crashing() -> None:
    judge, _ = _make_judge("this is not json")
    metrics = asyncio.run(judge.judge_plan("Plan a trip", _plan_result().trace.output))
    assert len(metrics) == 1
    assert metrics[0].name == "plan_quality"
    assert metrics[0].passed is None
    assert metrics[0].score is None
    assert metrics[0].detail.startswith("judge error:")


def test_judge_retries_without_json_mode() -> None:
    judge, stub = _make_judge(_judge_content(), fail_json_mode=True)
    metrics = asyncio.run(judge.judge_plan("Plan a trip", _plan_result().trace.output))
    assert any(item.name == "plan_quality" and item.passed is True for item in metrics)
    assert len(stub.completions.calls) == 2
    assert "response_format" not in stub.completions.calls[1]


def test_judge_results_skips_conversations_and_is_idempotent() -> None:
    results = [_plan_result("plan-task"), _plan_result("chat-task", response_type="conversation")]

    judge_one, _ = _make_judge(_judge_content())
    asyncio.run(judge_results(results, judge_one, concurrency=2))
    judge_two, _ = _make_judge(_judge_content())
    asyncio.run(judge_results(results, judge_two, concurrency=2))

    plan_metrics = [item.name for item in results[0].metrics]
    assert plan_metrics.count("plan_quality") == 1
    assert len([name for name in plan_metrics if name.startswith("judge_")]) == 5
    assert plan_metrics.count("response_type_ok") == 1

    chat_metrics = [item.name for item in results[1].metrics]
    assert chat_metrics == ["response_type_ok"]



def test_validate_judge_config_normalizes_and_rejects_bad_blocks() -> None:
    config = validate_judge_config(
        {
            "criteria": ["accuracy", "clarity"],
            "system_prompt": "Score the answer.",
            "metric": "answer_quality",
            "when": [
                {"path": "output.kind", "equals": "answer"},
                {"path": "output.answer", "truthy": True},
            ],
        }
    )
    assert config["criteria"] == ["accuracy", "clarity"]
    assert config["metric"] == "answer_quality"
    assert len(config["when"]) == 2

    for bad in [
        "nope",
        {"criteria": [], "system_prompt": "x"},
        {"criteria": ["a", "a"], "system_prompt": "x"},
        {"criteria": ["a"], "system_prompt": ""},
        {"criteria": ["a"], "system_prompt": "x", "when": [{"path": "output.a"}]},
    ]:
        try:
            validate_judge_config(bad)
        except ValueError:
            continue
        raise AssertionError(f"expected ValueError for {bad!r}")


def test_rubric_judge_scores_custom_criteria_with_when_gating() -> None:
    judge = RubricJudge(
        criteria=["accuracy", "clarity"],
        system_prompt="Score the answer on accuracy and clarity.",
        metric_name="answer_quality",
        when=[{"path": "output.kind", "equals": "answer"}],
        model="deepseek-flash",
        api_key="test-key",
        base_url="http://judge.test",
        threshold=3.5,
    )
    content = json.dumps(
        {
            "scores": {"accuracy": 4, "clarity": 5},
            "rationales": {"accuracy": "Mostly correct.", "clarity": "Clear."},
        }
    )
    stub = _Client(content)
    judge.client = stub

    assert judge.should_judge({"kind": "answer", "answer": "Hello"}) is True
    assert judge.should_judge({"kind": "chat", "answer": "Hello"}) is False
    assert judge.should_judge("not a dict") is False

    metrics = asyncio.run(
        judge.judge_plan("Answer the question", {"kind": "answer", "answer": "Hello"})
    )
    by_name = {item.name: item for item in metrics}
    assert set(by_name) == {"answer_quality", "judge_accuracy", "judge_clarity"}
    assert by_name["answer_quality"].passed is True
    assert by_name["answer_quality"].score == pytest.approx(0.9)
    assert by_name["judge_clarity"].score == 1.0
    assert "accuracy" in stub.completions.calls[0]["messages"][0]["content"]
    assert "Answer the question" in stub.completions.calls[0]["messages"][1]["content"]
    assert "not-a-dict" not in stub.completions.calls[0]["messages"][1]["content"]


def test_judge_results_uses_custom_rubric_gating() -> None:
    judge = RubricJudge(
        criteria=["accuracy"],
        system_prompt="Score accuracy.",
        metric_name="answer_quality",
        when=[{"path": "output.kind", "equals": "answer"}],
        model="deepseek-flash",
        api_key="test-key",
        base_url="http://judge.test",
    )
    judge.client = _Client(
        json.dumps({"scores": {"accuracy": 4}, "rationales": {"accuracy": "Good."}})
    )
    matching = _plan_result("matching")
    matching.trace.output = {"kind": "answer", "answer": "Hello"}
    skipped = _plan_result("skipped")
    skipped.trace.output = {"kind": "chat", "answer": "Hello"}

    asyncio.run(judge_results([matching, skipped], judge, concurrency=1))

    names = {item.name for item in matching.metrics}
    assert "answer_quality" in names
    assert "judge_accuracy" in names
    assert {item.name for item in skipped.metrics} == {"response_type_ok"}


def test_parse_judge_response_for_uses_custom_criteria() -> None:
    scores, rationales = parse_judge_response_for(
        json.dumps({"scores": {"accuracy": 5}, "rationales": {"accuracy": "Solid."}}),
        ["accuracy"],
    )
    assert scores == {"accuracy": 5}
    assert rationales == {"accuracy": "Solid."}

def test_calibration_metric_functions() -> None:
    human = [1.0, 2.0, 3.0, 4.0, 5.0]
    judge = [1.0, 2.0, 4.0, 4.0, 5.0]

    assert mean_absolute_error(human, judge) == 0.2
    assert exact_agreement(human, judge) == 0.8
    assert within_one_agreement(human, judge) == 1.0
    assert abs(spearman_rank(human, judge) - 0.974679) < 1e-5
    assert quadratic_weighted_kappa(human, judge) > 0.8
    assert quadratic_weighted_kappa(human, human) == 1.0
    assert spearman_rank([1.0], [1.0]) is None


def test_load_labels_supports_mapping_and_list(tmp_path: Path) -> None:
    mapping = tmp_path / "mapping.json"
    mapping.write_text(
        json.dumps({"_comment": "ignored", "a": 4, "b": {"score": 3}}),
        encoding="utf-8",
    )
    listing = tmp_path / "list.json"
    listing.write_text(
        json.dumps([{"task_id": "a", "score": 4}, {"task_id": "b", "score": 3}]),
        encoding="utf-8",
    )

    assert load_labels(mapping) == {"a": 4.0, "b": 3.0}
    assert load_labels(listing) == {"a": 4.0, "b": 3.0}


def test_build_calibration_pairs_scores() -> None:
    judged = _plan_result("a")
    judged.metrics.append(
        MetricResult(
            name="plan_quality",
            passed=True,
            score=0.8,
            metadata={"overall_5": 4.0},
        )
    )
    unjudged = _plan_result("b")

    report = build_calibration({"a": 4.0, "b": 3.0, "c": 5.0}, [judged, unjudged])
    markdown = format_calibration_markdown(report)

    assert report["n"] == 1
    assert report["metrics"]["mae"] == 0.0
    assert report["metrics"]["exact_agreement"] == 1.0
    assert report["unjudged"] == ["b"]
    assert report["missing_predictions"] == ["c"]
    assert report["missing_labels"] == []
    assert "Verdict Judge Calibration" in markdown
    assert "`a`" in markdown


def test_judge_overall_falls_back_to_normalized_score() -> None:
    result = _plan_result()
    result.metrics.append(MetricResult(name="plan_quality", score=0.9))
    assert judge_overall(result) == 4.5
    assert judge_overall(_plan_result()) is None


def test_cli_calibrate_writes_reports(tmp_path: Path) -> None:
    judged = _plan_result("a")
    judged.metrics.append(
        MetricResult(name="plan_quality", passed=True, score=0.8, metadata={"overall_5": 4.0})
    )
    predictions = write_jsonl([judged], tmp_path / "judged.jsonl")
    labels = tmp_path / "labels.json"
    labels.write_text(json.dumps({"a": 5}), encoding="utf-8")
    out = tmp_path / "calibration"

    result = CliRunner().invoke(
        app,
        [
            "calibrate",
            "--labels",
            str(labels),
            "--predictions",
            str(predictions),
            "--output",
            str(out),
        ],
    )

    assert result.exit_code == 0, result.output
    assert (out / "calibration.json").exists()
    assert (out / "calibration.md").exists()
    report = json.loads((out / "calibration.json").read_text(encoding="utf-8"))
    assert report["n"] == 1
    assert report["metrics"]["mae"] == 1.0
