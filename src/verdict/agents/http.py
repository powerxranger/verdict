"""Generic HTTP agent adapter.

Any agent can be evaluated by exposing a JSON endpoint:

    POST <base_url>
    {"task_id": "...", "input": {...}, "expected": {...}, "metadata": {...}}

Two transport modes are supported:

``stream=False`` (default) — the agent responds with a JSON object:

    {
      "output": <anything>,          # required
      "steps": [...],               # optional Step-like objects
      "tool_calls": [...],          # optional ToolCall-like objects
      "latency_ms": 123,            # optional
      "cost_usd": 0.01,             # optional
      "metadata": {...}             # optional
    }

``stream=True`` — the agent responds with Server-Sent Events
(``Content-Type: text/event-stream``) to the same POST:

    data: {"event": "node_start", "node": "router", ...}

    data: {"event": "node_complete", "node": "router", "elapsed_ms": 120, ...}

    data: {"event": "complete", "result": {"output": ..., ...}}

    data: {"event": "error", "error": "..."}

A ``complete`` event's ``result`` may either be a generic payload object (with
an ``output`` key and optional ``steps``/``tool_calls``/``metadata``/
``cost_usd``) or a bare output value. ``node_start`` / ``node_complete`` pairs
become Verdict trace steps with timings. If a streaming endpoint replies with
plain JSON instead, that JSON is parsed with the non-streaming contract.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import socket
import time
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlparse

import httpx

from verdict.schemas import Step, Task, ToolCall, Trace

_MISSING = object()

class IncompleteStreamError(RuntimeError):
    """SSE stream closed without a complete event or an explicit error event."""


# Free-tier hosts (e.g. Render) can return a brief 502/503 while an instance
# wakes from sleep, or drop a streaming response before its complete event.
# Retry gateway/connect failures and incomplete streams so a cold start or
# proxy hiccup does not turn into a failed eval run; real agent errors
# (including explicit SSE error events) still fail fast.
DEFAULT_RETRY_DELAYS: tuple[float, ...] = (2.0, 5.0, 10.0, 20.0, 30.0)
_RETRYABLE_STATUS_CODES = {502, 503, 504}


def _is_retryable_error(exc: Exception) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in _RETRYABLE_STATUS_CODES
    return isinstance(
        exc,
        (
            httpx.ConnectError,
            httpx.ConnectTimeout,
            httpx.ReadError,
            httpx.RemoteProtocolError,
            IncompleteStreamError,
        ),
    )


def validate_agent_url(url: str, *, resolve: bool = False) -> str:
    """Validate an agent endpoint URL and optionally block private/SSRF targets."""
    cleaned = (url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Agent URL must be an http:// or https:// URL.")
    if parsed.username or parsed.password:
        raise ValueError("Put credentials in the API key field, not in the URL.")
    if not resolve:
        return cleaned
    allow_private = os.getenv("WORKBENCH_ALLOW_PRIVATE_AGENT_URLS", "").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if allow_private:
        return cleaned
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve agent host '{parsed.hostname}'.") from exc
    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError(
                f"Agent host '{parsed.hostname}' resolves to a private/reserved address. "
                "Set WORKBENCH_ALLOW_PRIVATE_AGENT_URLS=true to allow local agents."
            )
    return cleaned


class HttpAgent:
    """Run a task against a generic HTTP JSON or SSE agent endpoint."""

    def __init__(
        self,
        base_url: str,
        *,
        name: str = "http",
        api_key: str | None = None,
        auth_header: str = "Authorization",
        auth_scheme: str = "Bearer",
        stream: bool = False,
        timeout: float = 180.0,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_delays: tuple[float, ...] | None = None,
    ) -> None:
        self.base_url = validate_agent_url(base_url, resolve=True)
        self.name = name
        self.api_key = api_key
        self.auth_header = auth_header or "Authorization"
        self.auth_scheme = auth_scheme
        self.stream = stream
        self.timeout = timeout
        self._transport = transport
        self.retry_delays = DEFAULT_RETRY_DELAYS if retry_delays is None else retry_delays
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout, connect=15.0),
                transport=self._transport,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    async def run(self, task: Task) -> Trace:
        started = time.perf_counter()
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream" if self.stream else "application/json",
        }
        if self.api_key:
            value = f"{self.auth_scheme} {self.api_key}".strip() if self.auth_scheme else self.api_key
            headers[self.auth_header] = value
        payload = {
            "task_id": task.id,
            "input": task.input,
            "expected": task.expected,
            "metadata": task.metadata,
        }
        attempts = len(self.retry_delays) + 1
        for attempt in range(attempts):
            try:
                client = self._get_client()
                if self.stream:
                    return await self._run_stream(client, payload, headers, task, started)
                response = await client.post(self.base_url, json=payload, headers=headers)
                response.raise_for_status()
                data: Any = response.json()
                return self._trace_from_json_payload(task, data, started=started)
            except Exception as exc:
                if _is_retryable_error(exc) and attempt < attempts - 1:
                    await asyncio.sleep(self.retry_delays[attempt])
                    continue
                elapsed_ms = int((time.perf_counter() - started) * 1000)
                error = f"{type(exc).__name__}: {exc}"
                return Trace(
                    task_id=task.id,
                    input=task.input,
                    output=None,
                    expected=task.expected,
                    steps=[Step(name="agent_request", status="error", error=error)],
                    latency_ms=elapsed_ms,
                    metadata={"base_url": self.base_url, "stream": self.stream, "error": error},
                )
        raise AssertionError("unreachable")  # pragma: no cover

    def _trace_from_json_payload(
        self,
        task: Task,
        data: Any,
        *,
        started: float,
    ) -> Trace:
        if not isinstance(data, dict):
            raise ValueError("Agent response must be a JSON object with an 'output' field.")
        if "output" not in data:
            raise ValueError("Agent response is missing the required 'output' field.")
        steps: list[Step] = []
        for raw_step in data.get("steps") or []:
            if isinstance(raw_step, dict):
                steps.append(Step.model_validate(raw_step))
        tool_calls: list[ToolCall] = []
        for raw_call in data.get("tool_calls") or []:
            if isinstance(raw_call, dict):
                tool_calls.append(ToolCall.model_validate(raw_call))
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        latency = data.get("latency_ms")
        if not isinstance(latency, (int, float)):
            latency = elapsed_ms
        metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
        metadata = {**metadata, "base_url": self.base_url, "stream": self.stream}
        cost = data.get("cost_usd")
        return Trace(
            task_id=task.id,
            input=task.input,
            output=data.get("output"),
            expected=task.expected,
            steps=steps,
            tool_calls=tool_calls,
            latency_ms=int(latency),
            cost_usd=float(cost) if isinstance(cost, (int, float)) else None,
            metadata=metadata,
        )

    async def _iter_sse_events(self, response: httpx.Response) -> AsyncIterator[dict[str, Any]]:
        """Yield parsed JSON objects from an SSE response stream."""
        data_lines: list[str] = []
        sse_event: str | None = None

        def flush() -> dict[str, Any] | None:
            nonlocal data_lines, sse_event
            event_name = sse_event
            sse_event = None
            if not data_lines:
                return None
            raw = "\n".join(data_lines)
            data_lines = []
            if raw.strip() in {"", "[DONE]"}:
                return None
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON in SSE event: {raw[:200]}") from exc
            if isinstance(parsed, dict):
                if "event" not in parsed and event_name:
                    parsed["event"] = event_name
                return parsed
            return {"event": "message", "data": parsed}

        async for raw_line in response.aiter_lines():
            line = raw_line.rstrip("\r")
            if line == "":
                event = flush()
                if event is not None:
                    yield event
            elif line.startswith(":"):
                continue
            elif line.startswith("event:"):
                sse_event = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data_lines.append(line[len("data:") :].lstrip())
        event = flush()
        if event is not None:
            yield event

    async def _run_stream(
        self,
        client: httpx.AsyncClient,
        payload: dict[str, Any],
        headers: dict[str, str],
        task: Task,
        started: float,
    ) -> Trace:
        steps: list[Step] = []
        starts: dict[str, list[float]] = {}
        complete_payload: Any = _MISSING
        event_count = 0

        async with client.stream("POST", self.base_url, json=payload, headers=headers) as response:
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            if "text/event-stream" not in content_type:
                body = await response.aread()
                try:
                    data: Any = json.loads(body)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        "Streaming agent returned neither SSE nor valid JSON "
                        f"(content-type: {content_type or 'unknown'})."
                    ) from exc
                return self._trace_from_json_payload(task, data, started=started)

            async for event in self._iter_sse_events(response):
                event_count += 1
                kind = str(event.get("event") or "").strip().lower()
                if kind == "node_start":
                    node = str(event.get("node") or "node")
                    started_ms = event.get("_elapsed_ms")
                    if not isinstance(started_ms, (int, float)):
                        started_ms = (time.perf_counter() - started) * 1000.0
                    starts.setdefault(node, []).append(float(started_ms))
                elif kind == "node_complete":
                    node = str(event.get("node") or "node")
                    raw_elapsed = event.get("_elapsed_ms", event.get("elapsed_ms"))
                    if isinstance(raw_elapsed, (int, float)):
                        elapsed_ms = float(raw_elapsed)
                    else:
                        elapsed_ms = (time.perf_counter() - started) * 1000.0
                    pending = starts.get(node) or []
                    start_ms = pending.pop(0) if pending else None
                    extra = {
                        key: value
                        for key, value in event.items()
                        if key not in {"event", "node"}
                    }
                    extra["elapsed_ms"] = elapsed_ms
                    raw_status = event.get("status")
                    status = raw_status if raw_status in {"ok", "error", "skipped"} else "ok"
                    if "status" in extra and raw_status not in {"ok", "error", "skipped"}:
                        extra.pop("status", None)
                    steps.append(
                        Step(
                            name=node,
                            status=status,
                            started_at=round(start_ms / 1000.0, 3) if start_ms is not None else None,
                            finished_at=round(elapsed_ms / 1000.0, 3),
                            metadata=extra,
                        )
                    )
                elif kind == "error":
                    message = (
                        event.get("error")
                        or event.get("detail")
                        or event.get("message")
                        or "Agent stream error"
                    )
                    raise RuntimeError(str(message))
                elif kind == "complete":
                    complete_payload = event["result"] if "result" in event else event

        if complete_payload is _MISSING:
            raise IncompleteStreamError("Agent stream ended without a complete event.")
        if isinstance(complete_payload, dict) and "output" in complete_payload:
            payload_data: dict[str, Any] = complete_payload
        else:
            payload_data = {"output": complete_payload}
        trace = self._trace_from_json_payload(task, payload_data, started=started)
        trace.steps = [*steps, *trace.steps]
        trace.metadata["event_count"] = event_count
        return trace
