"""HTTP-level tests: the FastAPI app wired to the real (in-process) mock server."""
from __future__ import annotations

import json
import random
from contextlib import asynccontextmanager

import httpx
import pytest

from servix.main import create_app
from servix.schema_check import ticket_schema_errors

from .conftest import LABELLED, RecordingTransport, all_thread_files, make_settings


@asynccontextmanager
async def agent_client(transport):
    app = create_app(settings=make_settings(), transport=transport)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://agent") as c:
            yield c


async def test_health(recording):
    async with agent_client(recording) as c:
        r = await c.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert recording.requests == []  # health never touches the flaky tool server


async def test_valid_thread_returns_schema_exact_ticket(mock_server, recording):
    thread = json.loads((LABELLED / "threads" / "D001.json").read_text())
    async with agent_client(recording) as c:
        r = await c.post("/process", json=thread)
    assert r.status_code == 200
    body = r.json()
    assert ticket_schema_errors(body) == []
    assert body["thread_id"] == "D001" and body["customer_id"] == "C0004"
    assert body["usage"] == {"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0}  # honest: no LLM yet
    assert len([t for t in mock_server.TICKETS if t["thread_id"] == "D001"]) == 1


@pytest.mark.parametrize("payload", [
    {"thread_id": "X"},  # missing fields
    {"thread_id": "X", "dealership": "d", "now": "2027-01-13T12:00:00+05:30", "messages": [], "extra": 1},
    "not json",
])
async def test_invalid_input_is_422_and_creates_no_ticket(mock_server, recording, payload):
    async with agent_client(recording) as c:
        if isinstance(payload, str):
            r = await c.post("/process", content=payload, headers={"content-type": "application/json"})
        else:
            r = await c.post("/process", json=payload)
    assert r.status_code == 422 and r.json()["error"] == "invalid_thread"
    assert "input" not in json.dumps(r.json())  # submitted values are not echoed back
    assert mock_server.TICKETS == [] and recording.requests == []


async def test_oversized_body_is_rejected(mock_server, recording):
    async with agent_client(recording) as c:
        r = await c.post("/process", content=b"x" * 1_100_000, headers={"content-type": "application/json"})
    assert r.status_code == 413 and mock_server.TICKETS == []


async def test_tool_server_down_still_returns_valid_degraded_ticket(mock_server):
    class Down(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            raise httpx.ConnectError("unreachable")

    thread = json.loads((LABELLED / "threads" / "D021.json").read_text())
    s = make_settings(request_deadline_s=6.0, ticket_reserve_s=3.0,
                      ticket_policy=make_settings().ticket_policy.__class__(
                          max_attempts=3, attempt_timeout_s=0.5, backoff_base_s=0, backoff_cap_s=0, min_attempt_s=0.1))
    app = create_app(settings=s, transport=Down())
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://agent") as c:
            r = await c.post("/process", json=thread)
    body = r.json()
    assert r.status_code == 200 and ticket_schema_errors(body) == []
    assert body["needs_human"] is True and body["booking"]["ticket_id"] is None
    assert body["escalation"] == {"escalate": True, "reason": "legal_threat"}  # safeguard still applied


async def test_full_dev_set_under_injected_failures(mock_server, recording):
    """All 100 dev threads, 30% injected failures: every response valid, one ticket per thread,
    never an /admin call, never a booking in rules-only mode."""
    mock_server.cfg.failure_rate = 0.3
    mock_server.cfg.rng = random.Random(2027)
    files = all_thread_files()
    async with agent_client(recording) as c:
        for f in files:
            r = await c.post("/process", json=json.loads(f.read_text()))
            assert r.status_code == 200, f.stem
            assert ticket_schema_errors(r.json()) == [], f.stem
    per_thread = {}
    for t in mock_server.TICKETS:
        per_thread[t["thread_id"]] = per_thread.get(t["thread_id"], 0) + 1
    assert set(per_thread) == {f.stem for f in files}
    assert all(n == 1 for n in per_thread.values())
    assert not any(t["slot_id"] for t in mock_server.TICKETS)
    assert not any(p.startswith("/admin") for p in recording.paths())
    assert any(r.url.path == "/create_ticket" for r in recording.requests)
