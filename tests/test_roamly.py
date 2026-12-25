"""Tests for the Roamly AI agent adapter and deterministic suite."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx

from verdict.agents.roamly import RoamlyAgent
from verdict.schemas import Task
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


def _sse(events: list[dict]) -> bytes:
    return "".join(f"data: {json.dumps(event)}\n\n" for event in events).encode("utf-8")


def _transport(result: dict, *, node_events: list[dict] | None = None) -> httpx.MockTransport:
    events = node_events or [
        {"event": "start", "thread_id": "thread-1"},
        {"event": "node_complete", "node": "router", "intent_type": "new_trip"},
        {"event": "node_complete", "node": "research"},
        {"event": "node_complete", "node": "flights"},
        {"event": "node_complete", "node": "itinerary"},
        {"event": "complete", "result": result},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/guest":
            return httpx.Response(200, json={"success": True, "user_id": "guest-1", "token": "guest-token"})
        if request.url.path == "/api/travel/stream":
            assert request.headers["authorization"] == "Bearer guest-token"
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=_sse(events),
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
    assert [step.name for step in trace.steps] == ["router", "research", "flights", "itinerary"]
    assert all(step.status == "ok" for step in trace.steps)
    assert all(step.finished_at is not None for step in trace.steps)
    assert trace.metadata["response_type"] == "plan"
    assert trace.metadata["llm_calls"] == 6
    assert trace.latency_ms is not None and trace.latency_ms >= 0
    asyncio.run(agent.aclose())


def test_roamly_agent_reuses_guest_token() -> None:
    calls = {"guest": 0, "stream": 0}
    base = _transport(_plan_result())

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/guest":
            calls["guest"] += 1
        if request.url.path == "/api/travel/stream":
            calls["stream"] += 1
        return base.handle_request(request)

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
    assert calls == {"guest": 1, "stream": 2}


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
    }
    asyncio.run(agent.aclose())


def test_roamly_tasks_load_and_limit() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)

    tasks = suite.tasks()
    assert len(tasks) == 11
    assert tasks[0].id == "tokyo-kyoto-7d"
    assert "message" in tasks[0].input
    assert len(suite.tasks(limit=3)) == 3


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
    assert metrics["itinerary_day_count"].score == 1.0
    assert metrics["destinations_covered"].score == 1.0
    assert metrics["plan_sections_complete"].score == 1.0


def test_roamly_suite_partial_credit_on_wrong_days() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)
    task = Task(
        id="tokyo-kyoto-7d",
        input={"message": "Plan a 7-day trip to Tokyo and Kyoto"},
        expected={"response_type": "plan", "days": 7, "destinations": ["Tokyo", "Kyoto"]},
    )
    result = _plan_result(days=3, title="Tokyo and Kyoto, Japan")
    trace = asyncio.run(
        RoamlyAgent(
            base_url="http://roamly.test",
            transport=_transport(result),
        ).run(task)
    )

    metrics = {metric.name: metric for metric in suite.score(task, trace)}

    assert metrics["itinerary_day_count"].passed is False
    assert metrics["itinerary_day_count"].score == 3 / 7
    assert metrics["destinations_covered"].passed is True


def test_roamly_suite_conversation_task() -> None:
    suite = RoamlySuite(data_path=TASKS_PATH)
    task = Task(
        id="off-topic-code",
        input={"message": "Write a Python script"},
        expected={"response_type": "conversation"},
    )
    result = _plan_result(response_type="conversation")

    trace = asyncio.run(
        RoamlyAgent(
            base_url="http://roamly.test",
            transport=_transport(result),
        ).run(task)
    )
    metrics = {metric.name: metric for metric in suite.score(task, trace)}

    assert set(metrics) == {"response_type_ok", "answer_present"}
    assert all(metric.passed is True for metric in metrics.values())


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
