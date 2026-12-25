"""OpenAI-compatible baseline agent.

Works with OpenAI, DeepSeek, OpenRouter, Groq, and any other provider that
exposes an OpenAI-compatible chat completions endpoint.
"""

from __future__ import annotations

import os
import time
from typing import Any, Optional

from openai import AsyncOpenAI

from verdict.pricing import estimate_cost
from verdict.schemas import Task, Trace


def _cache_hit_tokens(usage: Any) -> int:
    """Return cached prompt tokens when the provider reports them."""
    hit = getattr(usage, "prompt_cache_hit_tokens", None)
    if hit is None:
        extra = getattr(usage, "model_extra", None) or {}
        if isinstance(extra, dict):
            hit = extra.get("prompt_cache_hit_tokens")
    if hit:
        return int(hit)

    details = getattr(usage, "prompt_tokens_details", None)
    if details is not None:
        cached = (
            details.get("cached_tokens")
            if isinstance(details, dict)
            else getattr(details, "cached_tokens", None)
        )
        if cached:
            return int(cached)
    return 0


class OpenAICompatibleAgent:
    """A minimal baseline agent that sends one prompt and returns the response."""

    def __init__(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        timeout: float = 60.0,
        system_prompt: Optional[str] = None,
    ) -> None:
        deepseek_key = os.getenv("DEEPSEEK_API_KEY")
        openai_key = os.getenv("OPENAI_API_KEY")

        self.api_key = (
            api_key
            or os.getenv("VERDICT_LLM_API_KEY")
            or openai_key
            or deepseek_key
        )

        explicit_base_url = (
            base_url
            or os.getenv("VERDICT_LLM_BASE_URL")
            or os.getenv("OPENAI_BASE_URL")
            or os.getenv("DEEPSEEK_BASE_URL")
        )
        explicit_model = (
            model
            or os.getenv("VERDICT_LLM_MODEL")
            or os.getenv("OPENAI_MODEL")
            or os.getenv("DEEPSEEK_MODEL")
        )

        using_deepseek = bool(deepseek_key and self.api_key == deepseek_key)
        self.base_url = explicit_base_url or (
            "https://api.deepseek.com" if using_deepseek else "https://api.openai.com/v1"
        )
        self.model = explicit_model or (
            "deepseek-chat" if using_deepseek else "gpt-4o-mini"
        )
        self.name = f"openai-compatible:{self.model}"

        if not self.api_key:
            raise RuntimeError(
                "No LLM API key found. Set VERDICT_LLM_API_KEY, OPENAI_API_KEY, "
                "or DEEPSEEK_API_KEY."
            )

        self.temperature = temperature
        self.max_tokens = max_tokens
        self.system_prompt = system_prompt
        self.client = AsyncOpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=timeout,
        )

    async def run(self, task: Task) -> Trace:
        prompt = task.input["prompt"]
        started = time.perf_counter()

        messages: list[dict[str, str]] = []
        system_prompt = task.input.get("system_prompt") or self.system_prompt
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        response = await self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        text = response.choices[0].message.content or ""
        metadata: dict[str, Any] = {"model": self.model, "base_url": self.base_url}
        cost_usd: float | None = None

        usage = response.usage
        if usage:
            cache_hit_tokens = _cache_hit_tokens(usage)
            metadata.update(
                {
                    "prompt_tokens": usage.prompt_tokens,
                    "completion_tokens": usage.completion_tokens,
                    "total_tokens": usage.total_tokens,
                }
            )
            if cache_hit_tokens:
                metadata["cache_hit_tokens"] = cache_hit_tokens
                metadata["cache_miss_tokens"] = max(
                    0, int(usage.prompt_tokens or 0) - cache_hit_tokens
                )
            cost_usd = estimate_cost(
                self.model,
                usage.prompt_tokens,
                usage.completion_tokens,
                cache_hit_tokens=cache_hit_tokens,
            )

        return Trace(
            task_id=task.id,
            input=task.input,
            output=text,
            expected=task.expected,
            latency_ms=elapsed_ms,
            cost_usd=cost_usd,
            metadata=metadata,
        )
