"""Token-based cost estimation for OpenAI-compatible LLM agents.

Rates are USD per 1M tokens and are intentionally conservative: where a
provider publishes peak and off-peak rates, Verdict uses the peak rate as an
upper-bound estimate so costs are never understated. Estimates are for
comparison, not billing; verify against your provider invoice.

Override any model's rates with environment variables when prices change:

    VERDICT_INPUT_PRICE_PER_MTOK      uncached input, USD / 1M tokens
    VERDICT_OUTPUT_PRICE_PER_MTOK     output, USD / 1M tokens
    VERDICT_CACHE_HIT_PRICE_PER_MTOK  cached input (optional)
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPrice:
    """Price of a model in USD per 1M tokens."""

    input_per_mtok: float
    output_per_mtok: float
    cache_hit_per_mtok: float | None = None


# List prices in USD per 1M tokens (peak rates where providers vary by time).
MODEL_PRICES: dict[str, ModelPrice] = {
    # DeepSeek: peak rates, off-peak is 50% lower.
    "deepseek-flash": ModelPrice(0.30, 1.20, 0.006),
    "deepseek-v4-pro": ModelPrice(1.32, 3.96, 0.044),
    # Legacy alias still accepted by the API; estimated at Flash rates.
    "deepseek-chat": ModelPrice(0.30, 1.20, 0.006),
    # OpenAI.
    "gpt-4o-mini": ModelPrice(0.15, 0.60, 0.075),
    "gpt-4o": ModelPrice(2.50, 10.00, 1.25),
}


def _env_float(name: str) -> float | None:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if value >= 0 else None


def _override_price() -> ModelPrice | None:
    input_price = _env_float("VERDICT_INPUT_PRICE_PER_MTOK")
    output_price = _env_float("VERDICT_OUTPUT_PRICE_PER_MTOK")
    if input_price is None or output_price is None:
        return None
    return ModelPrice(
        input_price,
        output_price,
        _env_float("VERDICT_CACHE_HIT_PRICE_PER_MTOK"),
    )


def get_model_price(model: str) -> ModelPrice | None:
    """Return rates for a model, preferring environment overrides.

    Matches exact names plus provider-prefixed or dated variants such as
    ``deepseek/deepseek-flash`` and ``gpt-4o-mini-2024-07-18``.
    """
    override = _override_price()
    if override is not None:
        return override

    name = (model or "").strip().lower()
    if not name:
        return None
    if name in MODEL_PRICES:
        return MODEL_PRICES[name]
    if "/" in name:
        name = name.rsplit("/", 1)[-1]
        if name in MODEL_PRICES:
            return MODEL_PRICES[name]
    for known in sorted(MODEL_PRICES, key=len, reverse=True):
        if name.startswith(known):
            return MODEL_PRICES[known]
    return None


def estimate_cost(
    model: str,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    *,
    cache_hit_tokens: int = 0,
) -> float | None:
    """Estimate USD cost from token usage.

    Cached prompt tokens (when reported by the provider) are billed at the
    cache-hit rate; remaining prompt tokens use the uncached input rate.
    Returns None when the model has no known price or usage is missing.
    """
    price = get_model_price(model)
    if price is None or prompt_tokens is None or completion_tokens is None:
        return None

    prompt = max(0, int(prompt_tokens))
    completion = max(0, int(completion_tokens))
    hit = max(0, min(int(cache_hit_tokens or 0), prompt))
    miss = prompt - hit
    cache_rate = (
        price.cache_hit_per_mtok
        if price.cache_hit_per_mtok is not None
        else price.input_per_mtok
    )
    cost = (
        miss * price.input_per_mtok
        + hit * cache_rate
        + completion * price.output_per_mtok
    ) / 1_000_000
    return round(cost, 8)
