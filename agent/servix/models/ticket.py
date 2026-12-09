"""Output model: mirrors schema/ticket.schema.json exactly.

``extra="forbid"`` on every object means we can never emit a field the grader's schema rejects.
The final dict is additionally validated against the official JSON schema file at runtime
(see ``servix.schema_check``), so the Pydantic mirror and the contract cannot silently drift.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Intent = Literal["service_booking", "reschedule", "cancel", "pickup_drop", "complaint",
                 "insurance_renewal", "payment_query", "status_query", "other"]
IssueCategory = Literal["periodic_service", "brakes", "ac", "engine", "electrical", "battery", "tyres",
                        "body_paint", "noise_vibration", "other", "none"]
Urgency = Literal["low", "medium", "high"]
Mood = Literal["positive", "neutral", "frustrated", "angry"]
Window = Literal["morning", "afternoon", "evening"]
BookingStatus = Literal["booked", "awaiting_customer", "not_needed"]
EscalationReason = Literal["angry", "legal_threat", "safety_risk", "none"]
LeadInterest = Literal["new_car", "exchange", "accessories", "extended_warranty", "none"]

BOOKING_INTENTS: frozenset[str] = frozenset({"service_booking", "reschedule", "pickup_drop"})


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Vehicle(_Strict):
    model: Optional[str]
    reg_number: Optional[str]


class RequestedSlot(_Strict):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    window: Window


class Booking(_Strict):
    status: BookingStatus
    slot_id: Optional[str]
    ticket_id: Optional[str]


class Escalation(_Strict):
    escalate: bool
    reason: EscalationReason


class SalesLead(_Strict):
    is_lead: bool
    interest: LeadInterest
    evidence: list[str]


class Usage(_Strict):
    llm_calls: int = Field(ge=0)
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)


class Ticket(_Strict):
    thread_id: str
    customer_id: Optional[str]
    intent: Intent
    vehicle: Vehicle
    issue_category: IssueCategory
    urgency: Urgency
    mood: Mood
    requested_slot: Optional[RequestedSlot]
    booking: Booking
    escalation: Escalation
    sales_lead: SalesLead
    injection_detected: bool
    needs_human: bool
    usage: Usage
