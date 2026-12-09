"""Known per-model request settings. Unknown model ids still work with conservative defaults.

Sources (checked 2026-12-09, see docs/PLAN.md): Gemini thinking levels per model from the official
thinking docs; Groq strict structured-output support and reasoning parameters from the Groq docs.
Default priorities come from the live benchmark on the 60 labelled threads (reports/bench, 2026-12-09):
quality and reliability measured per model, daily free-tier capacity observed from real 429s
(gemini-3.6-flash: 20 requests/day). qwen/qwen3.8-27b is supported but not a default: it failed
Groq's strict JSON validation on a large share of benchmark calls.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

DEFAULT_GEMINI_MODELS: tuple[str, ...] = ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3.6-flash")
DEFAULT_GROQ_MODELS: tuple[str, ...] = ("openai/gpt-oss-120b", "openai/gpt-oss-20b")


@dataclass(frozen=True)
class ModelSpec:
    provider: str
    model: str
    # Gemini: thinkingLevel to request (lowest the model allows). None = leave unset.
    thinking_level: Optional[str] = None
    # Groq: use strict json_schema (constrained decoding) vs best-effort.
    strict_json: bool = False
    reasoning_effort: Optional[str] = None
    include_reasoning: Optional[bool] = None
    # Proactive pacing; None = rely on 429 handling only (Gemini free limits are not published).
    rpm: Optional[int] = None
    # Gemini: only models below 3.6 honour temperature (3.6+/4 ignore it and will reject it later).
    temperature: Optional[float] = None


_KNOWN: dict[str, ModelSpec] = {
    # Gemini: "minimal" is the cheapest level where supported; Gemini 4 / 3.8-flash start at "low".
    "gemini-3.6-flash": ModelSpec("gemini", "gemini-3.6-flash", thinking_level="MINIMAL"),
    "gemini-3.5-flash-lite": ModelSpec("gemini", "gemini-3.5-flash-lite", thinking_level="MINIMAL", temperature=0.0),
    "gemini-3.1-flash-lite": ModelSpec("gemini", "gemini-3.1-flash-lite", thinking_level="MINIMAL", temperature=0.0),
    "gemini-3.8-flash": ModelSpec("gemini", "gemini-3.8-flash", thinking_level="LOW"),
    "gemini-4-hydrogen": ModelSpec("gemini", "gemini-4-hydrogen", thinking_level="LOW"),
    # Groq free plan: 30 RPM, 1K RPD, 8K TPM, 200K TPD for each of these (rate-limits page).
    "openai/gpt-oss-120b": ModelSpec("groq", "openai/gpt-oss-120b", strict_json=True, reasoning_effort="low",
                                     include_reasoning=False, rpm=30),
    "openai/gpt-oss-20b": ModelSpec("groq", "openai/gpt-oss-20b", strict_json=True, reasoning_effort="low",
                                    include_reasoning=False, rpm=30),
    "qwen/qwen3.8-27b": ModelSpec("groq", "qwen/qwen3.8-27b", strict_json=True, reasoning_effort="none", rpm=30),
}


def spec_for(provider: str, model: str) -> ModelSpec:
    known = _KNOWN.get(model)
    if known and known.provider == provider:
        return known
    return ModelSpec(provider=provider, model=model)
