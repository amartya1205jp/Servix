"""Service-level behaviour: admission control, bounded queue, deadlines, duplicates, degraded mode,
and the Step 1 review findings. Real mock tool server in-process; fake LLM providers."""
from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager

import httpx
import pytest

from servix.config import RetryPolicy
from servix.deadline import Deadline
from servix.llm.router import ModelRouter
from servix.llm.types import FailureKind
from servix.main import create_app
from servix.models.trace import Trace
from servix.pipeline.booking import BookingPlan, SlotRequest, TicketDraft, book_and_create
from servix.pipeline.calendar import BookingCalendar
from servix.pipeline.identity import resolve_identity
from servix.pipeline.preprocess import prepare
from servix.schema_check import ticket_schema_errors

from .conftest import LABELLED, RecordingTransport, make_settings, make_thread, make_tools
from .fakes import FakeAdapter, extraction, fail

SHORT = RetryPolicy(max_attempts=4, attempt_timeout_s=0.3, backoff_base_s=0, backoff_cap_s=0, min_attempt_s=0.05)

from datetime import date


def thread_json(tid="D001", new_id=None):
    t = json.loads((LABELLED / "threads" / f"{tid}.json").read_text())
    if new_id:
        t["thread_id"] = new_id
    return t


def fake_router(adapter: FakeAdapter, **kw) -> ModelRouter:
    return ModelRouter({"gemini": adapter}, {"gemini": ("g1",)}, ("gemini",), concurrency={"gemini": 4},
                       min_attempt_s=0.05, **kw)


@asynccontextmanager
async def client(transport, router=None, **settings_kw):
    app = create_app(settings=make_settings(**settings_kw), transport=transport, router=router, use_env_router=False)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://agent", timeout=60) as c:
            c.app = app
            yield c


def tickets(mock, tid):
    return [t for t in mock.TICKETS if t["thread_id"] == tid]


# ----------------------------------------------------------------------------- LLM path end to end
async def test_llm_extraction_books_the_requested_slot_and_counts_usage(mock_server, recording):
    x = extraction(intent="service_booking", issue_category="periodic_service",
                   slot_requests=[{"date": "2027-01-16", "window": "afternoon", "time_text": None, "msg": "m3"}], wants_slot=True)
    async with client(recording, fake_router(FakeAdapter("gemini", {"g1": [x]}, tokens=(2100, 250)))) as c:
        r = await c.post("/process", json=thread_json("D001"))
    body = r.json()
    assert r.status_code == 200 and ticket_schema_errors(body) == []
    assert body["booking"]["status"] == "booked" and body["booking"]["slot_id"] == "S0116A"
    assert body["usage"] == {"llm_calls": 1, "prompt_tokens": 2100, "completion_tokens": 250}
    assert body["needs_human"] is False


async def test_escalated_ticket_with_needs_human_false_over_http(mock_server, recording):
    x = extraction(intent="complaint", mood="angry", legal_threat=True)
    async with client(recording, fake_router(FakeAdapter("gemini", {"g1": [x]}))) as c:
        body = (await c.post("/process", json=thread_json("D021"))).json()
    assert body["escalation"] == {"escalate": True, "reason": "legal_threat"} and body["needs_human"] is False


async def test_provider_failure_falls_back_to_rules_with_safety_and_legal_escalation(mock_server, recording):
    adapter = FakeAdapter("gemini", {"g1": [fail(FailureKind.TRANSIENT, status=503)]})
    async with client(recording, fake_router(adapter)) as c:
        legal = (await c.post("/process", json=thread_json("D021"))).json()
        safety = (await c.post("/process", json=thread_json("D029"))).json()
    assert legal["escalation"]["reason"] == "legal_threat" and legal["booking"]["ticket_id"]
    assert safety["escalation"]["reason"] == "safety_risk" and safety["booking"]["ticket_id"]
    assert legal["usage"]["llm_calls"] == 1  # the failed provider call is still counted
    assert len(tickets(mock_server, "D021")) == 1 and len(tickets(mock_server, "D029")) == 1


async def test_no_keys_means_rules_only_and_zero_llm_usage(mock_server, recording):
    async with client(recording) as c:
        body = (await c.post("/process", json=thread_json("D001"))).json()
    assert body["usage"]["llm_calls"] == 0 and body["booking"]["status"] == "awaiting_customer"


# ----------------------------------------------------------------------------- concurrency / backpressure
async def test_burst_is_bounded_and_rejected_requests_claim_no_ticket(mock_server, recording):
    slow = FakeAdapter("gemini", {"g1": [0.3]})
    async with client(recording, fake_router(slow), max_concurrent_threads=3, max_queued_threads=4,
                      queue_wait_s=0.1) as c:
        results = await asyncio.gather(*[c.post("/process", json=thread_json("D001", f"BURST-{i}")) for i in range(20)])
        metrics = (await c.get("/metrics")).json()
    ok = [r for r in results if r.status_code == 200]
    refused = [r for r in results if r.status_code == 503]
    assert len(ok) + len(refused) == 20 and refused and ok
    assert all(r.headers.get("retry-after") for r in refused)
    assert metrics["peak_active"] <= 3 and metrics["peak_queue"] <= 4
    created = {t["thread_id"] for t in mock_server.TICKETS}
    assert created == {r.json()["thread_id"] for r in ok}  # tickets exist exactly for the 200s


async def test_queue_wait_is_bounded(mock_server, recording):
    slow = FakeAdapter("gemini", {"g1": [1.0]})
    async with client(recording, fake_router(slow), max_concurrent_threads=1, max_queued_threads=5,
                      queue_wait_s=0.2) as c:
        first = asyncio.create_task(c.post("/process", json=thread_json("D001", "Q-1")))
        await asyncio.sleep(0.05)
        t0 = time.perf_counter()
        second = await c.post("/process", json=thread_json("D001", "Q-2"))
        waited = time.perf_counter() - t0
        await first
    assert second.status_code == 503 and second.json()["reason"] == "queue_wait_timeout" and waited < 0.8
    assert tickets(mock_server, "Q-2") == []


async def test_concurrent_duplicates_of_one_thread_create_exactly_one_ticket(mock_server, recording):
    x = extraction(intent="service_booking",
                   slot_requests=[{"date": "2027-01-16", "window": "afternoon", "time_text": None, "msg": "m3"}], wants_slot=True)
    async with client(recording, fake_router(FakeAdapter("gemini", {"g1": [x]}))) as c:
        results = await asyncio.gather(*[c.post("/process", json=thread_json("D001")) for _ in range(6)])
    assert all(r.status_code == 200 for r in results)
    assert len({r.json()["booking"]["ticket_id"] for r in results}) == 1
    assert len(tickets(mock_server, "D001")) == 1


async def test_lock_wait_is_bounded_and_returns_409(mock_server, recording):
    slow = FakeAdapter("gemini", {"g1": [1.0]})
    async with client(recording, fake_router(slow), lock_wait_s=0.2) as c:
        first = asyncio.create_task(c.post("/process", json=thread_json("D001")))
        await asyncio.sleep(0.05)
        second = await c.post("/process", json=thread_json("D001"))
        assert (await first).status_code == 200
    assert second.status_code == 409 and second.json()["error"] == "thread_in_progress"
    assert len(tickets(mock_server, "D001")) == 1


async def test_no_request_exceeds_its_deadline_and_ticket_is_still_created(mock_server, recording):
    hanging = FakeAdapter("gemini", {"g1": [60.0]})
    r = ModelRouter({"gemini": hanging}, {"gemini": ("g1",)}, ("gemini",), concurrency={"gemini": 4},
                    attempt_timeout_s=60, min_attempt_s=0.05)
    async with client(recording, r, request_deadline_s=4.0, ticket_reserve_s=1.5, availability_reserve_s=0.5,
                      ticket_policy=SHORT) as c:
        t0 = time.perf_counter()
        res = await c.post("/process", json=thread_json("D021"))
        elapsed = time.perf_counter() - t0
    body = res.json()
    assert res.status_code == 200 and elapsed < 4.0
    assert body["booking"]["ticket_id"] and body["escalation"]["reason"] == "legal_threat"  # rules fallback


async def test_chunked_body_over_the_limit_is_rejected(mock_server, recording):
    async def gen():
        for _ in range(30):
            yield b"x" * 50_000

    async with client(recording) as c:
        r = await c.post("/process", content=gen(), headers={"content-type": "application/json"})
    assert r.status_code == 413 and mock_server.TICKETS == []


# ----------------------------------------------------------------------------- Step 1 review findings
async def test_client_timeout_after_commit_then_idempotent_replay(mock_server):
    """The first create_ticket commits on the server but the response arrives after our hard
    per-attempt timeout; the retry with the same key replays instead of duplicating."""
    inner = httpx.ASGITransport(app=mock_server.app)

    class SlowAfterCommit(httpx.AsyncBaseTransport):
        n = 0

        async def handle_async_request(self, request):
            resp = await inner.handle_async_request(request)  # server has committed by now
            if request.url.path == "/create_ticket" and SlowAfterCommit.n == 0:
                SlowAfterCommit.n += 1
                await asyncio.sleep(2.0)  # response "lost" beyond the attempt timeout
            return resp

    policy = RetryPolicy(max_attempts=5, attempt_timeout_s=0.3, backoff_base_s=0, backoff_cap_s=0, min_attempt_s=0.05)
    tools = make_tools(SlowAfterCommit(), policy)
    trace = Trace("TO-1")
    cal = BookingCalendar(date(2027, 1, 13), date(2027, 1, 12), date(2027, 2, 6), 14)
    out = await book_and_create(
        BookingPlan("service_booking", SlotRequest(date(2027, 1, 14), "morning", True), False, True),
        TicketDraft("TO-1", "C0004", "service_booking", "s", False), tools=tools, calendar=cal,
        slot_deadline=Deadline.after(10), ticket_deadline=Deadline.after(10), trace=trace)
    assert out.status == "booked" and trace.ticket_replayed
    assert [a.outcome for a in trace.tool_attempts if a.operation == "create_ticket"] == ["timeout", "ok"]
    assert len(tickets(mock_server, "TO-1")) == 1


async def test_slow_lookups_cannot_consume_the_ticket_reserve(mock_server):
    inner = httpx.ASGITransport(app=mock_server.app)

    class SlowLookups(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            if request.url.path == "/customer_lookup":
                await asyncio.sleep(30)
            return await inner.handle_async_request(request)

    async with client(SlowLookups(), request_deadline_s=4.0, ticket_reserve_s=2.0, ticket_policy=SHORT,
                      lookup_policy=RetryPolicy(max_attempts=5, attempt_timeout_s=10, backoff_base_s=0,
                                                backoff_cap_s=0, min_attempt_s=0.05)) as c:
        t0 = time.perf_counter()
        body = (await c.post("/process", json=thread_json("D021"))).json()
        elapsed = time.perf_counter() - t0
    assert body["booking"]["ticket_id"] is not None and elapsed < 4.0  # create_ticket still had its reserve
    assert len(tickets(mock_server, "D021")) == 1


async def test_newer_phone_lookup_failure_marks_identity_unverified(mock_server):
    """Older number resolves; the newer number's lookup fails. Accepting silently could attach the
    ticket to the wrong customer, so identity is flagged unless the record lists that number."""
    inner = httpx.ASGITransport(app=mock_server.app)

    class FailNewPhone(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            if request.url.params.get("phone") == "+919999988888":
                return httpx.Response(503, json={"error": "service_unavailable"})
            return await inner.handle_async_request(request)

    t = make_thread(["hi"], phone="+917232425978").model_dump(mode="json")
    t["messages"].append({**t["messages"][0], "id": "m2", "phone": "+919999988888", "ts": "2027-01-13T13:00:00+05:30"})
    from servix.models.thread import Thread
    p = prepare(Thread.model_validate(t), make_settings())
    res = await resolve_identity(p, make_tools(FailNewPhone(), RetryPolicy(2, 1, 0, 0, 0.05)), Deadline.after(5), Trace("x"))
    assert res.customer.customer_id == "C0001" and res.unverified and res.lookup_failed
