"""Generic HTTP agent adapter.

Any agent can be evaluated by exposing a JSON endpoint:

    POST <base_url>
    {"task_id": "...", "input": {...}, "expected": {...}, "metadata": {...}}

Response (JSON object):
    {
      "output": <anything>,          # required
      "steps": [...],               # optional Step-like objects
      "tool_calls": [...],          # optional ToolCall-like objects
      "latency_ms": 123,            # optional
      "cost_usd": 0.01,             # optional
      "metadata": {...}             # optional
    }
"""

from __future__ import annotations

import ipaddress
import os
import socket
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from verdict.schemas import Step, Task, ToolCall, Trace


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
    """Run a task against a generic HTTP JSON agent endpoint."""

    def __init__(
        self,
        base_url: str,
        *,
        name: str = "http",
        api_key: str | None = None,
        auth_header: str = "Authorization",
        auth_scheme: str = "Bearer",
        timeout: float = 180.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = validate_agent_url(base_url, resolve=True)
        self.name = name
        self.api_key = api_key
        self.auth_header = auth_header or "Authorization"
        self.auth_scheme = auth_scheme
        self.timeout = timeout
        self._transport = transport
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
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            value = f"{self.auth_scheme} {self.api_key}".strip() if self.auth_scheme else self.api_key
            headers[self.auth_header] = value
        payload = {
            "task_id": task.id,
            "input": task.input,
            "expected": task.expected,
            "metadata": task.metadata,
        }
        try:
            client = self._get_client()
            response = await client.post(self.base_url, json=payload, headers=headers)
            response.raise_for_status()
            data: Any = response.json()
            if not isinstance(data, dict):
                raise ValueError("Agent response must be a JSON object with an 'output' field.")
            if "output" not in data:
                raise ValueError("Agent response is missing the required 'output' field.")
            steps = []
            for raw_step in data.get("steps") or []:
                if isinstance(raw_step, dict):
                    steps.append(Step.model_validate(raw_step))
            tool_calls = []
            for raw_call in data.get("tool_calls") or []:
                if isinstance(raw_call, dict):
                    tool_calls.append(ToolCall.model_validate(raw_call))
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            latency = data.get("latency_ms")
            if not isinstance(latency, (int, float)):
                latency = elapsed_ms
            metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
            metadata = {**metadata, "base_url": self.base_url}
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
        except Exception as exc:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            error = f"{type(exc).__name__}: {exc}"
            return Trace(
                task_id=task.id,
                input=task.input,
                output=None,
                expected=task.expected,
                steps=[Step(name="agent_request", status="error", error=error)],
                latency_ms=elapsed_ms,
                metadata={"base_url": self.base_url, "error": error},
            )
