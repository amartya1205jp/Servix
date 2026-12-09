"""Booking decision table and the one-ticket guarantee, against the real (in-process) mock server."""
from __future__ import annotations

import random
from datetime import date

import pytest

from servix.deadline import Deadline
from servix.models.trace import Trace
from servix.pipeline.booking import BookingPlan, SlotRequest, TicketDraft, book_and_create, idempotency_key
from servix.pipeline.calendar import BookingCalendar

from .conftest import RecordingTransport, make_tools

import httpx

CAL = BookingCalendar(date(2027, 1, 13), date(2027, 1, 12), date(2027, 2, 6), 14)


def draft(tid="B1", intent="service_booking"):
    return TicketDraft(thread_id=tid, customer_id="C0004", intent=intent, summary="s", escalate=False)


def plan(day=None, window="morning", confirmed=True, intent="service_booking", unclear=False, allow=True):
    req = SlotRequest(day=day, window=window, confirmed=confirmed) if day else None
    return BookingPlan(intent=intent, slot_request=req, slot_unclear=unclear, allow_booking=allow)


async def run(p, d, transport, tid=None):
    trace = Trace(thread_id=d.thread_id)
    dl = Deadline.after(60)
    out = await book_and_create(p, d, tools=make_tools(transport), calendar=CAL, slot_deadline=dl,
                                ticket_deadline=dl, trace=trace)
    return out, trace


def tickets_for(mock, tid):
    return [t for t in mock.TICKETS if t["thread_id"] == tid]


async def test_available_requested_slot_is_booked(mock_server, recording):
    out, trace = await run(plan(date(2027, 1, 14), "morning"), draft(), recording)
    assert (out.status, out.slot_id) == ("booked", "S0114M") and out.ticket_id
    assert out.requested_slot == {"date": "2027-01-14", "window": "morning"}
    assert [t["slot_id"] for t in tickets_for(mock_server, "B1")] == ["S0114M"]
    assert trace.idempotency_key == "servix:B1"


async def test_full_slot_is_not_replaced_by_another(mock_server, recording):
    out, _ = await run(plan(date(2027, 1, 16), "morning"), draft(), recording)  # S0116M is full in the data
    assert (out.status, out.slot_id) == ("awaiting_customer", None)
    assert out.requested_slot == {"date": "2027-01-16", "window": "morning"}
    assert [t["slot_id"] for t in tickets_for(mock_server, "B1")] == [None]  # one ticket, nothing booked


async def test_sunday_is_awaiting_without_an_availability_request(mock_server, recording):
    out, _ = await run(plan(date(2027, 1, 17), "morning"), draft(), recording)
    assert out.status == "awaiting_customer" and out.slot_id is None
    assert "/slot_availability" not in recording.paths()
    assert len(tickets_for(mock_server, "B1")) == 1


async def test_date_before_now_is_never_booked(mock_server, recording):
    out, _ = await run(plan(date(2027, 1, 12), "morning"), draft(), recording)  # CAL.today is 2027-01-13
    assert (out.status, out.slot_id) == ("awaiting_customer", None)
    assert "/slot_availability" not in recording.paths() and "slot_in_past" in out.needs_human_reasons


async def test_unclear_slot_never_books(mock_server, recording):
    out, _ = await run(plan(unclear=True), draft(), recording)
    assert (out.status, out.requested_slot) == ("awaiting_customer", None)
    assert "/slot_availability" not in recording.paths()
    assert "slot_unclear" in out.needs_human_reasons


async def test_unconfirmed_or_degraded_mode_never_books(mock_server, recording):
    out1, _ = await run(plan(date(2027, 1, 14), confirmed=False), draft("B1"), recording)
    out2, _ = await run(plan(date(2027, 1, 14), allow=False), draft("B2"), recording)
    assert out1.status == out2.status == "awaiting_customer"
    assert all(t["slot_id"] is None for t in mock_server.TICKETS) and len(mock_server.TICKETS) == 2
    assert "/slot_availability" not in recording.paths()


async def test_non_booking_thread_still_gets_exactly_one_ticket(mock_server, recording):
    out, _ = await run(plan(intent="cancel"), draft(intent="cancel"), recording)
    assert out.status == "not_needed" and out.ticket_id
    assert len(tickets_for(mock_server, "B1")) == 1


async def test_commit_then_503_is_retried_without_duplicate(mock_server):
    def force_first_create_to_fail_after_commit(request, n):
        if request.url.path == "/create_ticket" and not getattr(force_first_create_to_fail_after_commit, "done", 0):
            request.headers["X-Test-Force-Fail"] = "after"  # the mock's own test hook
            force_first_create_to_fail_after_commit.done = 1

    initial = mock_server.SLOTS["S0114M"]["booked"]
    t = RecordingTransport(httpx.ASGITransport(app=mock_server.app), before=force_first_create_to_fail_after_commit)
    out, trace = await run(plan(date(2027, 1, 14)), draft(), t)
    assert out.status == "booked" and out.slot_id == "S0114M"
    assert len(tickets_for(mock_server, "B1")) == 1
    assert trace.ticket_replayed is True
    assert trace.requests_for("create_ticket") == 2  # 503-after-commit, then idempotent replay
    assert mock_server.SLOTS["S0114M"]["booked"] == initial + 1  # capacity consumed exactly once


async def test_slot_taken_between_check_and_booking_falls_back_to_one_unbooked_ticket(mock_server):
    def fill_slot_before_first_create(request, n):
        if request.url.path == "/create_ticket" and not getattr(fill_slot_before_first_create, "done", 0):
            s = mock_server.SLOTS["S0114M"]
            s["booked"] = s["capacity"]
            fill_slot_before_first_create.done = 1

    t = RecordingTransport(httpx.ASGITransport(app=mock_server.app), before=fill_slot_before_first_create)
    out, trace = await run(plan(date(2027, 1, 14)), draft(), t)
    assert (out.status, out.slot_id) == ("awaiting_customer", None) and out.ticket_id
    assert [x["slot_id"] for x in tickets_for(mock_server, "B1")] == [None]
    keys = {r.headers.get("Idempotency-Key") for r in t.requests if r.url.path == "/create_ticket"}
    assert keys == {"servix:B1"}
    assert "slot_lost_before_booking" in out.needs_human_reasons


async def test_heavy_random_failures_never_duplicate_or_lose_tickets(mock_server, recording):
    mock_server.cfg.failure_rate = 0.5
    mock_server.cfg.rng = random.Random(99)
    for i in range(40):
        day = date(2027, 1, 18 + (i % 5))
        await run(plan(day, ["morning", "afternoon", "evening"][i % 3]), draft(f"H{i}"), recording)
    for i in range(40):
        assert len(tickets_for(mock_server, f"H{i}")) == 1, f"H{i}"
    assert not any(p.startswith("/admin") for p in recording.paths())


def test_idempotency_key_is_stable_and_header_safe():
    assert idempotency_key("D001") == idempotency_key("D001") == "servix:D001"
    weird = idempotency_key("thread with spaces/üñí")
    assert weird.startswith("servix:h:") and weird == idempotency_key("thread with spaces/üñí")
