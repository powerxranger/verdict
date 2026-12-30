"""Tests for the generic HTTP agent adapter and declarative suite."""

from __future__ import annotations

import asyncio
import json
import json

import httpx
import pytest

from verdict.agents.http import HttpAgent, validate_agent_url
from verdict.schemas import Task, Trace
from verdict.suites.generic import GenericSuite


def _task(expected: dict | None = None) -> Task:
    return Task(
        id="recipe-1",
        input={"message": "Suggest a vegetarian dinner"},
        expected=expected or {},
        metadata={"category": "recipe"},
    )


def _transport(handler):
    return httpx.MockTransport(handler)


def test_http_agent_posts_task_and_parses_trace(monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("Authorization")
        seen["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "output": {"answer": "Lentil curry with rice"},
                "steps": [{"name": "plan", "status": "ok"}],
                "tool_calls": [{"name": "search_recipes", "status": "ok"}],
                "latency_ms": 42,
                "cost_usd": 0.002,
                "metadata": {"model": "test-model"},
            },
        )

    agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        api_key="secret-key",
        transport=_transport(handler),
    )
    trace = asyncio.run(agent.run(_task({"must_mention": ["lentil"]})))

    assert seen["url"] == "https://recipes.example.test/evaluate"
    assert seen["auth"] == "Bearer secret-key"
    assert seen["payload"]["task_id"] == "recipe-1"
    assert seen["payload"]["input"]["message"] == "Suggest a vegetarian dinner"
    assert trace.output == {"answer": "Lentil curry with rice"}
    assert [step.name for step in trace.steps] == ["plan"]
    assert [call.name for call in trace.tool_calls] == ["search_recipes"]
    assert trace.latency_ms == 42
    assert trace.cost_usd == 0.002
    assert trace.metadata["model"] == "test-model"
    assert trace.metadata["base_url"] == "https://recipes.example.test/evaluate"


def test_http_agent_supports_custom_auth_header(monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["key"] = request.headers.get("X-Api-Key")
        return httpx.Response(200, json={"output": "ok"})

    agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        api_key="abc123",
        auth_header="X-Api-Key",
        auth_scheme="",
        transport=_transport(handler),
    )
    trace = asyncio.run(agent.run(_task()))

    assert seen["key"] == "abc123"
    assert trace.output == "ok"


def test_http_agent_records_error_trace_on_failure(monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"detail": "boom"})

    agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        transport=_transport(handler),
    )
    trace = asyncio.run(agent.run(_task()))

    assert trace.output is None
    assert trace.steps[0].status == "error"
    assert trace.steps[0].name == "agent_request"
    assert "error" in trace.metadata


def test_http_agent_rejects_missing_output_field(monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"answer": "no output key"})

    agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        transport=_transport(handler),
    )
    trace = asyncio.run(agent.run(_task()))

    assert trace.output is None
    assert "output" in trace.metadata["error"]


def test_validate_agent_url_rejects_bad_schemes_and_credentials() -> None:
    with pytest.raises(ValueError):
        validate_agent_url("ftp://example.com")
    with pytest.raises(ValueError):
        validate_agent_url("https://user:pass@example.com")
    with pytest.raises(ValueError):
        validate_agent_url("")


def test_validate_agent_url_blocks_private_targets(monkeypatch) -> None:
    monkeypatch.delenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", raising=False)
    with pytest.raises(ValueError, match="private/reserved"):
        validate_agent_url("http://127.0.0.1:8000/run", resolve=True)

    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    assert validate_agent_url("http://127.0.0.1:8000/run", resolve=True) == (
        "http://127.0.0.1:8000/run"
    )


def test_generic_suite_checks_declarative_expectations() -> None:
    task = _task(
        {
            "must_mention": ["lentil", "vegetarian"],
            "must_not_mention": ["beef"],
            "regex": r"\b20 minutes\b",
            "fields": {"meta.servings": 2},
        }
    )
    trace = Trace(
        task_id=task.id,
        input=task.input,
        output={
            "answer": "A vegetarian lentil curry ready in 20 minutes.",
            "meta": {"servings": 2},
        },
        expected=task.expected,
    )
    metrics = {item.name: item for item in GenericSuite(task).score(task, trace)}

    assert set(metrics) == {
        "output_present",
        "key_points_covered",
        "forbidden_terms_absent",
        "regex_matched",
        "fields_match",
    }
    assert all(item.passed for item in metrics.values())
    assert metrics["key_points_covered"].score == 1.0


def test_generic_suite_reports_failures_and_partial_credit() -> None:
    task = _task(
        {
            "must_mention": ["lentil", "ginger"],
            "must_not_mention": ["beef"],
            "regex": r"\d+ minutes",
            "fields": {"meta.servings": 4, "meta.dish": "curry"},
        }
    )
    trace = Trace(
        task_id=task.id,
        input=task.input,
        output={"answer": "A beef stew.", "meta": {"servings": 2, "dish": "curry"}},
        expected=task.expected,
    )
    metrics = {item.name: item for item in GenericSuite(task).score(task, trace)}

    assert metrics["output_present"].passed is True
    assert metrics["key_points_covered"].passed is False
    assert metrics["key_points_covered"].score == 0.0
    assert metrics["forbidden_terms_absent"].passed is False
    assert metrics["regex_matched"].passed is False
    assert metrics["fields_match"].passed is False
    assert metrics["fields_match"].score == 0.5


def test_generic_suite_requires_output_without_agent_error() -> None:
    task = _task()
    failed_trace = Trace(
        task_id=task.id,
        input=task.input,
        output=None,
        expected=task.expected,
        metadata={"error": "ConnectError: boom"},
    )
    metrics = GenericSuite(task).score(task, failed_trace)
    assert [item.name for item in metrics] == ["output_present"]
    assert metrics[0].passed is False
    assert "boom" in (metrics[0].detail or "")


def _sse(*events: dict) -> str:
    return "".join(f"data: {json.dumps(event)}\n\n" for event in events)


def test_http_agent_streams_sse_events_into_trace(monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    seen: dict = {}
    body = ": keep-alive\n\n" + _sse(
        {"event": "node_start", "node": "router", "_elapsed_ms": 10},
        {
            "event": "node_complete",
            "node": "router",
            "_elapsed_ms": 120,
            "intent_type": "new_trip",
        },
        {"event": "node_start", "node": "itinerary"},
        {"event": "node_complete", "node": "itinerary", "elapsed_ms": 500},
        {
            "event": "complete",
            "result": {
                "output": {"answer": "Kyoto plan"},
                "cost_usd": 0.01,
                "metadata": {"model": "stream-model"},
            },
        },
    )

    def handler(request: httpx.Request) -> httpx.Response:
        seen["accept"] = request.headers.get("Accept")
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=body,
        )

    agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        stream=True,
        transport=_transport(handler),
    )
    trace = asyncio.run(agent.run(_task()))

    assert seen["accept"] == "text/event-stream"
    assert trace.output == {"answer": "Kyoto plan"}
    assert [step.name for step in trace.steps] == ["router", "itinerary"]
    router_step = trace.steps[0]
    assert router_step.started_at == 0.01
    assert router_step.finished_at == 0.12
    assert router_step.metadata["intent_type"] == "new_trip"
    assert trace.steps[1].metadata["elapsed_ms"] == 500
    assert trace.cost_usd == 0.01
    assert trace.latency_ms is not None and trace.latency_ms >= 0
    assert trace.metadata["model"] == "stream-model"
    assert trace.metadata["stream"] is True
    assert trace.metadata["event_count"] == 5


def test_http_agent_stream_accepts_bare_result_and_reports_error_events(monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")

    def bare_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse({"event": "complete", "result": {"answer": "Lentil curry"}}),
        )

    bare_agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        stream=True,
        transport=_transport(bare_handler),
    )
    bare_trace = asyncio.run(bare_agent.run(_task()))
    assert bare_trace.output == {"answer": "Lentil curry"}
    assert bare_trace.steps == []

    def error_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse({"event": "node_start", "node": "router"}, {"event": "error", "error": "planner failed"}),
        )

    error_agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        stream=True,
        transport=_transport(error_handler),
    )
    error_trace = asyncio.run(error_agent.run(_task()))
    assert error_trace.output is None
    assert error_trace.steps[0].status == "error"
    assert "planner failed" in error_trace.metadata["error"]
    assert error_trace.metadata["stream"] is True


def test_http_agent_stream_falls_back_to_json_and_requires_complete(monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")

    def json_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"output": "fallback-ok"})

    json_agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        stream=True,
        transport=_transport(json_handler),
    )
    trace = asyncio.run(json_agent.run(_task()))
    assert trace.output == "fallback-ok"
    assert trace.metadata["stream"] is True

    attempts = {"n": 0}

    def incomplete_handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse({"event": "node_complete", "node": "router"}),
        )

    incomplete_agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        stream=True,
        transport=_transport(incomplete_handler),
        retry_delays=(0,),
    )
    failed = asyncio.run(incomplete_agent.run(_task()))
    assert attempts["n"] == 2
    assert failed.output is None
    assert "without a complete event" in failed.metadata["error"]


def test_http_agent_stream_retries_incomplete_stream_once(monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            # Stream dropped before the complete event (e.g. proxy disconnect).
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=_sse({"event": "node_complete", "node": "router"}),
            )
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content='data: {"event":"complete","result":{"output":{"answer":"recovered"}}}\n\n',
        )

    agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        stream=True,
        transport=_transport(handler),
        retry_delays=(0,),
    )
    trace = asyncio.run(agent.run(_task()))

    assert calls["n"] == 2
    assert trace.output == {"answer": "recovered"}


def test_http_agent_retries_transient_gateway_errors(monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(502, text="Bad Gateway")
        return httpx.Response(200, json={"output": {"answer": "recovered"}})

    agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        transport=_transport(handler),
        retry_delays=(0, 0, 0),
    )
    trace = asyncio.run(agent.run(_task()))

    assert calls["n"] == 3
    assert trace.output == {"answer": "recovered"}
    assert trace.steps == []


def test_http_agent_does_not_retry_client_errors(monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(401, json={"detail": "nope"})

    agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        transport=_transport(handler),
        retry_delays=(0, 0, 0),
    )
    trace = asyncio.run(agent.run(_task()))

    assert calls["n"] == 1
    assert trace.output is None
    assert "401" in trace.metadata["error"]


def test_http_agent_stream_retries_gateway_errors(monkeypatch) -> None:
    monkeypatch.setenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "true")
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, text="Service Unavailable")
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content='data: {"event":"complete","result":{"output":{"answer":"streamed"}}}\n\n',
        )

    agent = HttpAgent(
        "https://recipes.example.test/evaluate",
        stream=True,
        transport=_transport(handler),
        retry_delays=(0, 0),
    )
    trace = asyncio.run(agent.run(_task()))

    assert calls["n"] == 2
    assert trace.output == {"answer": "streamed"}
