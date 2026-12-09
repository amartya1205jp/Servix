"""Deterministic business rules taken from the field descriptions in schema/ticket.schema.json.

These apply regardless of whether understanding came from rules (Step 1) or the LLM (Step 2).
"""
from __future__ import annotations

from typing import Iterable, Optional

ESCALATION_PRECEDENCE = ("legal_threat", "safety_risk", "angry")  # schema: legal > safety > angry


def escalation_reason(reasons: Iterable[str]) -> str:
    present = set(reasons)
    for r in ESCALATION_PRECEDENCE:
        if r in present:
            return r
    return "none"


def urgency_for_days(days_away: int) -> str:
    """Schema: high = today/tomorrow; medium = 2-6 days or 'this week'; low = 10+ days.

    7-9 days is not defined by the schema and has no labelled example; we choose medium
    (documented assumption) because it is closer in time than the 10+ day 'low' band.
    """
    if days_away <= 1:
        return "high"
    if days_away <= 9:
        return "medium"
    return "low"


def combine_urgency(*, escalate: bool, car_stuck: bool, days_away: Optional[int],
                    time_pressure: Optional[str]) -> str:
    """Escalation or a stuck car always forces high; otherwise the nearest known date decides."""
    if escalate or car_stuck:
        return "high"
    candidates: list[str] = []
    if days_away is not None:
        candidates.append(urgency_for_days(days_away))
    if time_pressure == "today_tomorrow":
        candidates.append("high")
    elif time_pressure == "this_week":
        candidates.append("medium")
    order = {"high": 2, "medium": 1, "low": 0}
    return max(candidates, key=order.__getitem__) if candidates else "low"


def constrain_issue_category(intent: str, category: str, *, new_problem_reported: bool) -> str:
    """Schema: reschedule/cancel = none unless a new problem is reported; payment/insurance = none
    unless a repair issue is the subject."""
    if intent in ("reschedule", "cancel", "payment_query", "insurance_renewal", "status_query", "other"):
        return category if new_problem_reported and category not in ("periodic_service",) else "none"
    return category
