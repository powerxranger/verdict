"""Tests for the generic rubric judge and human calibration."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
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
    RubricJudge,
    _task_message,
    build_generic_judge_payload,
    judge_results,
    parse_judge_response_for,
    validate_judge_config,
)
from verdict.metrics import result_passed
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
    def __init__(
        self, content: str | list[str], *, fail_json_mode: bool = False
    ) -> None:
        self.contents = list(content) if isinstance(content, list) else [content]
        self.fail_json_mode = fail_json_mode
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail_json_mode and "response_format" in kwargs:
            raise RuntimeError("response_format is not supported")
        index = min(len(self.calls) - 1, len(self.contents) - 1)
        return _Response(self.contents[index])


class _Chat:
    def __init__(self, completions: _Completions) -> None:
        self.completions = completions


class _Client:
    def __init__(self, content: str | list[str], *, fail_json_mode: bool = False) -> None:
        self.completions = _Completions(content, fail_json_mode=fail_json_mode)
        self.chat = _Chat(self.completions)

    async def close(self) -> None:
        return None


def _judge_content(
    scores: dict[str, int] | None = None,
    *,
    wrapped: bool = False,
) -> str:
    scores = scores or {"accuracy": 4, "clarity": 5}
    rationales = {name: f"Good {name}." for name in scores}
    text = json.dumps({"scores": scores, "rationales": rationales})
    return f"```json\n{text}\n```" if wrapped else text


def _make_judge(
    content: str | list[str],
    *,
    fail_json_mode: bool = False,
    threshold: float = 3.5,
) -> tuple[RubricJudge, _Client]:
    judge = RubricJudge(
        criteria=["accuracy", "clarity"],
        system_prompt="Score accuracy and clarity from 1-5. Return JSON scores.",
        metric_name="answer_quality",
        when=[{"path": "output.kind", "equals": "answer"}],
        model="deepseek-flash",
        api_key="test-key",
        base_url="http://judge.test",
        threshold=threshold,
    )
    stub = _Client(content, fail_json_mode=fail_json_mode)
    judge.client = stub
    return judge, stub


def _result(task_id: str = "a", *, kind: str = "answer", passed: bool = True) -> RunResult:
    return RunResult(
        suite="suite-a",
        agent="agent-a",
        task_id=task_id,
        trace=Trace(
            task_id=task_id,
            input={"message": "Answer the question"},
            output={"kind": kind, "answer": "A clear, accurate answer."},
        ),
        metrics=[MetricResult(name="answer_present", passed=passed, score=1.0 if passed else 0.0)],
        metadata={"category": "qa"},
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
    )


def test_task_message_includes_all_turns() -> None:
    message = _task_message({"message": "first", "turns": ["first", "second"]})
    assert "Turn 1: first" in message
    assert "Turn 2: second" in message
    assert "user said" in message
    assert _task_message({"message": "single"}) == "single"


def test_build_generic_judge_payload_is_bounded() -> None:
    result = {"answer": "x" * 20000, "days": [{"title": "y" * 2000}] * 50}
    payload = build_generic_judge_payload(result, max_chars=4000)
    assert len(payload) <= 4020
    assert "Answer the question" not in payload


def test_parse_judge_response_for_accepts_fenced_and_trailing_text() -> None:
    scores, rationales = parse_judge_response_for(
        _judge_content(wrapped=True), ["accuracy", "clarity"]
    )
    assert scores == {"accuracy": 4, "clarity": 5}
    assert rationales["clarity"] == "Good clarity."

    trailing = _judge_content() + "\n\nNote: scored strictly against the rubric."
    scores, _ = parse_judge_response_for(trailing, ["accuracy", "clarity"])
    assert scores["accuracy"] == 4


def test_parse_judge_response_for_rejects_bad_shapes() -> None:
    for bad in [
        "not json at all",
        json.dumps({"scores": {"clarity": 5}}),
        json.dumps({"scores": {"accuracy": 6, "clarity": 5}}),
        json.dumps({"rationales": {}}),
    ]:
        with pytest.raises(ValueError):
            parse_judge_response_for(bad, ["accuracy", "clarity"])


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
        with pytest.raises(ValueError):
            validate_judge_config(bad)


def test_rubric_judge_emits_rubric_and_headline_metrics() -> None:
    judge, stub = _make_judge(_judge_content())
    metrics = asyncio.run(
        judge.judge_output("Answer the question", {"kind": "answer", "answer": "Hello"})
    )
    by_name = {item.name: item for item in metrics}

    assert set(by_name) == {"answer_quality", "judge_accuracy", "judge_clarity"}
    headline = by_name["answer_quality"]
    assert headline.passed is True
    assert headline.score == pytest.approx(0.9)
    assert "overall 4.50/5" in headline.detail
    assert headline.metadata["overall_5"] == 4.5
    assert headline.metadata["model"] == "deepseek-flash"
    assert headline.metadata["prompt_tokens"] == 1200
    assert headline.metadata["completion_tokens"] == 150
    assert headline.metadata["cost_usd"] == 0.00054

    assert by_name["judge_accuracy"].score == 0.8
    assert by_name["judge_accuracy"].passed is None

    call = stub.completions.calls[0]
    assert call["response_format"] == {"type": "json_object"}
    assert call["temperature"] == 0.0
    assert "Answer the question" in call["messages"][1]["content"]
    assert "accuracy" in call["messages"][0]["content"]


def test_rubric_judge_fails_below_threshold_and_reports_errors() -> None:
    judge, _ = _make_judge(_judge_content({"accuracy": 2, "clarity": 2}))
    metrics = asyncio.run(judge.judge_output("Prompt", {"kind": "answer"}))
    headline = next(item for item in metrics if item.name == "answer_quality")
    assert headline.passed is False
    assert headline.score == 0.4

    bad_judge, _ = _make_judge("this is not json")
    bad_metrics = asyncio.run(bad_judge.judge_output("Prompt", {"kind": "answer"}))
    assert len(bad_metrics) == 1
    assert bad_metrics[0].name == "answer_quality"
    assert bad_metrics[0].passed is None
    assert bad_metrics[0].score is None
    assert bad_metrics[0].detail.startswith("judge error:")


def test_rubric_judge_retries_without_json_mode() -> None:
    judge, stub = _make_judge(_judge_content(), fail_json_mode=True)
    metrics = asyncio.run(judge.judge_output("Prompt", {"kind": "answer"}))
    assert any(item.name == "answer_quality" and item.passed is True for item in metrics)
    assert len(stub.completions.calls) == 2
    assert "response_format" not in stub.completions.calls[1]


def test_rubric_judge_retries_once_on_invalid_json_reply() -> None:
    judge, stub = _make_judge(["not valid json", _judge_content()])
    metrics = asyncio.run(judge.judge_output("Prompt", {"kind": "answer"}))
    headline = next(item for item in metrics if item.name == "answer_quality")
    assert headline.passed is True
    assert len(stub.completions.calls) == 2
    retry_messages = stub.completions.calls[1]["messages"]
    assert len(retry_messages) == 3
    assert "not valid JSON" in retry_messages[-1]["content"]


def test_rubric_judge_keeps_error_metric_when_both_replies_are_invalid() -> None:
    judge, stub = _make_judge("still not json")
    metrics = asyncio.run(judge.judge_output("Prompt", {"kind": "answer"}))
    assert metrics[0].passed is None
    assert metrics[0].detail.startswith("judge error:")
    assert len(stub.completions.calls) == 2


def test_result_passed_treats_judge_error_as_failure() -> None:
    result = _result()
    result.metrics.append(
        MetricResult(
            name="answer_quality",
            passed=None,
            score=None,
            detail="judge error: ValueError: bad json",
            metadata={"model": "deepseek-flash", "error": "bad json"},
        )
    )
    assert result_passed(result) is False
    result.metrics[-1] = MetricResult(name="answer_quality", passed=True, score=0.8)
    assert result_passed(result) is True


def test_rubric_judge_should_judge_gating() -> None:
    judge, _ = _make_judge(_judge_content())
    assert judge.should_judge({"kind": "answer", "answer": "Hello"}) is True
    assert judge.should_judge({"kind": "chat", "answer": "Hello"}) is False
    assert judge.should_judge("not a dict") is False


def test_judge_results_respects_gating_and_is_idempotent() -> None:
    results = [_result("matching"), _result("skipped", kind="chat")]

    judge_one, _ = _make_judge(_judge_content())
    asyncio.run(judge_results(results, judge_one, concurrency=2))
    judge_two, _ = _make_judge(_judge_content())
    asyncio.run(judge_results(results, judge_two, concurrency=2))

    matching_metrics = [item.name for item in results[0].metrics]
    assert matching_metrics.count("answer_quality") == 1
    assert len([name for name in matching_metrics if name.startswith("judge_")]) == 2
    assert matching_metrics.count("answer_present") == 1
    assert [item.name for item in results[1].metrics] == ["answer_present"]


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
    judged = _result("a")
    judged.metrics.append(
        MetricResult(
            name="answer_quality",
            passed=True,
            score=0.8,
            metadata={"overall_5": 4.0},
        )
    )
    unjudged = _result("b")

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
    result = _result()
    result.metrics.append(MetricResult(name="plan_quality", score=0.9))
    assert judge_overall(result) == 4.5
    assert judge_overall(_result()) is None


def test_cli_calibrate_writes_reports(tmp_path: Path) -> None:
    judged = _result("a")
    judged.metrics.append(
        MetricResult(
            name="answer_quality",
            passed=True,
            score=0.8,
            metadata={"overall_5": 4.0},
        )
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
