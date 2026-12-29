"""Tests for the generic Verdict Eval Workbench FastAPI backend."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from verdict.metrics import metric
from verdict.schemas import Trace
from verdict.workbench.app import create_app


def _client(tmp_path: Path, monkeypatch, **limits) -> TestClient:
    monkeypatch.setenv("WORKBENCH_RUNS_PER_HOUR", str(limits.get("per_ip", 10)))
    monkeypatch.setenv("WORKBENCH_GLOBAL_RUNS_PER_HOUR", str(limits.get("global_limit", 20)))
    monkeypatch.setenv("WORKBENCH_MAX_CONCURRENT_RUNS", str(limits.get("concurrent", 1)))
    monkeypatch.delenv("VERDICT_JUDGE_API_KEY", raising=False)
    monkeypatch.delenv("VERDICT_LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    app = create_app(data_dir=tmp_path)
    return TestClient(app)


def _recipe_suite_payload() -> dict:
    return {
        "name": "Recipe Eval Suite",
        "description": "Declarative checks + judge rubric imported through the UI.",
        "tiers": {"smoke": ["recipe-1"]},
        "judge": {
            "criteria": ["helpfulness", "accuracy"],
            "system_prompt": "You are a strict recipe reviewer. Return JSON scores.",
            "when": [{"path": "output.response_type", "equals": "plan"}],
        },
        "tasks": [
            {
                "id": "recipe-1",
                "message": "Suggest a vegetarian dinner.",
                "expected": {
                    "checks": [
                        {
                            "name": "answer_present",
                            "type": "min_length",
                            "path": "output.answer",
                            "min": 10,
                        },
                        {
                            "name": "key_ingredient",
                            "type": "contains_all",
                            "path": "$text",
                            "values": ["lentil"],
                            "fold": True,
                        },
                    ]
                },
                "metadata": {"category": "dinner", "public_sample": True},
            },
            {
                "id": "recipe-2",
                "message": "Suggest a quick breakfast.",
                "expected": {
                    "checks": [
                        {
                            "name": "answer_present",
                            "type": "min_length",
                            "path": "output.answer",
                            "min": 5,
                        }
                    ]
                },
                "metadata": {"category": "breakfast", "public_sample": False},
            },
        ],
    }


def _install_fake_http_agent(monkeypatch, output, *, seen: list[dict] | None = None):
    class _FakeHttpAgent:
        name = "http"

        def __init__(self, base_url: str, **kwargs) -> None:
            if seen is not None:
                seen.append({"base_url": base_url, **kwargs})

        async def aclose(self) -> None:
            return None

        async def run(self, task) -> Trace:
            result = output(task) if callable(output) else output
            return Trace(
                task_id=task.id,
                input=task.input,
                output=result,
                expected=task.expected,
                latency_ms=20,
            )

    monkeypatch.setattr("verdict.workbench.app.HttpAgent", _FakeHttpAgent)


async def _fake_judge_results(results, judge, *, concurrency=2) -> None:
    overall = 4.0 if judge.threshold <= 4.0 else 3.0
    for result in results:
        if isinstance(result.trace.output, dict) and result.trace.output.get("response_type") == "plan":
            result.metrics.append(
                metric(
                    judge.metric_name,
                    passed=overall >= judge.threshold,
                    score=overall / 5.0,
                    detail=f"overall {overall:.2f}/5 (threshold {judge.threshold:.1f})",
                    metadata={
                        "overall_5": overall,
                        "threshold": judge.threshold,
                        "criteria": {"helpfulness": int(overall)},
                        "rationales": {"helpfulness": "Solid recipe."},
                        "model": judge.model,
                    },
                )
            )


def _create_agent(client: TestClient, *, agent_id: str = "recipe-agent", stream: bool = False) -> None:
    response = client.post(
        "/api/agents",
        json={
            "id": agent_id,
            "name": "Recipe Agent",
            "base_url": "https://recipes.example.test/eval",
            "api_key": "super-secret",
            "stream": stream,
        },
    )
    assert response.status_code == 201, response.text


def test_empty_workbench_and_config(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch, per_ip=7, global_limit=19)
    assert client.get("/api/tasks").json()["tasks"] == []
    assert client.get("/api/tasks").json()["suites"] == []
    assert client.get("/api/suites").json()["suites"] == []
    assert client.get("/api/agents").json()["agents"] == []

    config = client.get("/api/config").json()
    assert config["judge_available"] is False
    assert "suite" not in config
    assert config["limits"]["runs_per_hour_per_ip"] == 7
    assert config["limits"]["runs_per_hour_global"] == 19

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    assert client.get("/api/config").json()["judge_available"] is True
    assert client.get("/health").json()["judge_available"] is True


def test_agent_crud_secret_redaction_connection_and_validation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    seen: list[dict] = []
    _install_fake_http_agent(monkeypatch, {"answer": "pong"}, seen=seen)
    client = _client(tmp_path, monkeypatch)

    invalid = client.post("/api/agents", json={"name": "Bad", "base_url": "ftp://nope"})
    assert invalid.status_code == 400
    missing_name = client.post(
        "/api/agents", json={"name": "  ", "base_url": "https://recipes.example.test/eval"}
    )
    assert missing_name.status_code == 400

    created = client.post(
        "/api/agents",
        json={
            "id": "Recipe Agent",
            "name": "Recipe Agent",
            "base_url": "https://recipes.example.test/eval",
            "api_key": "super-secret",
            "auth_header": "X-Api-Key",
            "auth_scheme": "",
            "stream": True,
        },
    )
    assert created.status_code == 201
    agent = created.json()["agent"]
    assert agent["id"] == "recipe-agent"
    assert agent["has_auth"] is True
    assert agent["stream"] is True
    assert "api_key" not in agent
    assert "super-secret" not in created.text

    stored = json.loads((tmp_path / "agents.json").read_text(encoding="utf-8"))
    assert stored[0]["api_key"] == "super-secret"
    assert stored[0]["stream"] is True

    duplicate = client.post(
        "/api/agents",
        json={"id": "recipe-agent", "name": "Again", "base_url": "https://recipes.example.test"},
    )
    assert duplicate.status_code == 409

    tested = client.post("/api/agents/recipe-agent/test")
    assert tested.status_code == 200
    assert tested.json()["success"] is True
    assert tested.json()["output"] == {"answer": "pong"}
    assert seen[0]["api_key"] == "super-secret"
    assert seen[0]["auth_header"] == "X-Api-Key"
    assert seen[0]["auth_scheme"] == ""
    assert seen[0]["stream"] is True

    assert client.post("/api/agents/missing/test").status_code == 404
    assert client.delete("/api/agents/recipe-agent").status_code == 200
    assert client.delete("/api/agents/recipe-agent").status_code == 404


def test_import_list_delete_suite_and_tasks(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    imported = client.post("/api/suites/import", json=_recipe_suite_payload())
    assert imported.status_code == 201, imported.text
    suite = imported.json()["suite"]
    assert suite["id"] == "recipe-eval-suite"
    assert suite["task_count"] == 2
    assert suite["has_judge"] is True

    suites = client.get("/api/suites").json()["suites"]
    assert [item["id"] for item in suites] == ["recipe-eval-suite"]

    tasks = client.get("/api/tasks").json()["tasks"]
    assert [item["id"] for item in tasks] == ["recipe-1", "recipe-2"]
    first = tasks[0]
    assert first["suite"] == "recipe-eval-suite"
    assert first["ref"] == "recipe-eval-suite:recipe-1"
    assert first["imported"] is True
    assert first["tier_tags"] == ["smoke"]
    assert tasks[1]["tier_tags"] == []
    assert tasks[0]["metadata"]["public_sample"] is True
    assert tasks[1]["metadata"]["public_sample"] is False

    # Re-importing the same suite name replaces it.
    updated = _recipe_suite_payload()
    updated["description"] = "Updated"
    updated["tasks"] = updated["tasks"][:1]
    reimported = client.post("/api/suites/import", json=updated)
    assert reimported.status_code == 201
    assert reimported.json()["task_count"] == 1
    assert len(client.get("/api/suites").json()["suites"]) == 1

    assert client.delete("/api/suites/recipe-eval-suite").status_code == 200
    assert client.get("/api/tasks").json()["tasks"] == []
    assert client.delete("/api/suites/recipe-eval-suite").status_code == 404


def test_import_suite_validation_errors(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_MAX_TASK_CHARS", "200")
    client = _client(tmp_path, monkeypatch)
    base = _recipe_suite_payload()

    assert client.post("/api/suites/import", json={**base, "name": "custom"}).status_code == 400
    assert client.post("/api/suites/import", json={"name": "empty", "tasks": []}).status_code == 400

    bad_check = _recipe_suite_payload()
    bad_check["tasks"][0]["expected"]["checks"] = [{"name": "x", "type": "nope"}]
    assert client.post("/api/suites/import", json=bad_check).status_code == 400

    duplicate = _recipe_suite_payload()
    duplicate["tasks"].append(dict(duplicate["tasks"][0]))
    assert client.post("/api/suites/import", json=duplicate).status_code == 400

    bad_judge = _recipe_suite_payload()
    bad_judge["judge"] = {"criteria": [], "system_prompt": ""}
    assert client.post("/api/suites/import", json=bad_judge).status_code == 400

    too_long = _recipe_suite_payload()
    too_long["tasks"][0]["message"] = "x" * 201
    assert client.post("/api/suites/import", json=too_long).status_code == 400


def test_custom_task_crud_and_validation(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    created = client.post(
        "/api/tasks",
        json={
            "id": "My Test Task",
            "message": "Suggest a vegetarian dinner.",
            "expected": {
                "must_mention": ["lentil"],
                "checks": [
                    {"name": "answer_len", "type": "min_length", "path": "output.answer", "min": 5}
                ],
            },
            "metadata": {"notes": "added from UI"},
        },
    )
    assert created.status_code == 201
    task = created.json()["task"]
    assert task["id"] == "my-test-task"
    assert task["custom"] is True
    assert task["suite"] == "custom"
    assert task["ref"] == "custom:my-test-task"
    assert task["expected"]["must_mention"] == ["lentil"]
    assert task["expected"]["checks"][0]["name"] == "answer_len"
    assert task["metadata"]["category"] == "custom"
    assert "response_type" not in task["expected"]

    duplicate = client.post(
        "/api/tasks", json={"id": "my-test-task", "message": "Another task"}
    )
    assert duplicate.status_code == 409
    assert client.post("/api/tasks", json={"id": "empty", "message": "   "}).status_code == 400
    bad_checks = client.post(
        "/api/tasks",
        json={
            "id": "bad-check-task",
            "message": "Do something",
            "expected": {"checks": [{"name": "x", "type": "unsupported"}]},
        },
    )
    assert bad_checks.status_code == 400

    listed = client.get("/api/tasks").json()["tasks"]
    assert any(item["id"] == "my-test-task" and item["custom"] for item in listed)
    assert client.delete("/api/tasks/my-test-task").status_code == 200
    assert client.delete("/api/tasks/my-test-task").status_code == 404
    assert client.get("/api/tasks").json()["tasks"] == []


def test_run_imported_suite_with_checks_and_judge(tmp_path: Path, monkeypatch) -> None:
    seen: list[dict] = []
    _install_fake_http_agent(
        monkeypatch,
        lambda task: {"response_type": "plan", "answer": "A vegetarian lentil curry."},
        seen=seen,
    )
    monkeypatch.setattr("verdict.workbench.app.judge_results", _fake_judge_results)
    client = _client(tmp_path, monkeypatch)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    assert client.post("/api/suites/import", json=_recipe_suite_payload()).status_code == 201
    _create_agent(client, stream=True)

    ran = client.post(
        "/api/runs",
        json={
            "task_id": "recipe-1",
            "suite": "recipe-eval-suite",
            "agent_id": "recipe-agent",
            "judge": True,
            "label": "baseline",
        },
    )
    assert ran.status_code == 200, ran.text
    record = ran.json()
    assert record["task_suite"] == "recipe-eval-suite"
    assert record["suite"] == "recipe-eval-suite"
    assert record["judge"] is True
    assert record["label"] == "baseline"
    assert record["summary"]["deterministic_passed"] is True
    assert record["summary"]["judge_score_5"] == 4.0
    assert record["summary"]["judge_passed"] is True
    assert record["summary"]["passed"] is True
    metric_names = {item["name"] for item in record["result"]["metrics"]}
    assert {"output_present", "answer_present", "key_ingredient", "plan_quality"} <= metric_names
    assert seen[0]["base_url"] == "https://recipes.example.test/eval"
    assert seen[0]["stream"] is True
    assert (tmp_path / "runs" / f"{record['id']}.json").exists()

    second = client.post(
        "/api/runs",
        json={
            "task_id": "recipe-1",
            "suite": "recipe-eval-suite",
            "agent_id": "recipe-agent",
            "judge": True,
            "judge_threshold": 4.5,
            "label": "candidate",
        },
    )
    assert second.status_code == 200
    candidate = second.json()
    assert candidate["summary"]["judge_score_5"] == 3.0
    assert candidate["summary"]["judge_passed"] is False
    assert candidate["summary"]["passed"] is False

    history = client.get("/api/runs").json()["runs"]
    assert [item["id"] for item in history] == [candidate["id"], record["id"]]
    assert history[0]["task_suite"] == "recipe-eval-suite"
    detail = client.get(f"/api/runs/{record['id']}")
    assert detail.status_code == 200
    assert detail.json()["label"] == "baseline"

    compared = client.get(
        "/api/compare", params={"baseline": record["id"], "candidate": candidate["id"]}
    )
    assert compared.status_code == 200
    payload = compared.json()
    assert payload["report"]["regressions"] == 1
    assert payload["report"]["task_changes"][0]["change"] == "regression"
    assert payload["report"]["split_deltas"]

    assert client.get("/api/runs/missing-run").status_code == 404
    assert client.get(
        "/api/compare", params={"baseline": "missing", "candidate": candidate["id"]}
    ).status_code == 404
    unknown_agent = client.post(
        "/api/runs",
        json={"task_id": "recipe-2", "suite": "recipe-eval-suite", "agent_id": "nope", "judge": False},
    )
    assert unknown_agent.status_code == 404
    unknown_task = client.post(
        "/api/runs",
        json={"task_id": "nope", "suite": "recipe-eval-suite", "agent_id": "recipe-agent", "judge": False},
    )
    assert unknown_task.status_code == 404


def test_run_custom_task_has_no_judge_and_uses_generic_checks(tmp_path: Path, monkeypatch) -> None:
    _install_fake_http_agent(monkeypatch, {"answer": "Lentil soup"})
    client = _client(tmp_path, monkeypatch)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    _create_agent(client)
    created = client.post(
        "/api/tasks",
        json={
            "id": "custom-lunch",
            "message": "Suggest lunch.",
            "expected": {
                "checks": [
                    {"name": "has_lentil", "type": "contains_all", "values": ["lentil"], "fold": True}
                ]
            },
        },
    )
    assert created.status_code == 201

    ran = client.post(
        "/api/runs",
        json={"task_id": "custom-lunch", "suite": "custom", "agent_id": "recipe-agent", "judge": True},
    )
    assert ran.status_code == 200, ran.text
    record = ran.json()
    assert record["task_suite"] == "custom"
    assert record["suite"] == "custom"
    assert record["judge"] is False
    metric_names = {item["name"] for item in record["result"]["metrics"]}
    assert metric_names == {"output_present", "has_lentil"}
    assert record["summary"]["passed"] is True
    assert record["summary"]["judge_score_5"] is None

    missing = client.post(
        "/api/runs",
        json={"task_id": "nope", "suite": "custom", "agent_id": "recipe-agent", "judge": False},
    )
    assert missing.status_code == 404


def test_run_rate_limit_per_ip(tmp_path: Path, monkeypatch) -> None:
    _install_fake_http_agent(monkeypatch, {"answer": "Lentil soup"})
    client = _client(tmp_path, monkeypatch, per_ip=1)
    assert client.post("/api/suites/import", json=_recipe_suite_payload()).status_code == 201
    _create_agent(client)

    first = client.post(
        "/api/runs",
        json={"task_id": "recipe-2", "suite": "recipe-eval-suite", "agent_id": "recipe-agent", "judge": False},
    )
    assert first.status_code == 200, first.text
    second = client.post(
        "/api/runs",
        json={"task_id": "recipe-2", "suite": "recipe-eval-suite", "agent_id": "recipe-agent", "judge": False},
    )
    assert second.status_code == 429
    assert "Run limit reached" in second.json()["detail"]
