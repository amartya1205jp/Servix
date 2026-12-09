"""Booking decision and the single create_ticket call per thread.

Decision table (only the backend executes it; the LLM never chooses actions):

| Situation                                                            | Action                    | status            |
|----------------------------------------------------------------------|---------------------------|-------------------|
| booking intent + explicit, confirmed date+window, slot available      | create_ticket(slot_id)    | booked            |
| ... slot full / Sunday / out of range / 409 race                      | create_ticket(no slot)    | awaiting_customer |
| booking intent but slot unclear (date without window, vague, unknown) | create_ticket(no slot)    | awaiting_customer |
| availability check unreachable                                        | create_ticket(no slot)    | awaiting_customer |
| anything else (cancel, complaint, spam, injection-only ...)           | create_ticket(no slot)    | not_needed        |

Idempotency: one key per thread, ``servix:{thread_id}``, reused for every retry and for the no-slot
retry after a 409. Reusing it after a 409 is safe because the tool server rejects a full slot
before it records the key, so nothing was committed under it.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from ..deadline import Deadline
from ..models.ticket import BOOKING_INTENTS
from ..models.tools import CreatedTicket
from ..models.trace import Trace
from ..tools.client import MockToolsClient
from ..tools.errors import SlotFull, ToolError, ToolUnavailable, UnknownSlot
from .calendar import BookingCalendar

_SAFE_THREAD_ID = re.compile(r"^[A-Za-z0-9._\-]{1,128}$")


def idempotency_key(thread_id: str) -> str:
    """Stable per-thread key. Unusual thread ids are hashed so the header stays well-formed."""
    if _SAFE_THREAD_ID.match(thread_id):
        return f"servix:{thread_id}"
    return "servix:h:" + hashlib.sha256(thread_id.encode("utf-8")).hexdigest()[:40]


@dataclass(frozen=True)
class SlotRequest:
    """The slot the customer FINALLY asked for. ``confirmed`` = an explicit customer request,
    not a dealer suggestion and not a tentative 'maybe'."""

    day: date
    window: str
    confirmed: bool
    source_message_id: Optional[str] = None


@dataclass(frozen=True)
class BookingPlan:
    intent: str
    slot_request: Optional[SlotRequest]
    slot_unclear: bool  # the customer wants a slot but date/window cannot be established
    allow_booking: bool  # False in degraded (rules-only) mode: never book on weak understanding


@dataclass(frozen=True)
class TicketDraft:
    thread_id: str
    customer_id: Optional[str]
    intent: str
    summary: str
    escalate: bool


@dataclass
class BookingOutcome:
    status: str  # booked | awaiting_customer | not_needed
    requested_slot: Optional[dict[str, str]]
    slot_id: Optional[str]
    ticket_id: Optional[str]
    needs_human_reasons: list[str] = field(default_factory=list)


async def book_and_create(plan: BookingPlan, draft: TicketDraft, *, tools: MockToolsClient,
                          calendar: BookingCalendar, slot_deadline: Deadline, ticket_deadline: Deadline,
                          trace: Trace) -> BookingOutcome:
    wants_slot = plan.intent in BOOKING_INTENTS
    req = plan.slot_request if wants_slot else None
    requested = {"date": req.day.isoformat(), "window": req.window} if req else None
    reasons: list[str] = []
    slot_to_book: Optional[str] = None

    if req is not None:
        status = "awaiting_customer"
        if not req.confirmed:
            reasons.append("slot_not_confirmed")
        elif not plan.allow_booking:
            reasons.append("booking_disabled_degraded_mode")
        elif req.day < calendar.today:
            reasons.append("slot_in_past")  # never book a date before the thread's `now`
        elif calendar.closed_reason(req.day) == "closed_sunday":
            pass  # documented world rule: no request needed to know Sundays are closed
        else:
            try:
                check = await tools.check_slot(req.day, req.window, deadline=slot_deadline, trace=trace)
                if check.state == "available":
                    slot_to_book = check.slot_id
            except ToolError as exc:
                trace.errors.append(f"slot_availability_{exc.code}")
                reasons.append("availability_unverified")
    elif wants_slot or plan.slot_unclear:
        status = "awaiting_customer"
        if plan.slot_unclear:
            reasons.append("slot_unclear")
    else:
        status = "not_needed"

    created, booked_slot = await _create_once(draft, slot_to_book, tools=tools, deadline=ticket_deadline,
                                              trace=trace, reasons=reasons)
    if created is None:
        return BookingOutcome(status=status, requested_slot=requested, slot_id=None, ticket_id=None,
                              needs_human_reasons=reasons)

    # The tool server is the source of truth (an idempotent replay may describe an earlier commit).
    if created.slot_id:
        return BookingOutcome(status="booked", requested_slot=requested, slot_id=created.slot_id,
                              ticket_id=created.ticket_id, needs_human_reasons=reasons)
    # A slot was attempted but the server holds no booking (409 fallback, or a replay of an earlier
    # slot-less ticket): the customer's slot is not secured.
    final_status = "awaiting_customer" if booked_slot else status
    return BookingOutcome(status=final_status, requested_slot=requested, slot_id=None,
                          ticket_id=created.ticket_id, needs_human_reasons=reasons)


async def _create_once(draft: TicketDraft, slot_id: Optional[str], *, tools: MockToolsClient, deadline: Deadline,
                       trace: Trace, reasons: list[str]) -> tuple[Optional[CreatedTicket], Optional[str]]:
    """Create the thread's one ticket. Returns (ticket or None, slot that was attempted)."""
    key = idempotency_key(draft.thread_id)
    trace.idempotency_key = key
    attempted = slot_id

    async def call(slot: Optional[str]) -> CreatedTicket:
        return await tools.create_ticket(thread_id=draft.thread_id, customer_id=draft.customer_id,
                                         intent=draft.intent, slot_id=slot, summary=draft.summary,
                                         escalate=draft.escalate, idempotency_key=key, deadline=deadline,
                                         trace=trace)

    try:
        try:
            created = await call(slot_id)
        except (SlotFull, UnknownSlot) as exc:
            # The slot vanished between the availability check and booking. Nothing was committed,
            # so the same key can still be used for the thread's one (slot-less) ticket.
            trace.errors.append(f"create_ticket_{exc.code}")
            reasons.append("slot_lost_before_booking")
            created = await call(None)
        trace.ticket_replayed = created.idempotent_replay
        return created, attempted
    except ToolUnavailable as exc:
        trace.errors.append(f"create_ticket_{exc.code}")
        reasons.append("ticket_creation_unconfirmed")
    except ToolError as exc:
        trace.errors.append(f"create_ticket_{exc.code}")
        reasons.append("ticket_creation_rejected")
    return None, attempted
