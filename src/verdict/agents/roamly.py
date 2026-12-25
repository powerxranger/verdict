"""Roamly AI agent adapter.

Calls Roamly's HTTP API (guest profile + travel planning) and captures the
LangGraph ``node_complete`` events from the streaming endpoint as Verdict trace
steps, so agentic runs get a node-level timeline.

Environment overrides:
    ROAMLY_API_BASE_URL   backend base URL (defaults to the live demo backend)
    ROAMLY_API_TOKEN      reuse an existing bearer token instead of creating a guest
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any

import httpx

from verdict.schemas import Step, Task, Trace

DEFAULT_ROAMLY_URL = "https://roamly-backend-40vo.onrender.com"


class RoamlyAgent:
    """Run Roamly AI through its HTTP API and record node-level steps."""

    name = "roamly"

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout: float = 240.0,
        stream: bool = True,
        token: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = (
            base_url or os.getenv("ROAMLY_API_BASE_URL") or DEFAULT_ROAMLY_URL
        ).rstrip("/")
        self.timeout = timeout
        self.stream = stream
        self._token = token or os.getenv("ROAMLY_API_TOKEN")
        self._token_lock = asyncio.Lock()
        self._transport = transport
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout, connect=30.0),
                transport=self._transport,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    async def _ensure_token(self) -> str:
        if self._token:
            return self._token
        async with self._token_lock:
            if self._token:
                return self._token
            client = self._get_client()
            response = await client.post(f"{self.base_url}/api/guest")
            response.raise_for_status()
            data = response.json()
            token = data.get("token") if isinstance(data, dict) else None
            if not token:
                raise RuntimeError("Roamly guest creation returned no token")
            self._token = str(token)
            return self._token

    async def _stream_plan(
        self, message: str, token: str
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        client = self._get_client()
        started = time.perf_counter()
        events: list[dict[str, Any]] = []
        result: dict[str, Any] | None = None
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "text/event-stream",
        }

        async with client.stream(
            "POST",
            f"{self.base_url}/api/travel/stream",
            json={"message": message},
            headers=headers,
        ) as response:
            if response.status_code >= 400:
                body = (await response.aread()).decode("utf-8", "replace")
                raise RuntimeError(
                    f"Roamly returned HTTP {response.status_code}: {body[:300]}"
                )
            async for line in response.aiter_lines():
                line = line.strip()
                if not line.startswith("data:"):
                    continue
                raw = line[len("data:") :].strip()
                if not raw:
                    continue
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if not isinstance(event, dict):
                    continue
                event["_elapsed_ms"] = int((time.perf_counter() - started) * 1000)
                events.append(event)
                if event.get("event") == "complete":
                    result = event.get("result")
                elif event.get("event") == "error":
                    raise RuntimeError(str(event.get("error") or "Roamly stream error"))

        if not isinstance(result, dict):
            raise RuntimeError("Roamly stream ended without a complete result")
        return result, events

    async def _post_plan(
        self, message: str, token: str
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        client = self._get_client()
        started = time.perf_counter()
        response = await client.post(
            f"{self.base_url}/api/travel",
            json={"message": message},
            headers={"Authorization": f"Bearer {token}"},
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or not data.get("success", False):
            raise RuntimeError(f"Roamly returned an error: {str(data)[:300]}")
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return data, [
            {"event": "complete", "result": data, "_elapsed_ms": elapsed_ms}
        ]

    def _build_trace(
        self,
        task: Task,
        result: dict[str, Any],
        events: list[dict[str, Any]],
        latency_ms: int,
    ) -> Trace:
        steps: list[Step] = []
        for event in events:
            if event.get("event") != "node_complete":
                continue
            node = str(event.get("node") or "node")
            elapsed = event.get("_elapsed_ms")
            extra = {
                key: value
                for key, value in event.items()
                if key not in {"event", "node", "_elapsed_ms"}
            }
            extra["elapsed_ms"] = elapsed
            steps.append(
                Step(
                    name=node,
                    status="ok",
                    finished_at=(
                        round(elapsed / 1000, 3)
                        if isinstance(elapsed, (int, float))
                        else None
                    ),
                    metadata=extra,
                )
            )

        metadata: dict[str, Any] = {
            "base_url": self.base_url,
            "stream": self.stream,
            "response_type": result.get("response_type"),
            "thread_id": result.get("thread_id"),
            "destination": result.get("destination"),
            "llm_calls": result.get("llm_calls"),
        }
        return Trace(
            task_id=task.id,
            input=task.input,
            output=result,
            expected=task.expected,
            steps=steps,
            latency_ms=latency_ms,
            metadata=metadata,
        )

    async def run(self, task: Task) -> Trace:
        message = str(task.input.get("message") or task.input.get("prompt") or "")
        started = time.perf_counter()

        try:
            token = await self._ensure_token()
            if self.stream:
                result, events = await self._stream_plan(message, token)
            else:
                result, events = await self._post_plan(message, token)
            latency_ms = int((time.perf_counter() - started) * 1000)
            return self._build_trace(task, result, events, latency_ms)
        except Exception as exc:  # an agent failure is a failed eval run, not a crash
            latency_ms = int((time.perf_counter() - started) * 1000)
            error = f"{type(exc).__name__}: {exc}"
            return Trace(
                task_id=task.id,
                input=task.input,
                output=None,
                expected=task.expected,
                latency_ms=latency_ms,
                steps=[
                    Step(
                        name="roamly_request",
                        status="error",
                        error=error,
                        started_at=0.0,
                        finished_at=round(latency_ms / 1000, 3),
                    )
                ],
                metadata={
                    "base_url": self.base_url,
                    "stream": self.stream,
                    "error": error,
                },
            )
