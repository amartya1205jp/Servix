"""The LLM's output contract: a normalised extraction, NOT a ticket.

The same JSON Schema is sent to both providers' structured-output modes (Groq strict mode requires
every property to be required and ``additionalProperties: false``; nullable values use type arrays).
Every response is then re-validated locally with the Pydantic model below; the policy layer turns
the extraction into a ticket and remains authoritative.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

INTENTS = ["service_booking", "reschedule", "cancel", "pickup_drop", "complaint", "insurance_renewal",
           "payment_query", "status_query", "other"]
ISSUES = ["periodic_service", "brakes", "ac", "engine", "electrical", "battery", "tyres", "body_paint",
          "noise_vibration", "other", "none"]
MOODS = ["positive", "neutral", "frustrated", "angry"]
WINDOWS = ["morning", "afternoon", "evening"]
HANDOVER = ["dealer_pickup_or_drop", "customer_brings_car", "not_stated"]
TIME_PRESSURE = ["today_tomorrow", "this_week", "later", "none"]
LEADS = ["new_car", "exchange", "accessories", "extended_warranty", "none"]


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_NSTR = {"type": ["string", "null"]}
_IDS = {"type": "array", "items": {"type": "string"}}

EXTRACTION_SCHEMA: dict = _obj({
    "intent": {"type": "string", "enum": INTENTS},
    "intent_msg": _IDS,
    "vehicle": _obj({"reg": _NSTR, "model": _NSTR, "ambiguous": {"type": "boolean"}}),
    "issue_category": {"type": "string", "enum": ISSUES},
    "new_problem": {"type": "boolean"},
    "mood": {"type": "string", "enum": MOODS},
    "angry": {"type": "boolean"},
    "legal_threat": {"type": "boolean"},
    "safety_risk": {"type": "boolean"},
    "escalation_quotes": {"type": "array", "items": {"type": "string"}},
    # Every specific slot the customer named or accepted, oldest first. The policy takes the last.
    "slot_requests": {"type": "array", "items": _obj({
        "date": _NSTR,
        "window": {"type": ["string", "null"], "enum": [*WINDOWS, None]},
        "time_text": _NSTR,
        "msg": {"type": "string"},
    })},
    "wants_slot": {"type": "boolean"},
    "vehicle_handover": {"type": "string", "enum": HANDOVER},
    "deadline_date": _NSTR,
    "time_pressure": {"type": "string", "enum": TIME_PRESSURE},
    "car_stuck": {"type": "boolean"},
    "sales_interest": {"type": "string", "enum": LEADS},
    "sales_quotes": {"type": "array", "items": {"type": "string"}},
    "injection": {"type": "boolean"},
    "injection_msg": _IDS,
})


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class XVehicle(_Strict):
    reg: Optional[str] = Field(max_length=40)
    model: Optional[str] = Field(max_length=60)
    ambiguous: bool


class XSlot(_Strict):
    date: Optional[str] = Field(max_length=20)
    window: Optional[Literal["morning", "afternoon", "evening"]]
    time_text: Optional[str] = Field(max_length=60)
    msg: str = Field(max_length=64)


class Extraction(_Strict):
    intent: Literal["service_booking", "reschedule", "cancel", "pickup_drop", "complaint", "insurance_renewal",
                    "payment_query", "status_query", "other"]
    intent_msg: list[str] = Field(max_length=20)
    vehicle: XVehicle
    issue_category: Literal["periodic_service", "brakes", "ac", "engine", "electrical", "battery", "tyres",
                            "body_paint", "noise_vibration", "other", "none"]
    new_problem: bool
    mood: Literal["positive", "neutral", "frustrated", "angry"]
    angry: bool
    legal_threat: bool
    safety_risk: bool
    escalation_quotes: list[str] = Field(max_length=10)
    slot_requests: list[XSlot] = Field(max_length=12)
    wants_slot: bool
    vehicle_handover: Literal["dealer_pickup_or_drop", "customer_brings_car", "not_stated"]
    deadline_date: Optional[str] = Field(max_length=20)
    time_pressure: Literal["today_tomorrow", "this_week", "later", "none"]
    car_stuck: bool
    sales_interest: Literal["new_car", "exchange", "accessories", "extended_warranty", "none"]
    sales_quotes: list[str] = Field(max_length=10)
    injection: bool
    injection_msg: list[str] = Field(max_length=20)
