"""Tests for the baseline LLM agent configuration."""

from __future__ import annotations

from verdict.agents.llm import OpenAICompatibleAgent


def test_agent_has_protocol_name() -> None:
    agent = OpenAICompatibleAgent(api_key="test-key", model="test-model")

    assert agent.name == "openai-compatible:test-model"
