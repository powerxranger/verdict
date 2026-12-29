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
