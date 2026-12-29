"""Tests for the Roamly Eval Workbench FastAPI backend."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from verdict.metrics import metric
from verdict.schemas import Step, Trace
from verdict.workbench.app import create_app


def _plan_output(task, *, response_type: str = "plan") -> dict:
    expected = task.expected or {}
    days = int(expected.get("days") or 3)
    destinations = expected.get("destinations") or ["Rome"]
    title = ", ".join(str(item) for item in destinations)
    plan = {
        "destination_title": title,
        "overview_summary": f"A {days}-day trip to {title}.",
        "estimated_budget": "$1,800 total",
        "flights": {"summary": "Direct flight options available", "duration": "2h"},
        "hotels": [{"name": "Hotel Example", "tier": "Boutique"}],
        "itinerary_days": [
            {"day_number": index, "title": f"Day {index} in {title}"}
            for index in range(1, days + 1)
        ],
        "weather": {"forecast_summary": "Mild and sunny", "packing_list": ["sneakers"]},
        "recommendations": ["Book tickets ahead"],
        "followup_suggestions": ["Add a day trip"],
    }
    return {
        "success": True,
        "thread_id": "thread-test",
        "response_type": response_type,
        "query": str(task.input.get("message") or ""),
        "answer": f"Here is your complete {days}-day plan for {title} with local food and sights.",
        "plan": plan if response_type == "plan" else None,
        "destination": title,
        "flight_results": "",
        "hotel_results": "",
        "weather_results": "",
        "itinerary": "",
        "followup_suggestions": ["Add a day trip"],
        "image_query": None,
        "image_kind": "none",
        "llm_calls": 6,
    }


class _FakeAgent:
    name = "roamly"

    def __init__(self, *args, **kwargs) -> None:
        self.kwargs = kwargs

    async def aclose(self) -> None:
        return None

    async def run(self, task) -> Trace:
        return Trace(
            task_id=task.id,
            input=task.input,
            output=_plan_output(task),
            expected=task.expected,
            steps=[
                Step(
                    name="router",
                    status="ok",
                    metadata={
                        "intent_type": "new_trip",
                        "destination": "Rome",
                        "elapsed_ms": 120,
                    },
                ),
                Step(name="itinerary", status="ok", metadata={"elapsed_ms": 900}),
            ],
            latency_ms=1200,
            cost_usd=0.012,
            metadata={
                "response_type": "plan",
                "llm_calls": 6,
                "usage": {"model": "deepseek-flash", "prompt_tokens": 100, "completion_tokens": 50},
            },
        )


class _FakeJudge:
    def __init__(self, *, model=None, threshold=3.5, **kwargs) -> None:
        self.model = model or "fake-judge"
        self.threshold = threshold

    async def aclose(self) -> None:
        return None


async def _fake_judge_results(results, judge, *, concurrency=2) -> None:
    # A higher threshold gets a failing score so comparison tests can see a regression.
    overall = 4.0 if judge.threshold <= 4.0 else 3.0
    for result in results:
        if isinstance(result.trace.output, dict) and result.trace.output.get("response_type") == "plan":
            result.metrics.append(
                metric(
                    "plan_quality",
                    passed=overall >= judge.threshold,
                    score=overall / 5.0,
                    detail=f"overall {overall:.2f}/5 (threshold {judge.threshold:.1f})",
                    metadata={
                        "overall_5": overall,
                        "threshold": judge.threshold,
                        "criteria": {"itinerary_quality": int(overall)},
                        "rationales": {"itinerary_quality": "Solid plan."},
                        "model": judge.model,
                    },
                )
            )


def _client(tmp_path: Path, monkeypatch, **limits) -> TestClient:
    monkeypatch.setenv("WORKBENCH_RUNS_PER_HOUR", str(limits.get("per_ip", 10)))
    monkeypatch.setenv("WORKBENCH_GLOBAL_RUNS_PER_HOUR", str(limits.get("global_limit", 20)))
    monkeypatch.setenv("WORKBENCH_MAX_CONCURRENT_RUNS", str(limits.get("concurrent", 1)))
    app = create_app(data_dir=tmp_path)
    return TestClient(app)


def test_list_tasks_returns_roamly_suite(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    response = client.get("/api/tasks")
    assert response.status_code == 200
    payload = response.json()
    assert payload["suite"] == "roamly"
    ids = {task["id"] for task in payload["tasks"]}
    assert len(ids) == 47
    assert "rome-weekend-3d" in ids
    assert "seville-budget-4d" in ids
    assert "paris-spring-5d" in payload["tiers"]["smoke"]
    assert all(task["custom"] is False for task in payload["tasks"])
    public_samples = {
        task["id"] for task in payload["tasks"] if task["metadata"].get("public_sample") is True
    }
    assert public_samples == {
        "paris-spring-5d",
        "thailand-island-hop-10d",
        "japan-cherry-blossoms-7d",
        "jaipur-long-weekend-3d",
    }


def test_add_list_and_delete_custom_task(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    created = client.post(
        "/api/tasks",
        json={
            "id": "My Test Task",
            "message": "Plan a 2-day trip from Paris to Lyon with food markets.",
            "expected": {"days": 2, "destinations": ["Lyon"]},
            "metadata": {"notes": "added from UI"},
        },
    )
    assert created.status_code == 201
    task = created.json()["task"]
    assert task["id"] == "my-test-task"
    assert task["custom"] is True
    assert task["expected"]["response_type"] == "plan"
    assert task["metadata"]["category"] == "custom"

    duplicate = client.post(
        "/api/tasks",
        json={"id": "my-test-task", "message": "Another task"},
    )
    assert duplicate.status_code == 409

    invalid = client.post("/api/tasks", json={"id": "empty", "message": "   "})
    assert invalid.status_code == 400

    listed = client.get("/api/tasks").json()["tasks"]
    assert any(item["id"] == "my-test-task" and item["custom"] for item in listed)
    # Persisted to disk in the workbench data directory.
    stored = json.loads((tmp_path / "custom_tasks.json").read_text(encoding="utf-8"))
    assert stored[0]["id"] == "my-test-task"

    deleted = client.delete("/api/tasks/my-test-task")
    assert deleted.status_code == 200
    assert not any(item["id"] == "my-test-task" for item in client.get("/api/tasks").json()["tasks"])
    assert client.delete("/api/tasks/rome-weekend-3d").status_code == 404


def test_run_task_saves_history_and_compare(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("verdict.workbench.app.RoamlyAgent", _FakeAgent)
    monkeypatch.setattr("verdict.workbench.app.PlanJudge", _FakeJudge)
    monkeypatch.setattr("verdict.workbench.app.judge_results", _fake_judge_results)
    client = _client(tmp_path, monkeypatch)

    first = client.post(
        "/api/runs",
        json={"task_id": "rome-weekend-3d", "judge": True, "label": "baseline"},
    )
    assert first.status_code == 200
    record = first.json()
    assert record["task_id"] == "rome-weekend-3d"
    assert record["label"] == "baseline"
    assert record["summary"]["deterministic_passed"] is True
    assert record["summary"]["judge_score_5"] == 4.0
    assert record["summary"]["judge_passed"] is True
    assert record["summary"]["passed"] is True
    assert record["result"]["trace"]["steps"][0]["name"] == "router"
    metric_names = {item["name"] for item in record["result"]["metrics"]}
    assert "plan_quality" in metric_names
    assert (tmp_path / "runs" / f"{record['id']}.json").exists()

    second = client.post(
        "/api/runs",
        json={
            "task_id": "rome-weekend-3d",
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
    detail = client.get(f"/api/runs/{record['id']}")
    assert detail.status_code == 200
    assert detail.json()["label"] == "baseline"

    compared = client.get(
        "/api/compare",
        params={"baseline": record["id"], "candidate": candidate["id"]},
    )
    assert compared.status_code == 200
    payload = compared.json()
    assert payload["report"]["regressions"] == 1
    assert payload["report"]["task_changes"][0]["change"] == "regression"
    assert payload["report"]["split_deltas"]
    assert payload["candidate"]["summary"]["judge_passed"] is False

    assert client.get("/api/runs/missing-run").status_code == 404
    assert client.get(
        "/api/compare", params={"baseline": "missing", "candidate": candidate["id"]}
    ).status_code == 404


def test_run_rate_limit_per_ip(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("verdict.workbench.app.RoamlyAgent", _FakeAgent)
    client = _client(tmp_path, monkeypatch, per_ip=1)
    first = client.post(
        "/api/runs",
        json={"task_id": "rome-weekend-3d", "judge": False},
    )
    assert first.status_code == 200
    second = client.post(
        "/api/runs",
        json={"task_id": "rome-weekend-3d", "judge": False},
    )
    assert second.status_code == 429
    assert "Run limit reached" in second.json()["detail"]


def test_config_reports_limits_and_judge_availability(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setenv("WORKBENCH_MAX_CUSTOM_TASKS", "7")
    monkeypatch.setenv("WORKBENCH_MAX_TASK_CHARS", "500")
    client = _client(tmp_path, monkeypatch, per_ip=7, global_limit=19)
    payload = client.get("/api/config").json()
    assert payload["suite"] == "roamly"
    assert payload["judge_available"] is True
    assert payload["limits"]["runs_per_hour_per_ip"] == 7
    assert payload["limits"]["runs_per_hour_global"] == 19
    assert payload["limits"]["max_custom_tasks"] == 7

    too_long = client.post(
        "/api/tasks",
        json={"id": "too-long", "message": "x" * 501},
    )
    assert too_long.status_code == 400
    assert "max 500 characters" in too_long.json()["detail"]


def test_agent_crud_hides_secrets_and_cannot_delete_roamly(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    listed = client.get("/api/agents")
    assert listed.status_code == 200
    agents = listed.json()["agents"]
    assert agents[0]["id"] == "roamly"
    assert agents[0]["built_in"] is True
    assert agents[0]["stream"] is True
    assert "api_key" not in agents[0]

    invalid = client.post("/api/agents", json={"name": "Bad", "base_url": "ftp://nope"})
    assert invalid.status_code == 400

    created = client.post(
        "/api/agents",
        json={
            "id": "Recipe Agent",
            "name": "Recipe Agent",
            "base_url": "https://recipes.example.test/evaluate",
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

    # Secret is persisted server-side, browser never receives it.
    stored = json.loads((tmp_path / "agents.json").read_text(encoding="utf-8"))
    assert stored[0]["api_key"] == "super-secret"
    assert stored[0]["stream"] is True

    duplicate = client.post(
        "/api/agents",
        json={"id": "recipe-agent", "name": "Again", "base_url": "https://recipes.example.test"},
    )
    assert duplicate.status_code == 409

    assert client.delete("/api/agents/roamly").status_code == 404
    assert client.delete("/api/agents/recipe-agent").status_code == 200
    assert [item["id"] for item in client.get("/api/agents").json()["agents"]] == ["roamly"]


def test_agent_connection_test_uses_http_agent(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    calls: list[dict] = []

    class _FakeHttpAgent:
        def __init__(self, base_url: str, **kwargs) -> None:
            calls.append({"base_url": base_url, **kwargs})

        async def aclose(self) -> None:
            return None

        async def run(self, task) -> Trace:
            return Trace(
                task_id=task.id,
                input=task.input,
                output={"answer": "pong"},
                expected=task.expected,
                latency_ms=12,
            )

    monkeypatch.setattr("verdict.workbench.app.HttpAgent", _FakeHttpAgent)
    client = _client(tmp_path, monkeypatch)
    client.post(
        "/api/agents",
        json={
            "id": "recipe-agent",
            "name": "Recipe Agent",
            "base_url": "https://recipes.example.test/evaluate",
            "api_key": "super-secret",
            "stream": True,
        },
    )
    tested = client.post("/api/agents/recipe-agent/test")
    assert tested.status_code == 200
    payload = tested.json()
    assert payload["success"] is True
    assert payload["output"] == {"answer": "pong"}
    assert calls[0]["base_url"] == "https://recipes.example.test/evaluate"
    assert calls[0]["api_key"] == "super-secret"
    assert calls[0]["stream"] is True

    builtin = client.post("/api/agents/roamly/test")
    assert builtin.status_code == 200

    assert client.post("/api/agents/missing/test").status_code == 404


def test_run_with_custom_http_agent_uses_generic_suite(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    seen: list[dict] = []

    class _FakeHttpAgent:
        name = "http"

        def __init__(self, base_url: str, **kwargs) -> None:
            seen.append({"base_url": base_url, **kwargs})

        async def aclose(self) -> None:
            return None

        async def run(self, task) -> Trace:
            return Trace(
                task_id=task.id,
                input=task.input,
                output={"answer": "A vegetarian lentil curry.", "meta": {"servings": 2}},
                expected=task.expected,
                latency_ms=25,
                metadata={"base_url": "https://recipes.example.test/evaluate"},
            )

    monkeypatch.setattr("verdict.workbench.app.HttpAgent", _FakeHttpAgent)
    client = _client(tmp_path, monkeypatch)
    client.post(
        "/api/agents",
        json={
            "id": "recipe-agent",
            "name": "Recipe Agent",
            "base_url": "https://recipes.example.test/evaluate",
        },
    )
    client.post(
        "/api/tasks",
        json={
            "id": "recipe-task",
            "message": "Suggest a vegetarian dinner.",
            "expected": {
                "must_mention": ["lentil", "vegetarian"],
                "must_not_mention": ["beef"],
                "fields": {"meta.servings": 2},
            },
        },
    )

    ran = client.post(
        "/api/runs",
        json={"task_id": "recipe-task", "agent_id": "recipe-agent", "judge": True},
    )
    assert ran.status_code == 200
    record = ran.json()
    assert record["agent_id"] == "recipe-agent"
    assert record["agent_name"] == "Recipe Agent"
    assert record["judge"] is False
    assert record["suite"] == "custom"
    assert record["summary"]["passed"] is True
    metric_names = {item["name"] for item in record["result"]["metrics"]}
    assert {"output_present", "key_points_covered", "forbidden_terms_absent", "fields_match"} <= metric_names
    assert seen[0]["base_url"] == "https://recipes.example.test/evaluate"
    assert seen[0]["stream"] is False

    unknown = client.post(
        "/api/runs",
        json={"task_id": "recipe-task", "agent_id": "missing-agent", "judge": False},
    )
    assert unknown.status_code == 404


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
                "metadata": {"category": "dinner"},
            }
        ],
    }


def test_import_suite_and_run_with_generic_checks_and_judge(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    seen: list[dict] = []

    class _FakeHttpAgent:
        name = "http"

        def __init__(self, base_url: str, **kwargs) -> None:
            seen.append({"base_url": base_url, **kwargs})

        async def aclose(self) -> None:
            return None

        async def run(self, task) -> Trace:
            return Trace(
                task_id=task.id,
                input=task.input,
                output={
                    "response_type": "plan",
                    "answer": "A vegetarian lentil curry with rice.",
                },
                expected=task.expected,
                latency_ms=20,
            )

    monkeypatch.setattr("verdict.workbench.app.HttpAgent", _FakeHttpAgent)
    monkeypatch.setattr("verdict.workbench.app.judge_results", _fake_judge_results)
    client = _client(tmp_path, monkeypatch)

    imported = client.post("/api/suites/import", json=_recipe_suite_payload())
    assert imported.status_code == 201, imported.text
    suite = imported.json()["suite"]
    assert suite["id"] == "recipe-eval-suite"
    assert suite["task_count"] == 1
    assert suite["has_judge"] is True

    suites = client.get("/api/suites").json()["suites"]
    assert {item["id"] for item in suites} == {"roamly", "recipe-eval-suite"}

    tasks = client.get("/api/tasks").json()["tasks"]
    imported_task = next(item for item in tasks if item["id"] == "recipe-1")
    assert imported_task["suite"] == "recipe-eval-suite"
    assert imported_task["ref"] == "recipe-eval-suite:recipe-1"
    assert imported_task["imported"] is True
    assert imported_task["tier_tags"] == ["smoke"]

    client.post(
        "/api/agents",
        json={
            "id": "recipe-agent",
            "name": "Recipe Agent",
            "base_url": "https://recipes.example.test/eval",
        },
    )
    ran = client.post(
        "/api/runs",
        json={
            "task_id": "recipe-1",
            "suite": "recipe-eval-suite",
            "agent_id": "recipe-agent",
            "judge": True,
        },
    )
    assert ran.status_code == 200, ran.text
    record = ran.json()
    assert record["task_suite"] == "recipe-eval-suite"
    assert record["suite"] == "recipe-eval-suite"
    assert record["judge"] is True
    assert record["summary"]["deterministic_passed"] is True
    assert record["summary"]["judge_score_5"] == 4.0
    metric_names = {item["name"] for item in record["result"]["metrics"]}
    assert {"output_present", "answer_present", "key_ingredient"} <= metric_names
    assert "plan_quality" in metric_names
    assert seen[0]["base_url"] == "https://recipes.example.test/eval"

    deleted = client.delete("/api/suites/recipe-eval-suite")
    assert deleted.status_code == 200
    assert client.delete("/api/suites/roamly").status_code == 404
    assert all(
        item["id"] != "recipe-1" for item in client.get("/api/tasks").json()["tasks"]
    )


def test_import_suite_validation_errors(tmp_path: Path, monkeypatch) -> None:
    client = _client(tmp_path, monkeypatch)
    base = _recipe_suite_payload()

    reserved = client.post("/api/suites/import", json={**base, "name": "roamly"})
    assert reserved.status_code == 400

    no_tasks = client.post("/api/suites/import", json={"name": "empty", "tasks": []})
    assert no_tasks.status_code == 400

    bad_check = _recipe_suite_payload()
    bad_check["tasks"][0]["expected"]["checks"] = [{"name": "x", "type": "nope"}]
    assert client.post("/api/suites/import", json=bad_check).status_code == 400

    duplicate = _recipe_suite_payload()
    duplicate["tasks"].append(dict(duplicate["tasks"][0]))
    assert client.post("/api/suites/import", json=duplicate).status_code == 400

    bad_judge = _recipe_suite_payload()
    bad_judge["judge"] = {"criteria": [], "system_prompt": ""}
    assert client.post("/api/suites/import", json=bad_judge).status_code == 400

    bad_custom_task = client.post(
        "/api/tasks",
        json={
            "id": "bad-check-task",
            "message": "Do something",
            "expected": {"checks": [{"name": "x", "type": "unsupported"}]},
        },
    )
    assert bad_custom_task.status_code == 400
