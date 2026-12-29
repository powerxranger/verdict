"""Roamly AI agent adapter.

Calls Roamly's HTTP API (guest profile + travel planning) and captures the
LangGraph streaming events as Verdict trace steps:

- ``node_start`` / ``node_complete`` events are paired so each step records when
  it started, when it finished, and any node metadata (for example the router's
  intent classification).
- Tasks may be single-turn (``input.message``) or multi-turn (``input.turns``).
  Multi-turn tasks send every message on the same Roamly thread, record each
  turn's steps and response type, and keep the final turn's result as the trace
  output.
- Each task gets its own guest profile by default, so a large suite does not
  exhaust one guest's planning quota. Set ``ROAMLY_API_TOKEN`` (or pass
  ``token=...``) to reuse an existing bearer token for every task instead.

Environment overrides:
    ROAMLY_API_BASE_URL   backend base URL (defaults to the live demo backend)
    ROAMLY_API_TOKEN      reuse an existing bearer token instead of creating guests
"""

from __future__ import annotations

import json
import os
import time
from typing import Any

import httpx

from verdict.pricing import estimate_cost
from verdict.schemas import Step, Task, Trace

DEFAULT_ROAMLY_URL = "https://roamly-backend-40vo.onrender.com"


def _sum_usage(usages: list[Any]) -> dict[str, Any] | None:
    """Merge the usage summaries returned by each Roamly turn."""
    totals = {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cached_tokens": 0,
        "llm_calls": 0,
    }
    by_node: dict[str, dict[str, int]] = {}
    models: list[str] = []
    found = False

    for usage in usages:
        if not isinstance(usage, dict):
            continue
        found = True
        totals["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
        totals["completion_tokens"] += int(usage.get("completion_tokens") or 0)
        totals["cached_tokens"] += int(usage.get("cached_tokens") or 0)
        totals["llm_calls"] += int(usage.get("llm_calls") or 0)
        model = usage.get("model")
        if model and str(model) not in models:
            models.append(str(model))
        for node, values in (usage.get("by_node") or {}).items():
            if not isinstance(values, dict):
                continue
            bucket = by_node.setdefault(
                str(node), {"prompt_tokens": 0, "completion_tokens": 0}
            )
            bucket["prompt_tokens"] += int(values.get("prompt_tokens") or 0)
            bucket["completion_tokens"] += int(values.get("completion_tokens") or 0)

    if not found:
        return None
    merged: dict[str, Any] = dict(totals)
    merged["total_tokens"] = totals["prompt_tokens"] + totals["completion_tokens"]
    if by_node:
        merged["by_node"] = by_node
    if models:
        merged["model"] = models[0] if len(models) == 1 else ", ".join(models)
    return merged


def _usage_cost(usage: dict[str, Any] | None) -> float | None:
    """Estimate USD cost from a Roamly usage summary (None when unknown)."""
    if not usage:
        return None
    model = str(usage.get("model") or "deepseek-flash")
    return estimate_cost(
        model,
        int(usage.get("prompt_tokens") or 0),
        int(usage.get("completion_tokens") or 0),
        cache_hit_tokens=int(usage.get("cached_tokens") or 0),
    )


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

    async def _task_token(self) -> str:
        """Return the configured token, or a fresh guest token for this task."""
        if self._token:
            return self._token
        client = self._get_client()
        response = await client.post(f"{self.base_url}/api/guest")
        response.raise_for_status()
        data = response.json()
        token = data.get("token") if isinstance(data, dict) else None
        if not token:
            raise RuntimeError("Roamly guest creation returned no token")
        return str(token)

    async def _stream_plan(
        self, message: str, token: str, thread_id: str | None = None
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        client = self._get_client()
        started = time.perf_counter()
        events: list[dict[str, Any]] = []
        result: dict[str, Any] | None = None
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "text/event-stream",
        }
        payload: dict[str, Any] = {"message": message}
        if thread_id:
            payload["thread_id"] = thread_id

        async with client.stream(
            "POST",
            f"{self.base_url}/api/travel/stream",
            json=payload,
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
        self, message: str, token: str, thread_id: str | None = None
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        client = self._get_client()
        started = time.perf_counter()
        payload: dict[str, Any] = {"message": message}
        if thread_id:
            payload["thread_id"] = thread_id
        response = await client.post(
            f"{self.base_url}/api/travel",
            json=payload,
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

    def _turn_steps(
        self,
        events: list[dict[str, Any]],
        *,
        turn_offset: float,
        turn: int | None,
    ) -> list[Step]:
        """Build trace steps from one turn's node_start/node_complete events."""
        starts: dict[str, list[float]] = {}
        for event in events:
            if event.get("event") != "node_start":
                continue
            node = str(event.get("node") or "")
            elapsed = event.get("_elapsed_ms")
            if node and isinstance(elapsed, (int, float)):
                starts.setdefault(node, []).append(float(elapsed))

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
            if turn is not None:
                extra["turn"] = turn

            pending_starts = starts.get(node) or []
            start_ms = pending_starts.pop(0) if pending_starts else None
            started_at = (
                round(turn_offset + float(start_ms) / 1000, 3)
                if isinstance(start_ms, (int, float))
                else None
            )
            finished_at = (
                round(turn_offset + float(elapsed) / 1000, 3)
                if isinstance(elapsed, (int, float))
                else None
            )
            steps.append(
                Step(
                    name=node,
                    status="ok",
                    started_at=started_at,
                    finished_at=finished_at,
                    metadata=extra,
                )
            )
        return steps

    async def run(self, task: Task) -> Trace:
        raw_turns = task.input.get("turns")
        if isinstance(raw_turns, list) and raw_turns:
            messages = [str(item) for item in raw_turns]
        else:
            messages = [
                str(task.input.get("message") or task.input.get("prompt") or "")
            ]
        multi_turn = len(messages) > 1

        started = time.perf_counter()
        steps: list[Step] = []
        response_types: list[Any] = []
        turn_llm_calls: list[int] = []
        usages: list[Any] = []
        thread_id: str | None = None
        result: dict[str, Any] | None = None
        turn_offset = 0.0

        try:
            token = await self._task_token()
            for index, message in enumerate(messages, start=1):
                turn_offset = time.perf_counter() - started
                if self.stream:
                    turn_result, events = await self._stream_plan(
                        message, token, thread_id=thread_id
                    )
                else:
                    turn_result, events = await self._post_plan(
                        message, token, thread_id=thread_id
                    )
                steps.extend(
                    self._turn_steps(
                        events,
                        turn_offset=turn_offset,
                        turn=index if multi_turn else None,
                    )
                )
                response_types.append(turn_result.get("response_type"))
                calls = turn_result.get("llm_calls")
                if isinstance(calls, (int, float)):
                    turn_llm_calls.append(int(calls))
                if isinstance(turn_result.get("usage"), dict):
                    usages.append(turn_result["usage"])
                if turn_result.get("thread_id"):
                    thread_id = str(turn_result["thread_id"])
                result = turn_result

            if result is None:
                raise RuntimeError("Roamly returned no result")
            latency_ms = int((time.perf_counter() - started) * 1000)
            usage = _sum_usage(usages)
            cost_usd = _usage_cost(usage)
            intents = [
                str(step.metadata.get("intent_type"))
                for step in steps
                if step.name == "router" and (step.metadata or {}).get("intent_type")
            ]
            metadata: dict[str, Any] = {
                "base_url": self.base_url,
                "stream": self.stream,
                "response_type": result.get("response_type"),
                "thread_id": result.get("thread_id"),
                "destination": result.get("destination"),
                "llm_calls": (
                    sum(turn_llm_calls) if turn_llm_calls else result.get("llm_calls")
                ),
                "turns": len(messages),
                "response_types": response_types,
                "intents": intents,
            }
            if usage is not None:
                metadata["usage"] = usage
            return Trace(
                task_id=task.id,
                input=task.input,
                output=result,
                expected=task.expected,
                steps=steps,
                latency_ms=latency_ms,
                cost_usd=cost_usd,
                metadata=metadata,
            )
        except Exception as exc:  # an agent failure is a failed eval run, not a crash
            latency_ms = int((time.perf_counter() - started) * 1000)
            error = f"{type(exc).__name__}: {exc}"
            steps.append(
                Step(
                    name="roamly_request",
                    status="error",
                    error=error,
                    started_at=round(turn_offset, 3),
                    finished_at=round(latency_ms / 1000, 3),
                    metadata={"turn": len(response_types) + 1},
                )
            )
            return Trace(
                task_id=task.id,
                input=task.input,
                output=None,
                expected=task.expected,
                latency_ms=latency_ms,
                steps=steps,
                metadata={
                    "base_url": self.base_url,
                    "stream": self.stream,
                    "error": error,
                    "turns": len(messages),
                    "response_types": response_types,
                    "failed_turn": len(response_types) + 1,
                },
            )
