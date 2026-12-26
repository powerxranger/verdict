"""LLM-as-judge scoring for open-ended travel plans.

The judge sends the traveler request plus a compact version of Roamly's
structured plan to an OpenAI-compatible chat model with a fixed rubric, then
turns the per-criterion 1-5 scores into Verdict metrics:

- ``judge_<criterion>`` metrics carry the normalized sub-score and rationale
  (no pass/fail)
- ``plan_quality`` is the headline metric: pass when the mean of the five
  criteria is at or above the threshold, score normalized to 0..1

Environment overrides (falling back to the agent's VERDICT_LLM_* settings):
    VERDICT_JUDGE_API_KEY / VERDICT_JUDGE_BASE_URL / VERDICT_JUDGE_MODEL
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any

from openai import AsyncOpenAI

from verdict.metrics import metric
from verdict.pricing import estimate_cost
from verdict.schemas import MetricResult, RunResult

RUBRIC: dict[str, str] = {
    "itinerary_quality": (
        "The day-by-day plan is coherent, realistically paced, geographically sensible "
        "(no needless backtracking), and fits the requested trip length and interests."
    ),
    "grounding": (
        "Specific, plausible recommendations (hotels, transit, weather, venues) with no "
        "obvious fabrications, contradictions, or impossible logistics; fares, durations, "
        "and budget arithmetic are internally consistent."
    ),
    "personalization": (
        "Respects the traveler's origin, budget, season/dates, group composition, stated "
        "interests, and any requirements from earlier turns."
    ),
    "completeness": (
        "Covers transit (including return), stays, weather, budget, a full daily itinerary, "
        "and practical recommendations."
    ),
    "clarity": "The answer is well organized, readable, and actionable.",
}

SYSTEM_PROMPT = (
    "You are a strict, fair reviewer of AI-generated travel plans.\n"
    "Score the plan on five criteria from 1 (poor) to 5 (excellent):\n"
    + "\n".join(f"- {name}: {description}" for name, description in RUBRIC.items())
    + "\n\nScore anchors for every criterion:\n"
    "- 5: would use as-is; nothing worth fixing.\n"
    "- 4: good; at most cosmetic nits (wording, formatting, a slightly generic tip).\n"
    "- 3: usable but needs at least one real fix.\n"
    "- 2: several real problems, or one serious defect.\n"
    "- 1: wrong, unusable, or contradicts the request.\n\n"
    "Material defects include: budget figures that do not add up or contradict the stated "
    "budget; dates or seasons that contradict the request or the recommended activities; "
    "arrival, transfer, or return-flight logistics left unresolved or infeasible; a "
    "requirement from an earlier turn that was dropped or contradicted; needless "
    "backtracking; excessive hotel changes for the trip style; or unjustified upgrades "
    "the traveler did not ask for.\n"
    "Cap rule: if a material defect is present, the affected criterion cannot score above "
    "3, and the overall plan cannot be a 4 or 5. If you mention a material defect in a "
    "rationale, the score must reflect it. A polished plan with a material defect is not "
    "a 4.\n\n"
    "Before scoring, check: (1) whether the budget adds up and fits the traveler's budget; "
    "(2) whether dates and season are consistent with the request and activities; "
    "(3) in multi-turn conversations, whether earlier requirements are still respected; "
    "(4) whether the route order makes sense for the arrival and departure cities.\n"
    "Judge only what is in the response. Do not reward length or polish alone, and do not "
    "default to 4: use the full 1-5 range.\n"
    "Return ONLY a JSON object with this exact shape:\n"
    '{"scores": {'
    + ", ".join(f'"{name}": int' for name in RUBRIC)
    + '}, "rationales": {'
    + ", ".join(f'"{name}": str' for name in RUBRIC)
    + "}}\nEach rationale must be one short sentence."
)

_MAX_LIST_ITEMS = 12
_MAX_STRING_CHARS = 360


def _clip(value: Any, limit: int = _MAX_STRING_CHARS) -> Any:
    if isinstance(value, str) and len(value) > limit:
        return value[: limit - 1] + "..."
    return value


def _compact(value: Any, depth: int = 0) -> Any:
    """Shrink nested plan data so the judge prompt stays bounded.

    Dict keys are always kept (plans have many top-level sections); only long
    strings and long lists are clipped.
    """
    if depth > 5:
        return _clip(str(value), 120)
    if isinstance(value, str):
        return _clip(value)
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(key): _compact(item, depth + 1) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_compact(item, depth + 1) for item in list(value)[:_MAX_LIST_ITEMS]]
    return _clip(str(value), 120)


def build_judge_payload(result: dict[str, Any], *, max_chars: int = 24000) -> str:
    """Compact JSON view of a Roamly result for the judge prompt."""
    plan = result.get("plan") if isinstance(result.get("plan"), dict) else {}
    view = {
        "response_type": result.get("response_type"),
        "destination": result.get("destination"),
        "answer": _clip(str(result.get("answer") or ""), 3500),
        "plan": _compact(plan),
    }
    text = json.dumps(view, ensure_ascii=False, indent=1)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n... [truncated]"
    return text


def _parse_json_object(text: str) -> dict[str, Any]:
    """Parse the first JSON object in the text, ignoring code fences and trailing prose."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z]*\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    start = stripped.find("{")
    if start == -1:
        raise ValueError("judge response did not contain a JSON object")
    try:
        data, _end = json.JSONDecoder().raw_decode(stripped[start:])
    except json.JSONDecodeError as exc:
        raise ValueError(f"judge response is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("judge response is not a JSON object")
    return data


def parse_judge_response(text: str) -> tuple[dict[str, int], dict[str, str]]:
    """Validate the judge's JSON: every rubric criterion needs an integer 1-5."""
    data = _parse_json_object(text)

    raw_scores = data.get("scores")
    if not isinstance(raw_scores, dict):
        raise ValueError("judge response is missing 'scores'")
    raw_rationales = data.get("rationales") if isinstance(data.get("rationales"), dict) else {}

    scores: dict[str, int] = {}
    for name in RUBRIC:
        if name not in raw_scores:
            raise ValueError(f"judge response is missing score for '{name}'")
        value = raw_scores[name]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"score for '{name}' is not a number: {value!r}")
        rounded = int(round(value))
        if not 1 <= rounded <= 5:
            raise ValueError(f"score for '{name}' is out of range 1-5: {value!r}")
        scores[name] = rounded

    rationales = {
        name: str(raw_rationales.get(name, "")).strip()[:400] for name in RUBRIC
    }
    return scores, rationales


class PlanJudge:
    """Score Roamly travel plans with an OpenAI-compatible LLM judge."""

    def __init__(
        self,
        model: str | None = None,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        threshold: float = 3.5,
        temperature: float = 0.0,
        max_tokens: int = 800,
        timeout: float = 90.0,
    ) -> None:
        deepseek_key = os.getenv("DEEPSEEK_API_KEY")
        openai_key = os.getenv("OPENAI_API_KEY")

        self.api_key = (
            api_key
            or os.getenv("VERDICT_JUDGE_API_KEY")
            or os.getenv("VERDICT_LLM_API_KEY")
            or openai_key
            or deepseek_key
        )
        if not self.api_key:
            raise RuntimeError(
                "No LLM API key found for the judge. Set VERDICT_JUDGE_API_KEY, "
                "VERDICT_LLM_API_KEY, OPENAI_API_KEY, or DEEPSEEK_API_KEY."
            )

        explicit_base_url = (
            base_url
            or os.getenv("VERDICT_JUDGE_BASE_URL")
            or os.getenv("VERDICT_LLM_BASE_URL")
            or os.getenv("OPENAI_BASE_URL")
            or os.getenv("DEEPSEEK_BASE_URL")
        )
        explicit_model = (
            model
            or os.getenv("VERDICT_JUDGE_MODEL")
            or os.getenv("VERDICT_LLM_MODEL")
            or os.getenv("OPENAI_MODEL")
            or os.getenv("DEEPSEEK_MODEL")
        )

        using_deepseek = bool(deepseek_key and self.api_key == deepseek_key)
        self.base_url = explicit_base_url or (
            "https://api.deepseek.com" if using_deepseek else "https://api.openai.com/v1"
        )
        self.model = explicit_model or (
            "deepseek-flash" if using_deepseek else "gpt-4o-mini"
        )
        self.threshold = threshold
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.client = AsyncOpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=timeout,
        )

    async def aclose(self) -> None:
        await self.client.close()

    async def score_plan(
        self, message: str, result: dict[str, Any]
    ) -> tuple[dict[str, int], dict[str, str], dict[str, Any]]:
        """Call the judge and return (scores, rationales, usage metadata)."""
        user_prompt = (
            "Traveler request:\n"
            f"{message}\n\n"
            "Assistant response to review (JSON view of the final answer and structured plan):\n"
            f"{build_judge_payload(result)}"
        )
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        try:
            response = await self.client.chat.completions.create(
                **kwargs, response_format={"type": "json_object"}
            )
        except Exception:
            # Some OpenAI-compatible providers do not support response_format.
            response = await self.client.chat.completions.create(**kwargs)

        text = response.choices[0].message.content or ""
        scores, rationales = parse_judge_response(text)

        usage_meta: dict[str, Any] = {}
        usage = getattr(response, "usage", None)
        if usage is not None:
            prompt_tokens = getattr(usage, "prompt_tokens", None)
            completion_tokens = getattr(usage, "completion_tokens", None)
            usage_meta = {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
            }
            cost = estimate_cost(self.model, prompt_tokens, completion_tokens)
            if cost is not None:
                usage_meta["cost_usd"] = cost
        return scores, rationales, usage_meta

    async def judge_plan(
        self, message: str, result: dict[str, Any]
    ) -> list[MetricResult]:
        """Return rubric sub-score metrics plus a headline ``plan_quality`` metric."""
        try:
            scores, rationales, usage_meta = await self.score_plan(message, result)
        except Exception as exc:  # judge failure is reported, not fatal
            return [
                metric(
                    "plan_quality",
                    passed=None,
                    score=None,
                    detail=f"judge error: {type(exc).__name__}: {exc}",
                    metadata={"model": self.model, "error": str(exc)},
                )
            ]

        overall_5 = sum(scores.values()) / len(scores)
        normalized = overall_5 / 5.0
        metrics: list[MetricResult] = []
        for name in RUBRIC:
            metrics.append(
                metric(
                    f"judge_{name}",
                    score=scores[name] / 5.0,
                    detail=rationales.get(name) or f"{scores[name]}/5",
                    metadata={"raw_score": scores[name]},
                )
            )

        breakdown = ", ".join(f"{name}={scores[name]}" for name in RUBRIC)
        passed = overall_5 >= self.threshold
        metrics.append(
            metric(
                "plan_quality",
                passed=passed,
                score=normalized,
                detail=(
                    f"overall {overall_5:.2f}/5 "
                    f"(threshold {self.threshold:.1f}) | {breakdown}"
                ),
                metadata={
                    "overall_5": overall_5,
                    "threshold": self.threshold,
                    "criteria": scores,
                    "rationales": rationales,
                    "model": self.model,
                    **usage_meta,
                },
            )
        )
        return metrics


def _task_message(trace_input: dict[str, Any]) -> str:
    """Traveler message for the judge, including earlier turns for multi-turn tasks."""
    turns = trace_input.get("turns")
    if isinstance(turns, list) and len(turns) > 1:
        lines = "\n".join(
            f"Turn {index}: {text}" for index, text in enumerate(turns, start=1)
        )
        return (
            "This was a multi-turn conversation. The traveler said:\n"
            f"{lines}\n"
            "The final assistant response to review is the JSON view below."
        )
    return str(trace_input.get("message") or trace_input.get("prompt") or "")


async def judge_results(
    results: list[RunResult],
    judge: PlanJudge,
    *,
    concurrency: int = 2,
) -> None:
    """Append judge metrics to every plan result (conversation runs are skipped)."""
    semaphore = asyncio.Semaphore(max(1, concurrency))

    async def _one(result: RunResult) -> None:
        output = result.trace.output
        if not isinstance(output, dict):
            return
        if output.get("response_type") != "plan" or not isinstance(output.get("plan"), dict):
            return
        message = _task_message(result.trace.input)
        async with semaphore:
            metrics = await judge.judge_plan(message, output)
        # Replace any previous judge metrics so re-judging is idempotent.
        result.metrics = [
            existing
            for existing in result.metrics
            if existing.name != "plan_quality"
            and not existing.name.startswith("judge_")
        ]
        result.metrics.extend(metrics)

    try:
        await asyncio.gather(*(_one(result) for result in results))
    finally:
        await judge.aclose()
