"""Tests for the baseline LLM agent configuration and pricing."""

from __future__ import annotations

import asyncio

from verdict.agents.llm import OpenAICompatibleAgent
from verdict.pricing import estimate_cost, get_model_price
from verdict.schemas import Task


def test_agent_has_protocol_name() -> None:
    agent = OpenAICompatibleAgent(api_key="test-key", model="test-model")

    assert agent.name == "openai-compatible:test-model"


def test_estimate_cost_uncached() -> None:
    # deepseek-flash peak rates: $0.30 input, $1.20 output per 1M tokens.
    cost = estimate_cost("deepseek-flash", 1_000_000, 1_000_000)
    assert cost == 1.5


def test_estimate_cost_with_cache_hit_split() -> None:
    # 600k uncached input * $0.30 + 400k cached input * $0.006, no output.
    cost = estimate_cost("deepseek-flash", 1_000_000, 0, cache_hit_tokens=400_000)
    assert cost == 0.1824


def test_estimate_cost_unknown_model_is_none() -> None:
    assert estimate_cost("some-local-model", 1000, 500) is None
    assert estimate_cost("deepseek-flash", None, 500) is None


def test_model_name_variants_match() -> None:
    assert get_model_price("deepseek/deepseek-flash") == get_model_price("deepseek-flash")
    assert get_model_price("gpt-4o-mini-2024-07-18") == get_model_price("gpt-4o-mini")
    # gpt-4o must not shadow the longer gpt-4o-mini match.
    assert get_model_price("gpt-4o-mini") != get_model_price("gpt-4o")


def test_env_override_prices(monkeypatch) -> None:
    monkeypatch.setenv("VERDICT_INPUT_PRICE_PER_MTOK", "1.0")
    monkeypatch.setenv("VERDICT_OUTPUT_PRICE_PER_MTOK", "2.0")
    monkeypatch.delenv("VERDICT_CACHE_HIT_PRICE_PER_MTOK", raising=False)

    # Overrides apply to any model name.
    assert estimate_cost("any-model", 1_000_000, 500_000) == 2.0
    assert estimate_cost("deepseek-flash", 1_000_000, 1_000_000) == 3.0


class _StubUsage:
    prompt_tokens = 1000
    completion_tokens = 500
    total_tokens = 1500
    prompt_cache_hit_tokens = 200


class _StubMessage:
    content = "hello"


class _StubChoice:
    message = _StubMessage()


class _StubResponse:
    choices = [_StubChoice()]
    usage = _StubUsage()


class _StubCompletions:
    async def create(self, **kwargs):
        return _StubResponse()


class _StubChat:
    completions = _StubCompletions()


class _StubClient:
    chat = _StubChat()


def test_agent_run_records_cost_and_tokens() -> None:
    agent = OpenAICompatibleAgent(api_key="test-key", model="deepseek-flash")
    agent.client = _StubClient()

    trace = asyncio.run(agent.run(Task(id="t", input={"prompt": "hi"})))

    assert trace.output == "hello"
    assert trace.metadata["prompt_tokens"] == 1000
    assert trace.metadata["completion_tokens"] == 500
    assert trace.metadata["cache_hit_tokens"] == 200
    assert trace.metadata["cache_miss_tokens"] == 800
    # 800 uncached * $0.30 + 200 cached * $0.006 + 500 output * $1.20 per 1M.
    assert trace.cost_usd == 0.0008412
