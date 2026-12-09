"""Shared fixtures.

The real, unmodified mock tool server (mock-tools/app.py) is loaded in-process by file path and
reached through ``httpx.ASGITransport``, so integration tests exercise its genuine failure,
idempotency and slot logic without Docker. Its injected delays are set to zero for speed.
"""
from __future__ import annotations

import importlib.util
import json
import random
import sys
from pathlib import Path
from typing import Callable, Optional

import httpx
import pytest

from servix.config import RetryPolicy, Settings
from servix.models.thread import Thread
from servix.models.trace import Trace
from servix.tools.client import MockToolsClient

REPO = Path(__file__).resolve().parents[2]
LABELLED = REPO / "dev" / "labelled"
UNLABELLED = REPO / "dev" / "unlabelled"
MOCK_BASE = "http://mock-tools.test"


def _load_mock_module():
    name = "trackaroo_mock_tools"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO / "mock-tools" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


@pytest.fixture
def mock_server():
    """Fresh mock state, no delay, no random failures (tests opt in to failures explicitly)."""
    mod = _load_mock_module()
    mod.cfg.failure_rate = 0.0
    mod.cfg.min_delay_ms = 0
    mod.cfg.max_delay_ms = 0
    mod.cfg.rng = random.Random(1234)
    mod.load_state()
    return mod


class RecordingTransport(httpx.AsyncBaseTransport):
    """Wraps a transport, records every request, and can run a hook before forwarding."""

    def __init__(self, inner: httpx.AsyncBaseTransport,
                 before: Optional[Callable[[httpx.Request, int], None]] = None) -> None:
        self.inner = inner
        self.before = before
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.before:
            self.before(request, len(self.requests))
        return await self.inner.handle_async_request(request)

    def paths(self) -> list[str]:
        return [r.url.path for r in self.requests]


@pytest.fixture
def recording(mock_server) -> RecordingTransport:
    return RecordingTransport(httpx.ASGITransport(app=mock_server.app))


FAST = RetryPolicy(max_attempts=10, attempt_timeout_s=5.0, backoff_base_s=0.0, backoff_cap_s=0.0, min_attempt_s=0.1)


def make_settings(**overrides) -> Settings:
    base = dict(mock_tools_url=MOCK_BASE, llm_provider=None, llm_model=None, llm_api_key=None,
                lookup_policy=FAST, availability_policy=FAST, ticket_policy=FAST, ticket_reserve_s=55.0)
    base.update(overrides)
    return Settings(**base).validate()


@pytest.fixture
def settings() -> Settings:
    return make_settings()


async def _no_sleep(_: float) -> None:
    return None


def make_tools(transport: httpx.AsyncBaseTransport, policy: RetryPolicy = FAST, sleep=_no_sleep) -> MockToolsClient:
    http = httpx.AsyncClient(base_url=MOCK_BASE, transport=transport)
    return MockToolsClient(http, lookup_policy=policy, availability_policy=policy, ticket_policy=policy,
                           rng=random.Random(7), sleep=sleep)


@pytest.fixture
def trace() -> Trace:
    return Trace(thread_id="T-test")


def load_thread(thread_id: str) -> Thread:
    for base in (LABELLED, UNLABELLED):
        p = base / "threads" / f"{thread_id}.json"
        if p.exists():
            return Thread.model_validate_json(p.read_text(encoding="utf-8"))
    raise FileNotFoundError(thread_id)


def load_label(thread_id: str) -> dict:
    return json.loads((LABELLED / "labels" / f"{thread_id}.json").read_text(encoding="utf-8"))


def all_thread_files() -> list[Path]:
    return sorted((LABELLED / "threads").glob("*.json")) + sorted((UNLABELLED / "threads").glob("*.json"))


def make_thread(texts: list[str], *, now: str = "2027-01-13T12:00:00+05:30", phone: str = "+917232425978",
                thread_id: str = "SYN-1", types: Optional[list[str]] = None) -> Thread:
    msgs = [{"id": f"m{i + 1}", "channel": "whatsapp", "sender": "customer", "phone": phone,
             "ts": now, "type": (types[i] if types else "text"), "text": t} for i, t in enumerate(texts)]
    return Thread.model_validate({"thread_id": thread_id, "dealership": "Sharma Motors Service, Bengaluru",
                                  "now": now, "messages": msgs})
