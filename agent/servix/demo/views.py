"""Cockpit views: evidence panel items, sanitised trace, ticket records.

Evidence ``basis`` values (shown to advisors in plain language):
* ``stated``   — taken from the customer's own words; sources carry the exact (masked) quote.
* ``inferred`` — the AI's reading or a business rule (e.g. urgency from the appointment date).
* ``records``  — from the dealership's customer records (lookup by phone or registration).
* ``system``   — confirmed with the dealership's booking tools (availability, ticket id).
No evidence is fabricated: a field with no supporting message says so.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional

from ..llm.prompt import PROMPT_VERSION
from ..models.trace import Trace
from .masking import mask_reg, mask_text

INTENT_LABEL = {"service_booking": "Service appointment", "reschedule": "Change appointment", "cancel": "Cancel appointment",
                "pickup_drop": "Pickup / drop", "complaint": "Complaint", "insurance_renewal": "Insurance renewal",
                "payment_query": "Payment question", "status_query": "Car status update", "other": "Other message"}
ISSUE_LABEL = {"periodic_service": "Regular service", "brakes": "Brakes", "ac": "AC", "engine": "Engine",
               "electrical": "Electrical", "battery": "Battery", "tyres": "Tyres", "body_paint": "Body & paint",
               "noise_vibration": "Noise / vibration", "other": "Other problem", "none": "No problem with the car"}
ESCALATION_LABEL = {"legal_threat": "Legal threat", "safety_risk": "Safety risk", "angry": "Angry customer",
                    "none": "No escalation"}
LEAD_LABEL = {"new_car": "New car", "exchange": "Exchange / trade-in", "accessories": "Accessories",
              "extended_warranty": "Extended warranty", "none": "None"}
BOOKING_LABEL = {"booked": "Booked", "awaiting_customer": "Waiting for customer", "not_needed": "No appointment needed"}
REASON_TEXT = {
    "slot_unclear": "The appointment day or time is not clear yet",
    "vehicle_ambiguous": "The customer has more than one car and did not say which",
    "identity_conflict": "Different phone numbers in the thread match different customers",
    "identity_unverified": "One phone number in the thread could not be checked against records",
    "customer_lookup_unavailable": "Customer records were unavailable",
    "slot_source_unverified": "The appointment could not be traced to a customer message, so it was not booked",
    "intent_uncertain_degraded": "AI was unavailable and the request could not be classified",
    "identity_unknown_degraded": "AI was unavailable and the customer is not in the records",
    "availability_unverified": "Slot availability could not be checked, so nothing was booked",
    "slot_lost_before_booking": "The slot filled up just before booking",
    "ticket_creation_unconfirmed": "The dealership ticket could not be confirmed",
    "ticket_creation_rejected": "The dealership ticket system rejected the request",
    "slot_in_past": "The requested date is in the past",
    "slot_not_confirmed": "The appointment was not confirmed by the customer",
    "booking_disabled_degraded_mode": "AI was unavailable, so no booking was attempted",
    "internal_error": "An internal processing error occurred",
}


def _msg_index(thread: dict) -> dict[str, dict]:
    return {m["id"]: m for m in thread["messages"]}


def _sources(trace: Trace, field_prefix: str, msgs: dict[str, dict]) -> list[dict]:
    out, seen = [], set()
    for e in trace.evidence:
        if not e.field.startswith(field_prefix):
            continue
        key = (e.message_id, e.quote)
        if key in seen or e.message_id not in msgs:
            continue
        seen.add(key)
        m = msgs[e.message_id]
        out.append({"message_id": e.message_id, "ts": m["ts"], "sender": m["sender"], "quote": mask_text(e.quote)})
    # Drop quotes contained in a longer quote from the same message (e.g. "FIR" inside the full sentence).
    return [s for s in out if not any(o is not s and o["message_id"] == s["message_id"] and s["quote"] in o["quote"]
                                      and len(o["quote"]) > len(s["quote"]) for o in out)]


def _slot_text(slot: Optional[dict]) -> str:
    if not slot:
        return "None requested"
    d = date.fromisoformat(slot["date"])
    return f"{d.strftime('%a %d %b %Y')} · {slot['window']}"


def build_evidence(ticket: dict, trace: Trace, thread: dict) -> list[dict]:
    msgs = _msg_index(thread)
    ai = f"Read from the conversation by {trace.llm_model}" if trace.llm_model else "Classified by Servix rules (AI unavailable)"
    v = ticket["vehicle"]
    items: list[dict[str, Any]] = []

    def add(key, label, value, basis, explanation, sources=None):
        items.append({"key": key, "label": label, "value": value, "basis": basis, "explanation": explanation,
                      "sources": sources or []})

    intent_src = _sources(trace, "intent", msgs)
    add("intent", "Customer request", INTENT_LABEL[ticket["intent"]], "stated" if intent_src else "inferred", ai, intent_src)
    who = {"phone": "Matched by the customer's phone number", "reg": "Matched by the registration number in the chat"}
    add("customer", "Customer", ticket["customer_id"] or "Not identified", "records" if ticket["customer_id"] else "inferred",
        who.get(trace.identity_method or "", "No matching customer in dealership records"))
    vtxt = " · ".join(x for x in [v["model"], mask_reg(v["reg_number"])] if x) or "Not established"
    vbasis = {"From the dealership's customer records": "records"}.get(trace.notes.get("vehicle", ""),
                                                                       "stated" if v["reg_number"] or v["model"] else "inferred")
    add("vehicle", "Vehicle", vtxt, vbasis, trace.notes.get("vehicle", ""))
    add("issue", "Problem reported", ISSUE_LABEL[ticket["issue_category"]], "inferred", ai, intent_src[:1])
    slot_src = _sources(trace, "requested_slot", msgs)
    add("requested_slot", "Requested appointment", _slot_text(ticket["requested_slot"]),
        "stated" if slot_src else "inferred", trace.notes.get("requested_slot", "The customer did not ask for a slot"),
        slot_src)
    b = ticket["booking"]
    btxt = BOOKING_LABEL[b["status"]] + (f" · slot {b['slot_id']}" if b["slot_id"] else "")
    bexp = {"booked": "The requested slot was free; booked with the dealership booking tool",
            "awaiting_customer": "Not booked: the requested slot is full or closed, or the request is not specific yet. "
                                 "No alternative is booked without the customer's consent",
            "not_needed": "No appointment involved"}[b["status"]]
    add("booking", "Booking", btxt, "system", bexp + (f". Ticket {b['ticket_id']}" if b["ticket_id"]
                                                         else ". Ticket creation not confirmed"))
    add("urgency", "Urgency", ticket["urgency"].capitalize(), "inferred", trace.notes.get("urgency", ""))
    add("mood", "Customer mood", ticket["mood"].capitalize(), "inferred", ai)
    esc = ticket["escalation"]
    add("escalation", "Escalation", ESCALATION_LABEL[esc["reason"]], "stated" if esc["escalate"] else "inferred",
        "Hand to a service manager now. Legal threats outrank safety risks, which outrank anger"
        if esc["escalate"] else "Nothing in the conversation requires a manager",
        _sources(trace, "escalation", msgs) if esc["escalate"] else [])
    lead = ticket["sales_lead"]
    add("sales_lead", "Sales opportunity", LEAD_LABEL[lead["interest"]], "stated" if lead["is_lead"] else "inferred",
        "The customer themselves showed purchase interest (exact quotes)" if lead["is_lead"]
        else "No genuine purchase interest from the customer", _sources(trace, "sales_lead", msgs))
    inj = ticket["injection_detected"]
    add("injection", "Manipulation attempt", "Detected and ignored" if inj else "None", "stated" if inj else "inferred",
        "Text tried to instruct the AI or change records; it was not followed" if inj else "No instructions aimed at the AI",
        _sources(trace, "injection", msgs) if inj else [])
    return items


def sanitized_trace(trace: Trace) -> dict:
    retries = sum(1 for a in trace.tool_attempts if a.attempt > 1)
    return {
        "mode": trace.mode, "llm_provider": trace.llm_provider, "llm_model": trace.llm_model,
        "prompt_version": PROMPT_VERSION if trace.mode == "llm" else None,
        "llm_attempts": trace.llm_attempts, "llm_skipped": trace.llm_skipped,
        "tool_attempts": [{"operation": a.operation, "attempt": a.attempt, "status": a.status_code,
                           "outcome": a.outcome, "latency_ms": a.latency_ms} for a in trace.tool_attempts],
        "tool_retries": retries, "latency_ms": trace.latency_ms, "queue_wait_ms": trace.queue_wait_ms,
        "needs_human_reasons": [{"code": r, "text": REASON_TEXT.get(r, r)} for r in trace.needs_human_reasons],
        "errors": trace.errors, "idempotency_key": trace.idempotency_key, "ticket_replayed": trace.ticket_replayed,
    }


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
