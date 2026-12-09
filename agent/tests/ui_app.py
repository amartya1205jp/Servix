"""Test-only Servix app for the deterministic browser suite (never shipped: the Docker image copies
only agent/servix).

The real app and pipeline, with ONE difference: the AI provider is a scripted adapter, so browser
tests never depend on Gemini/Groq availability. Mock tools are the real (unmodified) mock server,
started fresh for every run by scripts/ui_test_stack.py.

Run: MOCK_TOOLS_URL=http://127.0.0.1:18081 uvicorn tests.ui_app:app --port 18000  (cwd: agent/)
"""
from __future__ import annotations

import copy

from servix.config import load_settings
from servix.llm.catalog import ModelSpec
from servix.llm.router import ModelRouter
from servix.llm.types import LLMRequest, LLMResult
from servix.main import create_app

from servix.demo import api as demo_api
from servix.demo.ratelimit import SlidingWindow

from .fakes import extraction
from .scenarios import SCENARIOS

MODEL = "scripted-test-model"

# Distinctive customer text -> what a correct reading of that sample looks like (tests/scenarios.py).
SCRIPTS: list[tuple[str, dict]] = list(SCENARIOS.values())


class ScriptedAdapter:
    provider = "gemini"

    def __init__(self) -> None:
        self.calls = 0

    async def generate(self, spec: ModelSpec, req: LLMRequest, timeout_s: float) -> LLMResult:
        self.calls += 1
        data = next((copy.deepcopy(x) for needle, x in SCRIPTS if needle in req.user), extraction())
        return LLMResult("gemini", spec.model, data, 1500, 150, 40)


def build() -> object:
    # Test-only: the browser suite reads ~10 samples per run, above the public preview's 8-a-minute limit.
    demo_api._process_limit = SlidingWindow(limit=120, window_s=60)
    settings = load_settings()
    router = ModelRouter({"gemini": ScriptedAdapter()}, {"gemini": (MODEL,)}, ("gemini",), concurrency={"gemini": 4})
    return create_app(settings=settings, router=router, use_env_router=False)


app = build()
