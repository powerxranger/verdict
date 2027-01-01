"""Tests for the generic Verdict Eval Workbench FastAPI backend."""

from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from verdict.metrics import metric
from verdict.schemas import MetricResult, RunResult, Trace
from verdict.workbench.app import create_app, summarize_result
from verdict.workbench.storage import WorkbenchStorage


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
        "agent_id": "recipe-agent",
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


def _create_agent(
    client: TestClient, *, agent_id: str = "recipe-agent", stream: bool = False
) -> str:
    response = client.post(
        "/api/agents/submit",
        json={
            "id": agent_id,
            "name": "Recipe Agent",
            "base_url": "https://recipes.example.test/eval",
            "api_key": "super-secret",
            "stream": stream,
        },
    )
    assert response.status_code == 201, response.text
    owner_token = response.json()["owner_token"]
    existing = client.headers.get("X-Agent-Owner-Tokens", "")
    client.headers["X-Agent-Owner-Tokens"] = (
        f"{existing},{owner_token}" if existing else owner_token
    )
    return owner_token



def test_summarize_result_judge_error_is_not_a_pass() -> None:
    from verdict.metrics import metric as make_metric

    result = RunResult(
        suite="s",
        agent="a",
        task_id="t",
        trace=Trace(task_id="t", input={"message": "hi"}, output={"answer": "ok"}),
        metrics=[
            make_metric("answer_present", passed=True, score=1.0),
            make_metric(
                "plan_quality",
                passed=None,
                score=None,
                detail="judge error: ValueError: bad json",
                metadata={"model": "deepseek-chat", "error": "bad json"},
            ),
        ],
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
    )
    summary = summarize_result(result)
    assert summary["deterministic_passed"] is True
    assert summary["judge_error"] == "bad json"
    assert summary["passed"] is False


def test_empty_workbench_and_config(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch, per_ip=7, global_limit=19)
    assert client.get("/api/tasks").json()["tasks"] == []
    assert client.get("/api/tasks").json()["suites"] == []
    assert client.get("/api/suites").json()["suites"] == []
    assert client.get("/api/agents").json()["agents"] == []

    config = client.get("/api/config").json()
    assert config["judge_available"] is False
    assert config["storage"] == "sqlite"
    assert config["durable"] is False
    assert "suite" not in config
    assert "admin_required" not in config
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

    invalid = client.post("/api/agents/submit", json={"name": "Bad", "base_url": "ftp://nope"})
    assert invalid.status_code == 400
    missing_name = client.post(
        "/api/agents/submit", json={"name": "  ", "base_url": "https://recipes.example.test/eval"}
    )
    assert missing_name.status_code == 400

    created = client.post(
        "/api/agents/submit",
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
    payload = created.json()
    owner_token = payload["owner_token"]
    assert payload["owner_token_once"] is True
    agent = payload["agent"]
    assert agent["id"] == "recipe-agent"
    assert agent["has_auth"] is True
    assert agent["stream"] is True
    assert "api_key" not in agent
    assert "owner_token_hash" not in agent
    assert "super-secret" not in created.text
    auth = {"X-Agent-Owner-Tokens": owner_token}

    storage = WorkbenchStorage(tmp_path)
    stored = storage.get("agent", "recipe-agent")
    assert stored is not None
    assert stored["api_key"] == "super-secret"
    assert stored["stream"] is True
    assert stored["owner_token_hash"] != owner_token
    assert owner_token not in json.dumps(stored)
    assert (tmp_path / "workbench.sqlite3").exists()

    duplicate = client.post(
        "/api/agents/submit",
        json={"id": "recipe-agent", "name": "Again", "base_url": "https://recipes.example.test"},
    )
    assert duplicate.status_code == 409

    # Management endpoints reject missing or wrong owner tokens.
    assert client.post("/api/agents/recipe-agent/test").status_code == 401
    assert (
        client.post(
            "/api/agents/recipe-agent/test",
            headers={"X-Agent-Owner-Tokens": "vo_wrong"},
        ).status_code
        == 401
    )
    tested = client.post("/api/agents/recipe-agent/test", headers=auth)
    assert tested.status_code == 200
    assert tested.json()["success"] is True
    assert tested.json()["output"] == {"answer": "pong"}
    assert seen[0]["api_key"] == "super-secret"
    assert seen[0]["auth_header"] == "X-Api-Key"
    assert seen[0]["auth_scheme"] == ""
    assert seen[0]["stream"] is True

    assert client.post("/api/agents/missing/test", headers=auth).status_code == 404
    assert client.delete("/api/agents/recipe-agent").status_code == 401
    assert client.delete("/api/agents/recipe-agent", headers=auth).status_code == 200
    assert client.delete("/api/agents/recipe-agent", headers=auth).status_code == 404


def test_import_list_delete_suite_and_tasks(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    _create_agent(client)
    imported = client.post("/api/suites/import", json=_recipe_suite_payload())
    assert imported.status_code == 201, imported.text
    suite = imported.json()["suite"]
    assert suite["id"] == "recipe-eval-suite"
    assert suite["task_count"] == 2
    assert suite["has_judge"] is True

    suites = client.get("/api/suites").json()["suites"]
    assert [item["id"] for item in suites] == ["recipe-eval-suite"]
    assert suites[0]["agent_id"] == "recipe-agent"
    assert suites[0]["has_judge"] is True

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
    _create_agent(client)
    base = _recipe_suite_payload()

    missing_agent = _recipe_suite_payload()
    missing_agent.pop("agent_id")
    assert client.post("/api/suites/import", json=missing_agent).status_code == 400
    unknown_agent = _recipe_suite_payload()
    unknown_agent["agent_id"] = "missing-agent"
    assert client.post("/api/suites/import", json=unknown_agent).status_code == 400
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
    _create_agent(client)
    missing_agent = client.post(
        "/api/tasks",
        json={"id": "no-agent", "message": "Suggest a vegetarian dinner."},
    )
    assert missing_agent.status_code == 400
    created = client.post(
        "/api/tasks",
        json={
            "id": "My Test Task",
            "agent_id": "recipe-agent",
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
        "/api/tasks",
        json={"id": "my-test-task", "agent_id": "recipe-agent", "message": "Another task"},
    )
    assert duplicate.status_code == 409
    assert (
        client.post(
            "/api/tasks",
            json={"id": "empty", "agent_id": "recipe-agent", "message": "   "},
        ).status_code
        == 400
    )
    bad_checks = client.post(
        "/api/tasks",
        json={
            "id": "bad-check-task",
            "agent_id": "recipe-agent",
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
    _create_agent(client, stream=True)
    assert client.post("/api/suites/import", json=_recipe_suite_payload()).status_code == 201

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
    assert WorkbenchStorage(tmp_path).get_run(record["id"]) is not None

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
    assert all("result" not in item for item in history)
    limited = client.get(
        "/api/runs", params={"agent_id": "recipe-agent", "limit": 1}
    ).json()["runs"]
    assert [item["id"] for item in limited] == [candidate["id"]]
    assert client.get("/api/runs", params={"agent_id": "other-agent"}).json()["runs"] == []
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
            "agent_id": "recipe-agent",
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
    _create_agent(client)
    assert client.post("/api/suites/import", json=_recipe_suite_payload()).status_code == 201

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


def test_data_persists_across_app_instances(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    _create_agent(client)
    assert client.post("/api/suites/import", json=_recipe_suite_payload()).status_code == 201
    created = client.post(
        "/api/tasks",
        json={
            "id": "persisted-task",
            "agent_id": "recipe-agent",
            "message": "Persist me.",
            "expected": {"must_mention": ["x"]},
        },
    )
    assert created.status_code == 201

    # A fresh app pointing at the same data directory (SQLite) sees everything.
    second = TestClient(create_app(data_dir=tmp_path))
    agents = second.get("/api/agents").json()["agents"]
    assert [item["id"] for item in agents] == ["recipe-agent"]
    assert agents[0]["has_auth"] is True
    suites = second.get("/api/suites").json()["suites"]
    assert [item["id"] for item in suites] == ["recipe-eval-suite"]
    tasks = second.get("/api/tasks").json()["tasks"]
    assert {item["id"] for item in tasks} == {"recipe-1", "recipe-2", "persisted-task"}


def _wait_for_batch(client: TestClient, batch_id: str, timeout: float = 10.0) -> dict:
    deadline = time.time() + timeout
    job: dict = {}
    while time.time() < deadline:
        response = client.get(f"/api/batches/{batch_id}")
        assert response.status_code == 200, response.text
        job = response.json()
        if job["status"] not in {"queued", "running"}:
            return job
        time.sleep(0.05)
    raise AssertionError(f"batch did not finish in time: {job}")


def test_batch_run_tier_progress_and_persistence(tmp_path: Path, monkeypatch) -> None:
    _install_fake_http_agent(
        monkeypatch,
        lambda task: {"answer": f"Lentil recipe for {task.id}."},
    )
    with _client(tmp_path, monkeypatch) as client:
        _create_agent(client)
        assert client.post("/api/suites/import", json=_recipe_suite_payload()).status_code == 201

        started = client.post(
            "/api/batches",
            json={"suite": "recipe-eval-suite", "agent_id": "recipe-agent", "tier": "smoke"},
        )
        assert started.status_code == 202, started.text
        job = started.json()
        assert job["suite"] == "recipe-eval-suite"
        assert job["total"] == 1
        assert job["judge"] is False

        finished = _wait_for_batch(client, job["id"])
        assert finished["status"] == "completed"
        assert finished["completed"] == 1
        assert finished["passed"] == 1
        assert finished["summary"]["pass_rate"] == 1.0
        result = finished["results"][0]
        assert result["task_id"] == "recipe-1"
        assert result["run_id"] is not None
        assert result["passed"] is True

        history = client.get("/api/runs").json()["runs"]
        assert len(history) == 1
        assert history[0]["batch_id"] == job["id"]
        assert history[0]["task_suite"] == "recipe-eval-suite"

        listed = client.get("/api/batches").json()["batches"]
        assert [item["id"] for item in listed] == [job["id"]]
        assert "results" not in listed[0]

    # Completed batch + run are durable across app instances.
    second = TestClient(create_app(data_dir=tmp_path))
    persisted = second.get(f"/api/batches/{job['id']}")
    assert persisted.status_code == 200
    assert persisted.json()["status"] == "completed"
    assert len(second.get("/api/runs").json()["runs"]) == 1


def test_batch_all_tasks_with_judge_and_limits(tmp_path: Path, monkeypatch) -> None:
    _install_fake_http_agent(
        monkeypatch,
        lambda task: {"response_type": "plan", "answer": f"Lentil dinner {task.id}."},
    )
    monkeypatch.setattr("verdict.workbench.app.judge_results", _fake_judge_results)
    monkeypatch.setenv("WORKBENCH_BATCH_MAX_TASKS", "5")
    with _client(tmp_path, monkeypatch) as client:
        monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
        _create_agent(client)
        assert client.post("/api/suites/import", json=_recipe_suite_payload()).status_code == 201

        # Unknown tier/task and over-limit batches are rejected.
        bad_tier = client.post(
            "/api/batches",
            json={"suite": "recipe-eval-suite", "agent_id": "recipe-agent", "tier": "nope"},
        )
        assert bad_tier.status_code == 400
        bad_task = client.post(
            "/api/batches",
            json={
                "suite": "recipe-eval-suite",
                "agent_id": "recipe-agent",
                "task_ids": ["nope"],
            },
        )
        assert bad_task.status_code == 400
        missing_suite = client.post(
            "/api/batches",
            json={"suite": "missing", "agent_id": "recipe-agent"},
        )
        assert missing_suite.status_code == 404

        started = client.post(
            "/api/batches",
            json={
                "suite": "recipe-eval-suite",
                "agent_id": "recipe-agent",
                "judge": True,
                "label": "full suite",
            },
        )
        assert started.status_code == 202, started.text
        job = started.json()
        assert job["total"] == 2
        assert job["judge"] is True

        finished = _wait_for_batch(client, job["id"])
        assert finished["status"] == "completed"
        assert finished["completed"] == 2
        assert finished["passed"] == 2
        assert finished["summary"]["judge_avg_5"] == 4.0
        assert finished["summary"]["pass_rate"] == 1.0
        assert {item["task_id"] for item in finished["results"]} == {"recipe-1", "recipe-2"}
        assert all(item["judge_score_5"] == 4.0 for item in finished["results"])

        # Deleting a completed batch record leaves its task runs intact.
        deleted = client.delete(f"/api/batches/{job['id']}")
        assert deleted.status_code == 200
        assert client.get(f"/api/batches/{job['id']}").status_code == 404
        assert len(client.get("/api/runs").json()["runs"]) == 2


def test_batch_task_limit_and_validation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_BATCH_MAX_TASKS", "1")
    _install_fake_http_agent(monkeypatch, {"answer": "Lentil."})
    with _client(tmp_path, monkeypatch) as client:
        _create_agent(client)
        assert client.post("/api/suites/import", json=_recipe_suite_payload()).status_code == 201
        too_many = client.post(
            "/api/batches",
            json={"suite": "recipe-eval-suite", "agent_id": "recipe-agent"},
        )
        assert too_many.status_code == 400
        assert "Batch limited to 1 tasks" in too_many.json()["detail"]
        missing_agent = client.post(
            "/api/batches",
            json={"suite": "recipe-eval-suite", "agent_id": "missing"},
        )
        assert missing_agent.status_code == 404


def test_summarize_result_prefers_headline_judge_metric() -> None:
    result = RunResult(
        suite="recipe-eval-suite",
        agent="http",
        task_id="recipe-1",
        trace=Trace(task_id="recipe-1", input={"message": "hi"}, output={"answer": "Lentil"}),
        metrics=[
            MetricResult(name="output_present", passed=True, score=1.0),
            MetricResult(name="judge_grounding", passed=None, score=0.4, metadata={"raw_score": 2}),
            MetricResult(
                name="plan_quality",
                passed=False,
                score=0.6,
                detail="overall 3.00/5 (threshold 3.5)",
                metadata={
                    "overall_5": 3.0,
                    "criteria": {"grounding": 2},
                    "rationales": {"grounding": "Budget mismatch."},
                    "model": "deepseek-flash",
                },
            ),
        ],
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
    )
    summary = summarize_result(result)
    assert summary["deterministic_passed"] is True
    assert summary["judge_score_5"] == 3.0
    assert summary["judge_passed"] is False
    assert summary["judge_criteria"] == {"grounding": 2}
    assert summary["passed"] is False

    # Custom headline metric names work via overall_5 metadata too.
    result.metrics[-1] = MetricResult(
        name="answer_quality",
        passed=True,
        score=0.8,
        metadata={"overall_5": 4.0, "criteria": {"accuracy": 4}},
    )
    custom = summarize_result(result)
    assert custom["judge_score_5"] == 4.0
    assert custom["judge_passed"] is True
    assert custom["passed"] is True


def test_update_agent_and_delete_run(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    _install_fake_http_agent(monkeypatch, {"answer": "Lentil soup"})
    client = _client(tmp_path, monkeypatch)
    _create_agent(client)

    updated = client.put(
        "/api/agents/recipe-agent",
        json={
            "name": "Recipe Agent v2",
            "base_url": "https://recipes-v2.example.test/eval",
            "stream": False,
            "auth_scheme": "",
            "api_key": "",
        },
    )
    assert updated.status_code == 200, updated.text
    agent = updated.json()["agent"]
    assert agent["name"] == "Recipe Agent v2"
    assert agent["base_url"] == "https://recipes-v2.example.test/eval"
    assert agent["stream"] is False
    assert agent["has_auth"] is True
    assert "api_key" not in agent
    stored = WorkbenchStorage(tmp_path).list_agents()[0]
    assert stored["api_key"] == "super-secret"

    cleared = client.put("/api/agents/recipe-agent", json={"clear_api_key": True})
    assert cleared.status_code == 200
    assert cleared.json()["agent"]["has_auth"] is False

    assert client.put("/api/agents/recipe-agent", json={"name": "  "}).status_code == 400
    assert (
        client.put("/api/agents/recipe-agent", json={"base_url": "ftp://nope"}).status_code
        == 400
    )
    assert client.put("/api/agents/missing", json={"name": "x"}).status_code == 404

    assert client.post("/api/suites/import", json=_recipe_suite_payload()).status_code == 201
    ran = client.post(
        "/api/runs",
        json={"task_id": "recipe-2", "suite": "recipe-eval-suite", "agent_id": "recipe-agent", "judge": False},
    )
    assert ran.status_code == 200
    run_id = ran.json()["id"]
    assert client.get("/api/runs").json()["runs"][0]["id"] == run_id

    deleted = client.delete(f"/api/runs/{run_id}")
    assert deleted.status_code == 200
    assert deleted.json()["success"] is True
    assert client.get(f"/api/runs/{run_id}").status_code == 404
    assert client.get("/api/runs").json()["runs"] == []
    assert client.delete(f"/api/runs/{run_id}").status_code == 404


def test_agent_scoping_filters_and_ownership(tmp_path: Path, monkeypatch) -> None:
    _install_fake_http_agent(monkeypatch, {"answer": "Lentil soup for everyone."})
    client = _client(tmp_path, monkeypatch)
    _create_agent(client, agent_id="recipe-agent")
    _create_agent(client, agent_id="other-agent")
    assert client.post("/api/suites/import", json=_recipe_suite_payload()).status_code == 201
    other_suite = {
        "agent_id": "other-agent",
        "name": "Other Suite",
        "tasks": [{"id": "other-1", "message": "Do other work."}],
    }
    assert client.post("/api/suites/import", json=other_suite).status_code == 201
    custom = client.post(
        "/api/tasks",
        json={"id": "recipe-custom", "agent_id": "recipe-agent", "message": "Custom recipe."},
    )
    assert custom.status_code == 201

    recipe_suites = client.get("/api/suites", params={"agent_id": "recipe-agent"}).json()["suites"]
    assert [item["id"] for item in recipe_suites] == ["recipe-eval-suite"]
    other_suites = client.get("/api/suites", params={"agent_id": "other-agent"}).json()["suites"]
    assert [item["id"] for item in other_suites] == ["other-suite"]

    recipe_tasks = client.get("/api/tasks", params={"agent_id": "recipe-agent"}).json()["tasks"]
    assert {item["id"] for item in recipe_tasks} == {"recipe-1", "recipe-2", "recipe-custom"}
    other_tasks = client.get("/api/tasks", params={"agent_id": "other-agent"}).json()["tasks"]
    assert {item["id"] for item in other_tasks} == {"other-1"}

    detail = client.get("/api/agents/recipe-agent")
    assert detail.status_code == 200
    stats = detail.json()["agent"]
    assert stats["suite_count"] == 1
    assert stats["task_count"] == 3
    agents = {item["id"]: item for item in client.get("/api/agents").json()["agents"]}
    assert agents["recipe-agent"]["task_count"] == 3
    assert agents["other-agent"]["task_count"] == 1

    # Cross-agent run/batch requests are rejected.
    mismatch = client.post(
        "/api/runs",
        json={
            "task_id": "recipe-2",
            "suite": "recipe-eval-suite",
            "agent_id": "other-agent",
            "judge": False,
        },
    )
    assert mismatch.status_code == 400
    assert "belongs to agent" in mismatch.json()["detail"]
    batch_mismatch = client.post(
        "/api/batches",
        json={"suite": "recipe-eval-suite", "agent_id": "other-agent"},
    )
    assert batch_mismatch.status_code == 400
    assert "not assigned to agent" in batch_mismatch.json()["detail"]

    ran = client.post(
        "/api/runs",
        json={
            "task_id": "recipe-2",
            "suite": "recipe-eval-suite",
            "agent_id": "recipe-agent",
            "judge": False,
        },
    )
    assert ran.status_code == 200
    recipe_runs = client.get("/api/runs", params={"agent_id": "recipe-agent"}).json()["runs"]
    other_runs = client.get("/api/runs", params={"agent_id": "other-agent"}).json()["runs"]
    assert len(recipe_runs) == 1
    assert other_runs == []
    assert client.get("/api/agents/missing").status_code == 404


def test_agent_public_metadata_and_owner_protection(tmp_path: Path, monkeypatch) -> None:
    _install_fake_http_agent(monkeypatch, {"answer": "Lentil soup for everyone."})
    client = _client(tmp_path, monkeypatch)
    config = client.get("/api/config").json()
    assert "admin_required" not in config
    assert client.get("/api/admin/verify").status_code == 404

    created = client.post(
        "/api/agents/submit",
        json={
            "id": "public-agent",
            "name": "Public Agent",
            "base_url": "https://public.example.test/eval",
            "description": "A public demo agent.",
            "website_url": "https://public.example.test",
        },
    )
    assert created.status_code == 201, created.text
    payload = created.json()
    owner_token = payload["owner_token"]
    owner_headers = {"X-Agent-Owner-Tokens": owner_token}
    agent = payload["agent"]
    assert agent["description"] == "A public demo agent."
    assert agent["website_url"] == "https://public.example.test"
    assert "owner_token_hash" not in agent

    bad_site = client.post(
        "/api/agents/submit",
        json={"id": "bad-site", "name": "Bad", "base_url": "https://x.test", "website_url": "ftp://nope"},
    )
    assert bad_site.status_code == 400

    # The old admin-only create endpoint is gone; every agent is created through submit.
    legacy = client.post(
        "/api/agents",
        json={"id": "legacy", "name": "Legacy", "base_url": "https://x.test"},
    )
    assert legacy.status_code == 405

    # Mutations require the owner token.
    assert client.put("/api/agents/public-agent", json={"description": "No auth"}).status_code == 401
    updated = client.put(
        "/api/agents/public-agent",
        headers=owner_headers,
        json={"description": "Updated description", "website_url": "https://public.example.test/docs"},
    )
    assert updated.status_code == 200
    assert updated.json()["agent"]["website_url"] == "https://public.example.test/docs"

    # Populate a run and verify public directory stats.
    suite = _recipe_suite_payload()
    suite["agent_id"] = "public-agent"
    assert client.post("/api/suites/import", json=suite).status_code == 401
    assert client.post("/api/suites/import", headers=owner_headers, json=suite).status_code == 201
    ran = client.post(
        "/api/runs",
        json={
            "task_id": "recipe-2",
            "suite": "recipe-eval-suite",
            "agent_id": "public-agent",
            "judge": False,
        },
    )
    assert ran.status_code == 200
    listing = client.get("/api/agents").json()["agents"]
    public = next(item for item in listing if item["id"] == "public-agent")
    assert public["run_count"] == 1
    assert public["passed_runs"] == 1
    assert public["pass_rate"] == 1.0
    assert public["judge_avg_5"] is None

    # Reads and judge-free single runs stay public. Judge scoring, tests, deletions, and batches
    # require the owner token.
    assert client.get("/api/agents").status_code == 200
    assert client.get("/api/tasks", params={"agent_id": "public-agent"}).status_code == 200
    assert client.get("/api/runs", params={"agent_id": "public-agent"}).status_code == 200
    public_run = client.post(
        "/api/runs",
        json={
            "task_id": "recipe-2",
            "suite": "recipe-eval-suite",
            "agent_id": "public-agent",
            "judge": False,
        },
    )
    assert public_run.status_code == 200
    judged_run = client.post(
        "/api/runs",
        json={
            "task_id": "recipe-2",
            "suite": "recipe-eval-suite",
            "agent_id": "public-agent",
            "judge": True,
        },
    )
    assert judged_run.status_code == 401
    run_id = client.get("/api/runs", params={"agent_id": "public-agent"}).json()["runs"][0]["id"]
    assert client.delete(f"/api/runs/{run_id}").status_code == 401
    assert client.post("/api/agents/public-agent/test").status_code == 401
    assert (
        client.post(
            "/api/batches",
            json={"suite": "recipe-eval-suite", "agent_id": "public-agent"},
        ).status_code
        == 401
    )
    assert client.get("/api/agents/public-agent/verify-owner").status_code == 401
    assert (
        client.get(
            "/api/agents/public-agent/verify-owner",
            headers=owner_headers,
        ).status_code
        == 200
    )


def test_public_submission_owner_token_flow(tmp_path: Path, monkeypatch) -> None:
    _install_fake_http_agent(
        monkeypatch, {"response_type": "plan", "answer": "Lentil soup for everyone."}
    )
    monkeypatch.setattr("verdict.workbench.app.judge_results", _fake_judge_results)
    client = _client(tmp_path, monkeypatch)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")

    submitted = client.post(
        "/api/agents/submit",
        json={
            "id": "submitted-agent",
            "name": "Submitted Agent",
            "description": "Publicly submitted.",
            "website_url": "https://submitted.example.test",
            "base_url": "https://submitted.example.test/eval",
        },
    )
    assert submitted.status_code == 201, submitted.text
    payload = submitted.json()
    assert payload["owner_token_once"] is True
    owner_token = payload["owner_token"]
    assert owner_token.startswith("vo_")
    agent = payload["agent"]
    assert agent["id"] == "submitted-agent"
    assert "owner_token_hash" not in agent
    assert "owner_token" not in agent
    raw = WorkbenchStorage(tmp_path).get("agent", "submitted-agent")
    assert raw is not None
    assert raw["owner_token_hash"] != owner_token
    assert owner_token not in json.dumps(raw)

    # Public reads work without credentials.
    assert client.get("/api/agents/submitted-agent").status_code == 200
    assert client.get("/api/tasks", params={"agent_id": "submitted-agent"}).status_code == 200

    owner_headers = {"X-Agent-Owner-Tokens": owner_token}
    # Owner-token verification endpoint used by the "Use Owner Token" UI.
    assert client.get("/api/agents/submitted-agent/verify-owner").status_code == 401
    assert (
        client.get(
            "/api/agents/submitted-agent/verify-owner",
            headers={"X-Agent-Owner-Tokens": "vo_wrong"},
        ).status_code
        == 401
    )
    verified = client.get("/api/agents/submitted-agent/verify-owner", headers=owner_headers)
    assert verified.status_code == 200
    assert verified.json() == {"ok": True, "agent_id": "submitted-agent"}
    assert client.get("/api/agents/missing-agent/verify-owner", headers=owner_headers).status_code == 404
    updated = client.put(
        "/api/agents/submitted-agent",
        headers=owner_headers,
        json={"description": "Updated by owner"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["agent"]["description"] == "Updated by owner"

    # Missing/wrong owner token is rejected.
    assert client.put("/api/agents/submitted-agent", json={"description": "x"}).status_code == 401
    assert (
        client.put(
            "/api/agents/submitted-agent",
            headers={"X-Agent-Owner-Tokens": "vo_wrong"},
            json={"description": "x"},
        ).status_code
        == 401
    )

    # Owner can import suites, add custom tasks, and start batches for their own agent.
    suite = _recipe_suite_payload()
    suite["agent_id"] = "submitted-agent"
    assert client.post("/api/suites/import", json=suite).status_code == 401
    imported = client.post("/api/suites/import", headers=owner_headers, json=suite)
    assert imported.status_code == 201, imported.text
    custom = client.post(
        "/api/tasks",
        headers=owner_headers,
        json={"id": "owner-task", "agent_id": "submitted-agent", "message": "Own task."},
    )
    assert custom.status_code == 201
    assert (
        client.post(
            "/api/tasks",
            json={"id": "owner-task-2", "agent_id": "submitted-agent", "message": "No auth."},
        ).status_code
        == 401
    )
    ran = client.post(
        "/api/runs",
        json={
            "task_id": "recipe-2",
            "suite": "recipe-eval-suite",
            "agent_id": "submitted-agent",
            "judge": False,
        },
    )
    assert ran.status_code == 200
    run_id = ran.json()["id"]

    # Public visitors get judge-free runs; judge scoring needs the agent owner token.
    public_judge = client.post(
        "/api/runs",
        json={
            "task_id": "recipe-2",
            "suite": "recipe-eval-suite",
            "agent_id": "submitted-agent",
            "judge": True,
        },
    )
    assert public_judge.status_code == 401
    owner_judge = client.post(
        "/api/runs",
        headers=owner_headers,
        json={
            "task_id": "recipe-2",
            "suite": "recipe-eval-suite",
            "agent_id": "submitted-agent",
            "judge": True,
        },
    )
    assert owner_judge.status_code == 200, owner_judge.text
    assert owner_judge.json()["judge"] is True
    assert owner_judge.json()["summary"]["judge_score_5"] == 4.0

    assert client.delete(f"/api/runs/{run_id}").status_code == 401
    assert client.delete(f"/api/runs/{run_id}", headers=owner_headers).status_code == 200

    # Browser sends all stored tokens as a comma-separated header; a matching one is enough.
    multi = client.put(
        "/api/agents/submitted-agent",
        headers={"X-Agent-Owner-Tokens": f"vo_wrong,{owner_token}"},
        json={"description": "Updated with multi-token header"},
    )
    assert multi.status_code == 200, multi.text
    assert multi.json()["agent"]["description"] == "Updated with multi-token header"

    # Owner token cannot manage another agent or import into another agent.
    other_agent = client.post(
        "/api/agents/submit",
        json={
            "id": "other-owned",
            "name": "Other Owned",
            "base_url": "https://other.example.test/eval",
        },
    )
    assert other_agent.status_code == 201, other_agent.text
    assert (
        client.put(
            "/api/agents/other-owned",
            headers=owner_headers,
            json={"description": "hijack"},
        ).status_code
        == 401
    )
    other_suite = _recipe_suite_payload()
    other_suite["agent_id"] = "other-owned"
    assert (
        client.post("/api/suites/import", headers=owner_headers, json=other_suite).status_code
        == 401
    )

    # Owner can delete their own agent.
    assert client.delete("/api/agents/submitted-agent").status_code == 401
    assert client.delete("/api/agents/submitted-agent", headers=owner_headers).status_code == 200
    assert client.get("/api/agents/submitted-agent").status_code == 404
    assert client.get("/api/agents/submitted-agent/verify-owner", headers=owner_headers).status_code == 404


def test_owner_token_is_rate_limited_and_batches_stay_concurrency_safe(
    tmp_path: Path, monkeypatch
) -> None:
    import asyncio

    monkeypatch.setenv("WORKBENCH_BATCHES_PER_HOUR", "1")

    class _SlowHttpAgent:
        name = "http"

        def __init__(self, base_url: str, **kwargs) -> None:
            return None

        async def aclose(self) -> None:
            return None

        async def run(self, task) -> Trace:
            await asyncio.sleep(1.0)
            return Trace(
                task_id=task.id,
                input=task.input,
                output={"answer": "Lentil soup for everyone."},
                expected=task.expected,
                latency_ms=1000,
            )

    monkeypatch.setattr("verdict.workbench.app.HttpAgent", _SlowHttpAgent)
    run_payload = {
        "task_id": "recipe-2",
        "suite": "recipe-eval-suite",
        "agent_id": "recipe-agent",
        "judge": False,
    }
    batch_payload = {"suite": "recipe-eval-suite", "agent_id": "recipe-agent", "tier": "smoke"}
    with _client(tmp_path, monkeypatch, per_ip=1) as client:
        submitted = client.post(
            "/api/agents/submit",
            json={
                "id": "recipe-agent",
                "name": "Recipe Agent",
                "base_url": "https://recipes.example.test/eval",
            },
        )
        assert submitted.status_code == 201, submitted.text
        auth = {"X-Agent-Owner-Tokens": submitted.json()["owner_token"]}
        assert (
            client.post("/api/suites/import", headers=auth, json=_recipe_suite_payload()).status_code
            == 201
        )

        # Owner tokens do not bypass the hourly per-IP run limit.
        assert client.post("/api/runs", headers=auth, json=run_payload).status_code == 200
        blocked = client.post("/api/runs", headers=auth, json=run_payload)
        assert blocked.status_code == 429
        assert "Run limit reached" in blocked.json()["detail"]

        # Batches always require the owner token.
        assert client.post("/api/batches", json=batch_payload).status_code == 401
        first = client.post("/api/batches", headers=auth, json=batch_payload)
        assert first.status_code == 202, first.text
        # One active batch at a time, even for owners.
        busy = client.post("/api/batches", headers=auth, json=batch_payload)
        assert busy.status_code == 429
        assert "already in progress" in busy.json()["detail"]
        finished = _wait_for_batch(client, first.json()["id"])
        assert finished["status"] == "completed"
        # Hourly limits still apply to owners.
        second = client.post("/api/batches", headers=auth, json=batch_payload)
        assert second.status_code == 429
        assert "Batch limit reached" in second.json()["detail"]

def test_public_stats_follow_latest_full_suite_batch(tmp_path: Path, monkeypatch) -> None:
    with _client(tmp_path, monkeypatch) as client:
        _create_agent(client)
        assert (
            client.post("/api/suites/import", json=_recipe_suite_payload()).status_code == 201
        )

        # A single failed run before any batch: fall back to all runs.
        _install_fake_http_agent(monkeypatch, lambda task: {"answer": "plain"})
        ran = client.post(
            "/api/runs",
            json={
                "task_id": "recipe-1",
                "suite": "recipe-eval-suite",
                "agent_id": "recipe-agent",
                "judge": False,
            },
        )
        assert ran.status_code == 200, ran.text
        stats = client.get("/api/agents/recipe-agent").json()["agent"]
        assert stats["stats_basis"] == "all_runs"
        assert stats["run_count"] == 1
        assert stats["passed_runs"] == 0
        assert stats["pass_rate"] == 0.0
        assert stats["total_run_count"] == 1
        assert stats["latest_batch_id"] is None
        assert stats["previous_full_batch"] is None

        # A full-suite batch becomes the headline and ignores the old failed run.
        _install_fake_http_agent(
            monkeypatch, lambda task: {"answer": f"lentil bowl for {task.id}"}
        )
        started = client.post(
            "/api/batches",
            json={"suite": "recipe-eval-suite", "agent_id": "recipe-agent"},
        )
        assert started.status_code == 202, started.text
        full = _wait_for_batch(client, started.json()["id"])
        assert full["status"] == "completed"
        assert full["passed"] == 2
        stats = client.get("/api/agents/recipe-agent").json()["agent"]
        assert stats["stats_basis"] == "latest_full_batch"
        assert stats["run_count"] == 2
        assert stats["passed_runs"] == 2
        assert stats["pass_rate"] == 1.0
        assert stats["total_run_count"] == 3
        assert stats["latest_batch_id"] == full["id"]
        assert stats["previous_full_batch"] is None

        # A smoke tier (partial) batch does not replace the full-suite headline.
        time.sleep(0.1)
        smoke = client.post(
            "/api/batches",
            json={
                "suite": "recipe-eval-suite",
                "agent_id": "recipe-agent",
                "tier": "smoke",
            },
        )
        assert smoke.status_code == 202, smoke.text
        smoke_job = _wait_for_batch(client, smoke.json()["id"])
        assert smoke_job["passed"] == 1
        stats = client.get("/api/agents/recipe-agent").json()["agent"]
        assert stats["stats_basis"] == "latest_full_batch"
        assert stats["latest_batch_id"] == full["id"]
        assert stats["run_count"] == 2
        assert stats["passed_runs"] == 2
        assert stats["total_run_count"] == 4

        # A newer full-suite batch is the new headline even when it scores lower.
        time.sleep(0.1)
        _install_fake_http_agent(
            monkeypatch,
            lambda task: {"answer": "lentil" if task.id == "recipe-1" else "plain"},
        )
        started_second = client.post(
            "/api/batches",
            json={"suite": "recipe-eval-suite", "agent_id": "recipe-agent"},
        )
        assert started_second.status_code == 202, started_second.text
        second = _wait_for_batch(client, started_second.json()["id"])
        assert second["passed"] == 1
        stats = client.get("/api/agents/recipe-agent").json()["agent"]
        assert stats["run_count"] == 2
        assert stats["passed_runs"] == 1
        assert stats["pass_rate"] == 0.5
        assert stats["total_run_count"] == 6
        assert stats["latest_batch_id"] == second["id"]
        previous = stats["previous_full_batch"]
        assert previous is not None
        assert previous["id"] == full["id"]
        assert previous["run_count"] == 2
        assert previous["passed_runs"] == 2
        assert previous["pass_rate"] == 1.0
        assert previous["judge_avg_5"] is None
