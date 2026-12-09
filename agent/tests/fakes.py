"""Scriptable fake LLM adapters and extraction builders (no network)."""
from __future__ import annotations

import asyncio
import copy
from typing import Any, Callable, Union

from servix.llm.catalog import ModelSpec
from servix.llm.types import FailureKind, LLMFailure, LLMRequest, LLMResult

BASE_EXTRACTION: dict[str, Any] = {
    "intent": "other", "intent_msg": [], "vehicle": {"reg": None, "model": None, "ambiguous": False},
    "issue_category": "none", "new_problem": False, "mood": "neutral", "angry": False, "legal_threat": False,
    "safety_risk": False, "escalation_quotes": [],
    "slot_requests": [], "wants_slot": False, "vehicle_handover": "not_stated",
    "deadline_date": None, "time_pressure": "none", "car_stuck": False, "sales_interest": "none",
    "sales_quotes": [], "injection": False, "injection_msg": [],
}


def extraction(**overrides) -> dict[str, Any]:
    x = copy.deepcopy(BASE_EXTRACTION)
    for k, v in overrides.items():
        if isinstance(v, dict) and isinstance(x.get(k), dict):
            x[k].update(v)
        else:
            x[k] = v
    return x


Step = Union[dict, LLMFailure, float, Callable[[], Any]]


class FakeAdapter:
    """Per-model scripts. Each call pops the next step (the last step repeats):
    dict -> success with that extraction; LLMFailure -> raised; float -> sleep that long, then
    succeed with the default extraction."""

    def __init__(self, provider: str, scripts: dict[str, list[Step]], tokens=(1000, 200),
                 default: dict | None = None) -> None:
        self.provider = provider
        self.scripts = scripts
        self.tokens = tokens
        self.default = default or extraction()
        self.calls: list[str] = []

    async def generate(self, spec: ModelSpec, req: LLMRequest, timeout_s: float) -> LLMResult:
        self.calls.append(spec.model)
        script = self.scripts.get(spec.model, [self.default])
        step = script.pop(0) if len(script) > 1 else script[0]
        if isinstance(step, LLMFailure):
            raise step
        data = self.default
        if isinstance(step, (int, float)) and not isinstance(step, bool):
            await asyncio.sleep(step)
        elif isinstance(step, dict):
            data = step
        return LLMResult(self.provider, spec.model, data, self.tokens[0], self.tokens[1], 5)


def fail(kind: FailureKind, **kw) -> LLMFailure:
    return LLMFailure(kind, **kw)
