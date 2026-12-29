"""Tests for the Roamly AI agent adapter and deterministic suite."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from verdict.agents.roamly import RoamlyAgent, _sum_usage
from verdict.cli import app
from verdict.report import write_jsonl
from verdict.schemas import MetricResult, RunResult, Step, Task, Trace
from verdict.suites.roamly import RoamlySuite

TASKS_PATH = Path(__file__).resolve().parents[1] / "data" / "roamly" / "tasks.json"


def _plan_result(
    *,
    days: int = 3,
    title: str = "Rome, Italy",
    answer: str = "Here is your complete 3-day Rome itinerary with art, ruins, and pasta.",
    response_type: str = "plan",
) -> dict:
    plan = {
        "destination_title": title,
        "overview_summary": f"A {days}-day trip to {title}.",
        "estimated_budget": "$1,800 total",
        "flights": {"summary": "Direct flight options available", "duration": "2h"},
        "hotels": [{"name": "Hotel Artemide", "tier": "mid-range"}],
        "itinerary_days": [
            {"day_number": index, "title": f"Day {index} in {title}"}
            for index in range(1, days + 1)
        ],
        "weather": {"forecast_summary": "Mild and sunny", "packing_list": ["sneakers"]},
        "recommendations": ["Book Colosseum tickets ahead"],
        "followup_suggestions": ["Add a day trip to Tivoli"],
    }
    return {
        "success": True,
        "thread_id": "thread-1",
        "response_type": response_type,
        "query": "Plan a trip",
        "answer": answer,
        "plan": plan if response_type == "plan" else None,
        "destination": title,
        "flight_results": "",
        "hotel_results": "",
        "weather_results": "",
        "itinerary": "",
        "followup_suggestions": ["Add a day trip to Tivoli"],
        "image_query": None,
        "image_kind": "none",
        "llm_calls": 6,
    }


def _conversation_result(
    answer: str = "Happy to help! Which city will you fly from, and how many days are you staying?",
) -> dict:
    return {
        "success": True,
        "thread_id": "thread-42",
        "response_type": "conversation",
        "query": "Plan a trip",
        "answer": answer,
        "plan": None,
        "destination": "Tokyo & Kyoto, Japan",
        "flight_results": "",
        "hotel_results": "",
        "weather_results": "",
        "itinerary": "",
        "followup_suggestions": [],
        "image_query": None,
        "image_kind": "none",
        "llm_calls": 1,
    }


def _sse(events: list[dict]) -> bytes:
    return "".join(f"data: {json.dumps(event)}\n\n" for event in events).encode("utf-8")


def _plan_events(result: dict) -> list[dict]:
    """Stream events shaped like the current two-lane Roamly backend."""
    return [
        {"event": "start", "thread_id": result.get("thread_id", "thread-1")},
        {"event": "node_start", "node": "router"},
        {"event": "node_complete", "node": "router", "intent_type": "new_trip"},
        {"event": "node_start", "node": "planning_quota"},
        {"event": "node_start", "node": "start_planning"},
        {"event": "node_start", "node": "flights"},
        {"event": "node_start", "node": "hotels"},
        {"event": "node_start", "node": "weather"},
        {"event": "node_start", "node": "essentials"},
        {"event": "node_complete", "node": "flights"},
        {"event": "node_complete", "node": "hotels"},
        {"event": "node_complete", "node": "essentials"},
        {"event": "node_complete", "node": "weather"},
        {"event": "node_start", "node": "itinerary"},
        {"event": "node_complete", "node": "itinerary"},
        {"event": "complete", "result": result},
    ]


def _transport(result: dict, *, events: list[dict] | None = None) -> httpx.MockTransport:
    stream_events = events or _plan_events(result)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/guest":
            return httpx.Response(
                200, json={"success": True, "user_id": "guest-1", "token": "guest-token"}
            )
        if request.url.path == "/api/travel/stream":
            assert request.headers["authorization"] == "Bearer guest-token"
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=_sse(stream_events),
            )
        if request.url.path == "/api/travel":
            return httpx.Response(200, json=result)
        return httpx.Response(404, json={"error": "not found"})

    return httpx.MockTransport(handler)


def test_roamly_agent_records_steps_from_stream() -> None:
    result = _plan_result(days=3)
    agent = RoamlyAgent(
        base_url="http://roamly.test",
        transport=_transport(result),
    )
    task = Task(id="rome", input={"message": "Plan 3 days in Rome"})

    trace = asyncio.run(agent.run(task))

    assert trace.output == result
    assert trace.expected is None
    assert [step.name for step in trace.steps] == [
        "router",
        "flights",
        "hotels",
        "essentials",
        "weather",
        "itinerary",
    ]
    assert all(step.status == "ok" for step in trace.steps)
    assert all(step.started_at is not None for step in trace.steps)
    assert all(step.finished_at is not None for step in trace.steps)
    assert trace.steps[0].metadata["intent_type"] == "new_trip"
    assert "turn" not in trace.steps[0].metadata
    assert trace.metadata["response_type"] == "plan"
    assert trace.metadata["llm_calls"] == 6
    assert trace.metadata["turns"] == 1
    assert trace.metadata["response_types"] == ["plan"]
    assert trace.latency_ms is not None and trace.latency_ms >= 0
    asyncio.run(agent.aclose())


def test_roamly_agent_pairs_node_start_and_complete_timing() -> None:
    agent = RoamlyAgent(base_url="http://roamly.test", transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    events = [
        {"event": "node_start", "node": "flights", "_elapsed_ms": 500},
        {"event": "node_start", "node": "hotels", "_elapsed_ms": 500},
        {"event": "node_complete", "node": "hotels", "_elapsed_ms": 2500},
        {"event": "node_complete", "node": "flights", "_elapsed_ms": 4000},
        {"event": "node_complete", "node": "itinerary", "_elapsed_ms": 9000},
    ]

    steps = agent._turn_steps(events, turn_offset=2.0, turn=2)
    by_name = {step.name: step for step in steps}

    assert by_name["flights"].started_at == 2.5
    assert by_name["flights"].finished_at == 6.0
    assert by_name["flights"].metadata["turn"] == 2
    assert by_name["hotels"].started_at == 2.5
    assert by_name["hotels"].finished_at == 4.5
    # A completion without a matching start keeps its completion time only.
    assert by_name["itinerary"].started_at is None
    assert by_name["itinerary"].finished_at == 11.0


def test_roamly_agent_records_usage_and_estimated_cost() -> None:
    result = _plan_result(days=3)
    result["usage"] = {
        "prompt_tokens": 10000,
        "completion_tokens": 2000,
        "cached_tokens": 1000,
        "llm_calls": 6,
        "model": "deepseek-flash",
        "by_node": {
            "itinerary": {"prompt_tokens": 6000, "completion_tokens": 1500}
        },
    }
    agent = RoamlyAgent(base_url="http://roamly.test", transport=_transport(result))

    trace = asyncio.run(
        agent.run(Task(id="rome", input={"message": "Plan 3 days in Rome"}))
    )

    assert trace.metadata["usage"]["prompt_tokens"] == 10000
    assert trace.metadata["usage"]["total_tokens"] == 12000
    assert trace.metadata["usage"]["by_node"]["itinerary"]["prompt_tokens"] == 6000
    # 9000 uncached * $0.30 + 1000 cached * $0.006 + 2000 output * $1.20 per 1M.
    assert trace.cost_usd == 0.005106
    asyncio.run(agent.aclose())


def test_sum_usage_merges_turns() -> None:
    merged = _sum_usage(
        [
            {
                "prompt_tokens": 100,
                "completion_tokens": 20,
                "cached_tokens": 0,
                "llm_calls": 1,
                "model": "deepseek-flash",
                "by_node": {"router": {"prompt_tokens": 100, "completion_tokens": 20}},
            },
            {
                "prompt_tokens": 200,
                "completion_tokens": 50,
                "cached_tokens": 10,
                "llm_calls": 6,
                "model": "deepseek-flash",
                "by_node": {
                    "itinerary": {"prompt_tokens": 200, "completion_tokens": 50}
                },
            },
        ]
    )
    assert merged is not None
    assert merged["prompt_tokens"] == 300
    assert merged["completion_tokens"] == 70
    assert merged["total_tokens"] == 370
    assert merged["llm_calls"] == 7
    assert merged["cached_tokens"] == 10
    assert merged["model"] == "deepseek-flash"
    assert merged["by_node"]["router"]["prompt_tokens"] == 100
    assert merged["by_node"]["itinerary"]["completion_tokens"] == 50
    assert _sum_usage([]) is None
    assert _sum_usage([None, "bad"]) is None


def test_roamly_agent_creates_fresh_guest_per_task() -> None:
    calls = {"guest": 0, "stream": 0}
    seen_auth: list[str] = []
    events = _plan_events(_plan_result())

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/guest":
            calls["guest"] += 1
            return httpx.Response(
                200,
                json={"success": True, "token": f"guest-token-{calls['guest']}"},
            )
        if request.url.path == "/api/travel/stream":
            calls["stream"] += 1
            seen_auth.append(request.headers["authorization"])
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=_sse(events),
            )
        return httpx.Response(404, json={"error": "not found"})

    agent = RoamlyAgent(
        base_url="http://roamly.test",
        transport=httpx.MockTransport(handler),
    )

    async def run_two() -> None:
        try:
            await agent.run(Task(id="a", input={"message": "Plan a"}))
            await agent.run(Task(id="b", input={"message": "Plan b"}))
        finally:
            await agent.aclose()

    asyncio.run(run_two())
    assert calls == {"guest": 2, "stream": 2}
    assert seen_auth == ["Bearer guest-token-1", "Bearer guest-token-2"]


def test_roamly_agent_reuses_explicit_token() -> None:
    calls = {"guest": 0, "stream": 0}
    seen_auth: list[str] = []
    events = _plan_events(_plan_result())

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/guest":
            calls["guest"] += 1
            return httpx.Response(200, json={"success": True, "token": "unused"})
        if request.url.path == "/api/travel/stream":
            calls["stream"] += 1
            seen_auth.append(request.headers["authorization"])
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=_sse(events),
            )
        return httpx.Response(404, json={"error": "not found"})

    agent = RoamlyAgent(
        base_url="http://roamly.test",
        token="static-token",
        transport=httpx.MockTransport(handler),
    )

    async def run_two() -> None:
        try:
            await agent.run(Task(id="a", input={"message": "Plan a"}))
            await agent.run(Task(id="b", input={"message": "Plan b"}))
        finally:
            await agent.aclose()

    asyncio.run(run_two())
    assert calls == {"guest": 0, "stream": 2}
    assert seen_auth == ["Bearer static-token", "Bearer static-token"]


def test_roamly_agent_multi_turn_uses_same_thread() -> None:
    seen_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/guest":
            return httpx.Response(200, json={"success": True, "token": "guest-token"})
        assert request.url.path == "/api/travel/stream"
        payload = json.loads(request.content)
        seen_payloads.append(payload)
        if len(seen_payloads) == 1:
            events = [
                {"event": "start", "thread_id": "thread-42"},
                {"event": "node_start", "node": "router"},
                {
                    "event": "node_complete",
                    "node": "router",
                    "intent_type": "needs_details",
                },
                {"event": "node_start", "node": "quick_reply"},
                {"event": "node_complete", "node": "quick_reply"},
                {"event": "complete", "result": _conversation_result()},
            ]
        else:
            events = _plan_events(
                _plan_result(
                    days=7,
                    title="Tokyo and Kyoto, Japan",
                    answer="Here is your complete 7-day Tokyo and Kyoto itinerary with food, temples, and cherry blossoms.",
                )
            )
            events[0]["thread_id"] = "thread-42"
            events[-1]["result"]["thread_id"] = "thread-42"
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse(events),
        )

    agent = RoamlyAgent(
        base_url="http://roamly.test",
        transport=httpx.MockTransport(handler),
    )
    task = Task(
        id="tokyo-clarify-then-plan",
        input={
            "message": "Plan a trip to Tokyo and Kyoto in late spring for two people.",
            "turns": [
                "Plan a trip to Tokyo and Kyoto in late spring for two people.",
                "We're flying from San Francisco for 7 days.",
            ],
        },
        expected={
            "response_type": "plan",
            "turn_response_types": ["conversation", "plan"],
            "days": 7,
            "destinations": ["Tokyo", "Kyoto"],
        },
    )

    trace = asyncio.run(agent.run(task))

    assert len(seen_payloads) == 2
    assert "thread_id" not in seen_payloads[0]
    assert seen_payloads[1]["thread_id"] == "thread-42"
    assert seen_payloads[1]["message"].startswith("We're flying from San Francisco")

    assert trace.output is not None and trace.output["response_type"] == "plan"
    assert trace.metadata["turns"] == 2
    assert trace.metadata["response_types"] == ["conversation", "plan"]
    assert trace.metadata["llm_calls"] == 7
    assert trace.steps[0].metadata["turn"] == 1
    assert any(step.name == "itinerary" and step.metadata["turn"] == 2 for step in trace.steps)

    suite = RoamlySuite(data_path=TASKS_PATH)
    metrics = {metric.name: metric for metric in suite.score(task, trace)}
    assert metrics["turn_sequence_ok"].passed is True
    assert metrics["itinerary_day_count"].passed is True
    assert metrics["destinations_covered"].passed is True

    asyncio.run(agent.aclose())


def test_roamly_agent_non_stream_mode() -> None:
    result = _plan_result(days=3)
    agent = RoamlyAgent(
        base_url="http://roamly.test",
        stream=False,
        transport=_transport(result),
    )

    trace = asyncio.run(agent.run(Task(id="rome", input={"message": "Plan 3 days in Rome"})))

    assert trace.output == result
    assert trace.steps == []
    assert trace.metadata["stream"] is False
    asyncio.run(agent.aclose())


def test_roamly_agent_records_errors_as_failed_trace() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/guest":
            return httpx.Response(200, json={"success": True, "token": "guest-token"})
        return httpx.Response(503, json={"error": "cold start"})

    agent = RoamlyAgent(
        base_url="http://roamly.test",
        transport=httpx.MockTransport(handler),
    )
    task = Task(
        id="rome",
        input={"message": "Plan 3 days in Rome"},
        expected={"response_type": "plan", "days": 3, "destinations": ["Rome"]},
    )

    trace = asyncio.run(agent.run(task))

    assert trace.output is None
    assert "HTTP 503" in trace.metadata["error"]
    assert trace.metadata["failed_turn"] == 1
    assert len(trace.steps) == 1
    assert trace.steps[0].status == "error"

    suite = RoamlySuite(data_path=TASKS_PATH)
    metrics = suite.score(task, trace)
    assert all(metric.passed is False for metric in metrics)
    assert {metric.name for metric in metrics} == {
        "response_type_ok",
        "answer_present",
        "plan_present",
        "itinerary_day_count",
        "destinations_covered",
        "plan_sections_complete",
        "final_night_at_return_city",
    }
    asyncio.run(agent.aclose())


def test_roamly_agent_error_on_second_turn_keeps_first_turn_steps() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/guest":
            return httpx.Response(200, json={"success": True, "token": "guest-token"})
        calls["n"] += 1
        if calls["n"] == 1:
            events = [
                {"event": "node_complete", "node": "router"},
                {"event": "node_complete", "node": "quick_reply"},
                {"event": "complete", "result": _conversation_result()},
            ]
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=_sse(events),
            )
        return httpx.Response(500, json={"error": "boom"})

    agent = RoamlyAgent(
        base_url="http://roamly.test",
        transport=httpx.MockTransport(handler),
    )
    task = Task(
        id="two-turns",
        input={"message": "first", "turns": ["first", "second"]},
        expected={"response_type": "plan", "turn_response_types": ["conversation", "plan"]},
    )

    trace = asyncio.run(agent.run(task))

    assert trace.output is None
    assert trace.metadata["failed_turn"] == 2
    assert trace.metadata["response_types"] == ["conversation"]
    assert [step.name for step in trace.steps] == ["router", "quick_reply", "roamly_request"]
    assert trace.steps[-1].status == "error"

    metrics = {
        metric.name: metric
        for metric in RoamlySuite(data_path=TASKS_PATH).score(task, trace)
    }
    assert metrics["turn_sequence_ok"].passed is False
    asyncio.run(agent.aclose())


def test_roamly_tasks_load_and_limit() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)

    tasks = suite.tasks()
    assert len(tasks) == 47
    assert len({task.id for task in tasks}) == 47
    assert tasks[0].id == "paris-spring-5d"
    public_samples = {
        task.id for task in tasks if task.metadata.get("public_sample") is True
    }
    assert public_samples == {
        "paris-spring-5d",
        "thailand-island-hop-10d",
        "japan-cherry-blossoms-7d",
        "jaipur-long-weekend-3d",
    }
    assert "message" in tasks[0].input
    assert len(suite.tasks(limit=3)) == 3

    categories: dict[str, int] = {}
    for task in tasks:
        category = str(task.metadata.get("category"))
        categories[category] = categories.get(category, 0) + 1
    assert categories["plan"] == 31
    assert categories["multi_turn"] == 8
    assert categories["conversation"] + categories["infeasible"] == 8

    india_tasks = [
        task
        for task in tasks
        if task.id.startswith(
            (
                "delhi-",
                "mumbai-",
                "bangalore-",
                "golden-triangle",
                "ladakh-",
                "kerala-",
                "jaipur-",
            )
        )
    ]
    assert len(india_tasks) == 10

    multi = next(task for task in tasks if task.id == "tokyo-clarify-then-plan")
    assert len(multi.input["turns"]) == 2
    assert multi.expected["turn_response_types"] == ["conversation", "plan"]


def test_roamly_suite_filters_by_task_tier_and_failed_ids() -> None:
    smoke = RoamlySuite(data_path=TASKS_PATH, tier="smoke").tasks()
    # File order is preserved.
    assert [task.id for task in smoke] == [
        "paris-spring-5d",
        "iceland-ring-road-6d",
        "clarify-missing-origin",
        "tokyo-clarify-then-plan",
    ]

    selected = RoamlySuite(
        data_path=TASKS_PATH,
        task_ids=["iceland-ring-road-6d", "paris-spring-5d"],
    ).tasks()
    # File order is preserved regardless of the order ids were passed in.
    assert [task.id for task in selected] == ["paris-spring-5d", "iceland-ring-road-6d"]

    failed = RoamlySuite(
        data_path=TASKS_PATH, only_failed_ids={"rome-add-daytrip"}
    ).tasks()
    assert [task.id for task in failed] == ["rome-add-daytrip"]
    assert len(RoamlySuite(data_path=TASKS_PATH, task_ids=["paris-spring-5d"]).tasks(limit=1)) == 1

    with pytest.raises(ValueError):
        RoamlySuite(data_path=TASKS_PATH, task_ids=["does-not-exist"]).tasks()
    with pytest.raises(ValueError):
        RoamlySuite(data_path=TASKS_PATH, tier="bogus").tasks()


def _failed_run_result(task_id: str) -> RunResult:
    return RunResult(
        suite="roamly",
        agent="roamly",
        task_id=task_id,
        trace=Trace(
            task_id=task_id,
            input={"message": "x"},
            output=None,
            metadata={"error": "RuntimeError: boom"},
        ),
        metrics=[MetricResult(name="response_type_ok", passed=False, score=0.0)],
        metadata={"category": "plan"},
        started_at="2026-01-01T00:00:00+00:00",
        finished_at="2026-01-01T00:00:01+00:00",
    )


def test_cli_roamly_smoke_task_and_only_failed_dry_run(tmp_path: Path) -> None:
    runner = CliRunner()

    smoke = runner.invoke(app, ["run", "--suite", "roamly", "--smoke", "--dry-run"])
    assert smoke.exit_code == 0, smoke.output
    assert "Loaded 4 task(s)" in smoke.output

    picked = runner.invoke(
        app,
        [
            "run",
            "--suite",
            "roamly",
            "--task",
            "iceland-ring-road-6d,rome-weekend-3d",
            "--dry-run",
        ],
    )
    assert picked.exit_code == 0, picked.output
    assert "Loaded 2 task(s)" in picked.output

    previous = write_jsonl(
        [
            _failed_run_result("iceland-ring-road-6d"),
            _failed_run_result("rome-weekend-3d"),
        ],
        tmp_path / "previous.jsonl",
    )
    rerun = runner.invoke(
        app,
        ["run", "--suite", "roamly", "--only-failed", str(previous), "--dry-run"],
    )
    assert rerun.exit_code == 0, rerun.output
    assert "Loaded 2 task(s)" in rerun.output

    unknown = runner.invoke(
        app,
        ["run", "--suite", "roamly", "--task", "nope", "--dry-run"],
    )
    assert unknown.exit_code != 0

    wrong_suite = runner.invoke(
        app,
        ["run", "--suite", "echo", "--smoke", "--dry-run"],
    )
    assert wrong_suite.exit_code != 0


def test_roamly_suite_scores_complete_plan() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)
    task = Task(
        id="rome-weekend-3d",
        input={"message": "Plan a 3-day weekend in Rome"},
        expected={"response_type": "plan", "days": 3, "destinations": ["Rome"]},
    )
    trace_result = asyncio.run(
        RoamlyAgent(
            base_url="http://roamly.test",
            transport=_transport(_plan_result()),
        ).run(task)
    )

    metrics = {metric.name: metric for metric in suite.score(task, trace_result)}

    assert all(metric.passed is True for metric in metrics.values())
    assert "turn_sequence_ok" not in metrics
    assert "key_points_covered" not in metrics
    assert metrics["itinerary_day_count"].score == 1.0
    assert metrics["destinations_covered"].score == 1.0
    assert metrics["plan_sections_complete"].score == 1.0


def test_roamly_suite_flags_final_stay_not_at_return_city() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)
    task = Task(
        id="thailand-island-hop-10d",
        input={"message": "Plan a 10-day trip to Thailand"},
        expected={
            "response_type": "plan",
            "days": 10,
            "destinations": ["Bangkok", "Phuket", "Koh Lanta"],
        },
    )
    result = _plan_result(
        days=10, title="Bangkok, Phuket & Koh Lanta, Thailand"
    )
    result["plan"]["flights"] = {
        "summary": "Fly home from Phuket.",
        "return_city": "Phuket",
        "return_airport": "HKT",
    }
    result["plan"]["hotels"] = [
        {"name": "NapPark", "city": "Bangkok", "nights": 3},
        {"name": "Lub d", "city": "Phuket", "nights": 3},
        {"name": "Chill & Hill", "city": "Koh Lanta", "nights": 3},
    ]
    trace = Trace(task_id=task.id, input={"message": "x"}, output=result, metadata={})
    metrics = {m.name: m for m in suite.score(task, trace)}
    bad = metrics["final_night_at_return_city"]
    assert bad.passed is False
    assert "return_city='Phuket'" in bad.detail
    assert "Koh Lanta" in bad.detail

    result["plan"]["hotels"] = [
        {"name": "NapPark", "city": "Bangkok", "nights": 3},
        {"name": "Chill & Hill", "city": "Koh Lanta", "nights": 3},
        {"name": "Lub d", "city": "Phuket", "nights": 3},
    ]
    trace_ok = Trace(task_id=task.id, input={"message": "x"}, output=result, metadata={})
    good = {m.name: m for m in suite.score(task, trace_ok)}["final_night_at_return_city"]
    assert good.passed is True
    assert "final_stay='Phuket'" in good.detail


def test_roamly_suite_return_city_metric_not_applicable_without_return_city() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)
    task = Task(
        id="rome",
        input={"message": "Plan 3 days in Rome"},
        expected={"response_type": "plan", "days": 3, "destinations": ["Rome"]},
    )
    result = _plan_result()
    trace = Trace(task_id=task.id, input={"message": "x"}, output=result, metadata={})
    metrics = {m.name: m for m in suite.score(task, trace)}
    n_a = metrics["final_night_at_return_city"]
    assert n_a.passed is True
    assert n_a.detail.startswith("n/a")


def test_roamly_suite_partial_credit_on_wrong_days() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)
    task = Task(
        id="rome-date-range-6d",
        input={"message": "Plan a 6-day trip to Rome"},
        expected={"response_type": "plan", "days": 6, "destinations": ["Rome"]},
    )
    result = _plan_result(days=3)
    trace = asyncio.run(
        RoamlyAgent(
            base_url="http://roamly.test",
            transport=_transport(result),
        ).run(task)
    )

    metrics = {metric.name: metric for metric in suite.score(task, trace)}

    assert metrics["itinerary_day_count"].passed is False
    assert metrics["itinerary_day_count"].score == 3 / 6
    assert metrics["destinations_covered"].passed is True


def test_roamly_suite_conversation_task() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)
    task = Task(
        id="off-topic-code",
        input={"message": "Write a Python script"},
        expected={"response_type": "conversation"},
    )
    result = _conversation_result()

    trace = asyncio.run(
        RoamlyAgent(
            base_url="http://roamly.test",
            transport=_transport(result, events=[
                {"event": "node_complete", "node": "router"},
                {"event": "node_complete", "node": "quick_reply"},
                {"event": "complete", "result": result},
            ]),
        ).run(task)
    )
    metrics = {metric.name: metric for metric in suite.score(task, trace)}

    assert set(metrics) == {"response_type_ok", "answer_present"}
    assert all(metric.passed is True for metric in metrics.values())


def test_roamly_suite_key_points_for_follow_up_edit() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)
    task = Task(
        id="rome-add-daytrip",
        input={"message": "Plan Rome", "turns": ["Plan Rome", "Add Pompeii"]},
        expected={
            "response_type": "plan",
            "turn_response_types": ["plan", "plan"],
            "days": 3,
            "destinations": ["Rome"],
            "must_mention": ["Pompeii"],
        },
    )
    with_pompeii = _plan_result(answer="Day 3: day trip to Pompeii from Rome.")
    trace = asyncio.run(
        RoamlyAgent(
            base_url="http://roamly.test",
            transport=_transport(with_pompeii),
        ).run(task)
    )
    trace.metadata["response_types"] = ["plan", "plan"]

    metrics = {metric.name: metric for metric in suite.score(task, trace)}
    assert metrics["key_points_covered"].passed is True
    assert metrics["turn_sequence_ok"].passed is True

    without_pompeii = _plan_result(answer="Day 3: relax in Rome and eat pasta.")
    trace2 = asyncio.run(
        RoamlyAgent(
            base_url="http://roamly.test",
            transport=_transport(without_pompeii),
        ).run(task)
    )
    trace2.metadata["response_types"] = ["plan", "plan"]
    metrics2 = {metric.name: metric for metric in suite.score(task, trace2)}
    assert metrics2["key_points_covered"].passed is False
    assert metrics2["key_points_covered"].score == 0.0


def test_roamly_suite_checks_router_intent_for_infeasible_request() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)
    result = _conversation_result(
        "You can't drive from New York to London because the route crosses the Atlantic Ocean. "
        "Consider flying instead, or a road trip within North America."
    )
    events = [
        {"event": "node_start", "node": "router"},
        {"event": "node_complete", "node": "router", "intent_type": "infeasible"},
        {"event": "node_start", "node": "quick_reply"},
        {"event": "node_complete", "node": "quick_reply"},
        {"event": "complete", "result": result},
    ]
    task = Task(
        id="drive-across-ocean-infeasible",
        input={"message": "Drive from New York to London"},
        expected={
            "response_type": "conversation",
            "intent_type": "infeasible",
            "must_mention": ["ocean"],
        },
    )
    trace = asyncio.run(
        RoamlyAgent(
            base_url="http://roamly.test",
            transport=_transport(result, events=events),
        ).run(task)
    )
    metrics = {metric.name: metric for metric in suite.score(task, trace)}
    assert metrics["intent_type_ok"].passed is True
    assert metrics["intent_type_ok"].detail == "expected='infeasible' got='infeasible'"
    assert metrics["key_points_covered"].passed is True

    wrong_intent = Task(
        id=task.id,
        input=task.input,
        expected={"response_type": "conversation", "intent_type": "needs_details"},
    )
    wrong_metrics = {metric.name: metric for metric in suite.score(wrong_intent, trace)}
    assert wrong_metrics["intent_type_ok"].passed is False
    assert "expected='needs_details' got='infeasible'" in wrong_metrics["intent_type_ok"].detail


def test_roamly_suite_checks_multi_turn_router_intents() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)
    result = _conversation_result(
        "A 3-day round trip from New York to Sydney isn't realistic; plan at least 10 days."
    )
    task = Task(
        id="nyc-sydney-3day-multiturn",
        input={"message": "Plan a trip", "turns": ["Plan a trip", "3 days"]},
        expected={
            "response_type": "conversation",
            "turn_response_types": ["conversation", "conversation"],
            "turn_intents": ["needs_details", "infeasible"],
        },
    )
    trace = Trace(
        task_id=task.id,
        input=task.input,
        output=result,
        steps=[
            Step(
                name="router",
                status="ok",
                metadata={"intent_type": "needs_details", "turn": 1},
            ),
            Step(
                name="router",
                status="ok",
                metadata={"intent_type": "infeasible", "turn": 2},
            ),
        ],
        metadata={"response_types": ["conversation", "conversation"]},
    )
    metrics = {metric.name: metric for metric in suite.score(task, trace)}
    assert metrics["turn_intents_ok"].passed is True
    assert metrics["turn_sequence_ok"].passed is True

    bad_trace = Trace(
        task_id=task.id,
        input=task.input,
        output=result,
        steps=[
            Step(
                name="router",
                status="ok",
                metadata={"intent_type": "needs_details", "turn": 1},
            ),
            Step(
                name="router",
                status="ok",
                metadata={"intent_type": "needs_details", "turn": 2},
            ),
        ],
        metadata={"response_types": ["conversation", "conversation"]},
    )
    bad_metrics = {metric.name: metric for metric in suite.score(task, bad_trace)}
    assert bad_metrics["turn_intents_ok"].passed is False
    assert "got=['needs_details', 'needs_details']" in bad_metrics["turn_intents_ok"].detail


def test_roamly_suite_must_mention_reads_plan_transit_and_hotels() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)
    result = _plan_result(days=3, answer="Here is your updated Rome plan with a relaxed pace.")
    result["plan"]["flights"] = {
        "summary": "Eurostar train from London to Paris, then onward to Rome.",
        "mode_recommendation": "Train is the most comfortable option.",
    }
    result["plan"]["hotels"] = [
        {
            "name": "Hotel Santa Maria",
            "tier": "Boutique",
            "city": "Rome",
            "location": "Trastevere, Rome",
            "description": "Quiet boutique stay in Trastevere.",
        }
    ]
    task = Task(
        id="must-mention-from-plan",
        input={"message": "Plan Rome"},
        expected={
            "response_type": "plan",
            "days": 3,
            "destinations": ["Rome"],
            "must_mention": ["Trastevere", "train"],
        },
    )
    trace = Trace(task_id=task.id, input=task.input, output=result, metadata={})
    metrics = {metric.name: metric for metric in suite.score(task, trace)}
    assert metrics["key_points_covered"].passed is True
    assert metrics["key_points_covered"].score == 1.0


def test_label_sheet_script_renders_only_plan_cards() -> None:
    import importlib.util

    script = Path(__file__).resolve().parents[1] / "scripts" / "make_label_sheet.py"
    spec = importlib.util.spec_from_file_location("make_label_sheet", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    plan_result = {
        "task_id": "rome",
        "trace": {
            "input": {"message": "Plan 3 days in Rome"},
            "output": {
                "response_type": "plan",
                "answer": "Full answer text",
                "plan": _plan_result(days=3)["plan"],
            },
            "latency_ms": 1234,
        },
    }
    chat_result = {
        "task_id": "chat",
        "trace": {
            "input": {"message": "Hello"},
            "output": {"response_type": "conversation", "answer": "Hi", "plan": None},
            "latency_ms": 10,
        },
    }

    sheet = module.build_sheet([plan_result, chat_result])

    assert 'data-task="rome"' in sheet
    assert 'data-task="chat"' not in sheet
    assert "Plan 3 days in Rome" in sheet
    assert 'value="5"' in sheet
    assert "would use as-is" in sheet
    assert "pick the lower one" in sheet
    assert "download()" in sheet


def test_roamly_suite_folds_accents_in_destinations() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)
    task = Task(
        id="iceland-ring-road-6d",
        input={"message": "Plan a 6-day Iceland road trip"},
        expected={
            "response_type": "plan",
            "days": 6,
            "destinations": ["Reykjavik", "Iceland"],
        },
    )
    result = _plan_result(days=6, title="Reykjavík and Iceland's Ring Road")
    trace = asyncio.run(
        RoamlyAgent(
            base_url="http://roamly.test",
            transport=_transport(result),
        ).run(task)
    )

    metrics = {metric.name: metric for metric in suite.score(task, trace)}
    assert metrics["destinations_covered"].passed is True
