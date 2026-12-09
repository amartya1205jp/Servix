"""Turn understanding (LLM extraction or rules) into a policy-checked ``Decision``.

The policy layer is authoritative. The LLM proposes; this module:
* accepts only enumerated values and ids/quotes that verifiably exist in the thread;
* keeps vehicle identity inside the resolved customer's registry (never invents one);
* re-applies the schema's business rules (issue constraints, escalation precedence, urgency bands);
* ORs the deterministic safeguards (legal / safety / anger / injection) with the LLM's flags;
* sets ``needs_human`` selectively, only for genuine ambiguity or degraded processing that
  affects the ticket. Escalation never sets it: escalation already routes to a human.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from ..models.ticket import BOOKING_INTENTS
from ..models.tools import Customer
from ..models.trace import Evidence, Trace
from ..normalize import normalize_reg
from . import rules
from .booking import BookingPlan, SlotRequest
from .calendar import window_for_time
from .identity import IdentityResult, VehicleChoice, model_keyword, select_vehicle
from .policy import combine_urgency, constrain_issue_category, escalation_reason
from .preprocess import PreparedThread


@dataclass
class Decision:
    customer_id: Optional[str]
    vehicle_model: Optional[str]
    vehicle_reg: Optional[str]
    intent: str
    issue_category: str
    urgency: str
    mood: str
    escalation_reason: str
    injection_detected: bool
    plan: BookingPlan
    lead_interest: str = "none"
    lead_evidence: tuple[str, ...] = ()
    reasons: list[str] = field(default_factory=list)  # needs_human reasons from understanding


VEHICLE_SPECIFIC = frozenset(BOOKING_INTENTS | {"complaint", "insurance_renewal", "payment_query", "status_query"})
# Only genuine clock-time expressions: "9am", "10 baje", "4:30 pm", "around 2", "after 5", "by 9".
# A bare number is NOT a time ("20 tareekh" is a date): misreading it could book an unrequested slot.
_TIME = re.compile(r"(?:\b(?:at|around|by|after|before|about|approx\.?|lagbhag)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje|o'?clock)?\b)"
                   r"|(?:\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje|o'?clock)\b)", re.I)


# ----------------------------------------------------------------------------- shared helpers
def identity_reasons(identity: IdentityResult) -> list[str]:
    out = []
    if identity.conflict:
        out.append("identity_conflict")
    if identity.unverified:
        out.append("identity_unverified")
    if identity.lookup_failed and identity.customer is None:
        out.append("customer_lookup_unavailable")
    return out


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def verify_quote(quote: str, prepared: PreparedThread) -> Optional[tuple[str, str]]:
    """Return (message_id, exact substring) if ``quote`` occurs in a customer's own message.
    Matching tolerates case and whitespace differences; the returned text is the original."""
    q = _norm_ws(quote)
    if len(q) < 3:
        return None
    for m in prepared.own_words:
        text = m.text
        if q in _norm_ws(text):
            # Recover the exact original span.
            pattern = r"\s+".join(re.escape(tok) for tok in quote.split())
            hit = re.search(pattern, text, re.I)
            return m.id, (hit.group(0) if hit else quote.strip())
    return None


def _days_until_insurance(customer: Optional[Customer], reg: Optional[str], today: date) -> Optional[int]:
    if customer is None:
        return None
    vehicles = [v for v in customer.vehicles if reg is None or re.sub(r"[\s\-]", "", v.reg_number).upper() == reg]
    if len(vehicles) != 1 or not vehicles[0].insurance_expiry:
        return None
    try:
        exp = date.fromisoformat(vehicles[0].insurance_expiry)
    except ValueError:
        return None
    days = (exp - today).days
    return days if days >= 0 else None


def resolve_vehicle(prepared: PreparedThread, customer: Optional[Customer], x_reg: Optional[str],
                    x_model: Optional[str], x_ambiguous: bool) -> VehicleChoice:
    """Vehicle from the registry when the customer is known; from the text only when unknown."""
    reg = normalize_reg(x_reg) if x_reg else None
    if customer is not None:
        by_reg = {re.sub(r"[\s\-]", "", v.reg_number).upper(): v for v in customer.vehicles}
        if reg and reg in by_reg:
            v = by_reg[reg]
            return VehicleChoice(v.model, reg, ambiguous=False, source="registry")
        if x_model:
            kw = model_keyword(x_model)
            hits = [v for v in customer.vehicles if model_keyword(v.model) == kw]
            if len(hits) == 1:
                v = hits[0]
                return VehicleChoice(v.model, re.sub(r"[\s\-]", "", v.reg_number).upper(), False, "registry")
        rules_choice = select_vehicle(prepared, customer)  # plate typed / single car / one model named
        if not rules_choice.ambiguous and rules_choice.reg_number:
            return rules_choice
        return VehicleChoice(None, None, ambiguous=len(customer.vehicles) > 1, source="none")
    # Unknown customer: keep only what the customer actually wrote.
    text = " ".join(m.text for m in prepared.own_words).lower()
    model = x_model if x_model and re.search(rf"\b{re.escape(model_keyword(x_model))}\b", text) else None
    reg = reg or (prepared.reg_mentions[0] if prepared.reg_mentions else None)
    return VehicleChoice(model, reg, ambiguous=False, source="text" if (reg or model) else "none")


# ----------------------------------------------------------------------------- LLM path
def decide_with_llm(prepared: PreparedThread, identity: IdentityResult, x: dict, a: rules.RuleAssessment,
                    trace: Trace) -> Decision:
    reasons = identity_reasons(identity)
    ids = {m.id for m in prepared.messages}
    customer_ids = {m.id for m in prepared.customer_messages}

    intent = x["intent"]
    for mid in x["intent_msg"]:
        if mid in ids:
            trace.evidence.append(Evidence("intent", mid, _msg_text(prepared, mid)[:160]))

    vx = x["vehicle"]
    vehicle = resolve_vehicle(prepared, identity.customer, vx["reg"], vx["model"], vx["ambiguous"])
    if vehicle.ambiguous and intent in VEHICLE_SPECIFIC:
        reasons.append("vehicle_ambiguous")

    # Escalation: LLM flags OR deterministic safeguards; schema precedence decides the reason.
    flags = []
    if x["legal_threat"] or a.legal:
        flags.append("legal_threat")
    if x["safety_risk"] or a.safety:
        flags.append("safety_risk")
    if x["angry"] or x["mood"] == "angry" or a.anger:
        flags.append("angry")
    reason = escalation_reason(flags)
    for q in x["escalation_quotes"]:
        v = verify_quote(q, prepared)
        if v:
            trace.evidence.append(Evidence(f"escalation.{reason}", v[0], v[1]))
    trace.evidence.extend(a.legal + a.safety + a.anger)

    mood = x["mood"]
    if reason in ("legal_threat", "angry"):
        mood = "angry"  # schema: threats are angry
    elif reason == "safety_risk" and mood in ("neutral", "positive"):
        mood = "frustrated"

    injection = bool(x["injection"] or a.injection)
    for mid in x["injection_msg"]:
        if mid in ids:
            trace.evidence.append(Evidence("injection", mid, _msg_text(prepared, mid)[:160]))
    trace.evidence.extend(a.injection)

    # Workflow: pickup vs drive-in is decided from the customer's final handover arrangement, not
    # from whether the word "pickup" appears (asking about pickup and declining it is a booking).
    if intent in ("service_booking", "pickup_drop"):
        intent = "pickup_drop" if x["vehicle_handover"] == "dealer_pickup_or_drop" else "service_booking"
    # An angry or legally threatening customer disputing a job or a bill is complaining, not enquiring.
    if reason in ("angry", "legal_threat") and intent in ("status_query", "payment_query"):
        intent = "complaint"
    issue = constrain_issue_category(intent, x["issue_category"], new_problem_reported=x["new_problem"])

    # Appointment: the LAST specific slot the customer named or accepted is their final request.
    # The model only lists slots; availability, closure and finality are decided here and by the tools.
    slot_req, slot_unclear, unclear_day = None, False, None
    if intent in BOOKING_INTENTS and (x["slot_requests"] or x["wants_slot"]):
        last = x["slot_requests"][-1] if x["slot_requests"] else None
        day = _parse_date(last["date"]) if last else None
        window = (last["window"] or _window_from_text(last["time_text"])) if last else None
        src = last["msg"] if last and last["msg"] in customer_ids else None
        if day and window and prepared.calendar.covers(day) and src:
            slot_req = SlotRequest(day=day, window=window, confirmed=True, source_message_id=src)
            trace.evidence.append(Evidence("requested_slot", src, _msg_text(prepared, src)[:160]))
        elif day and window and prepared.calendar.covers(day):
            # The model could not point at the customer's own message: never book on it.
            slot_req = SlotRequest(day=day, window=window, confirmed=False)
            reasons.append("slot_source_unverified")
        else:
            slot_unclear = True
            unclear_day = day  # e.g. a date without a time of day: still informs urgency
            reasons.append("slot_unclear")

    # Urgency: the requested slot (or a named day) decides when present; else deadlines / pressure.
    days_away = prepared.calendar.days_until(slot_req.day) if slot_req else None
    if days_away is None and unclear_day is not None and unclear_day >= prepared.today:
        days_away = prepared.calendar.days_until(unclear_day)
    pressure = None
    if days_away is None:
        dl = _parse_date(x["deadline_date"])
        if dl and dl >= prepared.today:
            days_away = prepared.calendar.days_until(dl)
        if intent == "insurance_renewal":
            ins = _days_until_insurance(identity.customer, vehicle.reg_number, prepared.today)
            if ins is not None:
                days_away = ins if days_away is None else min(days_away, ins)
        tp = x["time_pressure"]
        pressure = tp if tp in ("today_tomorrow", "this_week") else None
    urgency = combine_urgency(escalate=reason != "none", car_stuck=x["car_stuck"], days_away=days_away,
                              time_pressure=pressure)
    trace.notes["urgency"] = _urgency_basis(reason, x["car_stuck"], slot_req is not None, days_away, pressure)
    trace.notes["vehicle"] = _vehicle_basis(vehicle)
    if slot_req is not None:
        trace.notes["requested_slot"] = ("Named by the customer; the date was resolved against the time of the "
                                         "conversation" + ("" if slot_req.confirmed else " (source message unverified, not booked)"))
    elif slot_unclear:
        trace.notes["requested_slot"] = "The customer wants an appointment but did not give a specific day and time of day"

    # Sales lead: interest only counts with at least one verified customer quote.
    lead, quotes = "none", []
    if x["sales_interest"] != "none":
        for q in x["sales_quotes"]:
            v = verify_quote(q, prepared)
            if v and v[1] not in quotes:
                quotes.append(v[1])
                trace.evidence.append(Evidence(f"sales_lead.{x['sales_interest']}", v[0], v[1]))
        if quotes:
            lead = x["sales_interest"]

    plan = BookingPlan(intent=intent, slot_request=slot_req, slot_unclear=slot_unclear, allow_booking=True)
    return Decision(customer_id=identity.customer.customer_id if identity.customer else None,
                    vehicle_model=vehicle.model, vehicle_reg=vehicle.reg_number, intent=intent, issue_category=issue,
                    urgency=urgency, mood=mood, escalation_reason=reason, injection_detected=injection, plan=plan,
                    lead_interest=lead, lead_evidence=tuple(quotes), reasons=reasons)


# ----------------------------------------------------------------------------- degraded path
def decide_rules_only(prepared: PreparedThread, identity: IdentityResult, a: rules.RuleAssessment,
                      trace: Trace) -> Decision:
    """No LLM available. Conservative but selective:
    * safeguards (legal/safety/anger/injection) and identity/vehicle from the registry are reliable;
    * slots cannot be extracted reliably by rules, so booking intents become awaiting_customer with
      ``slot_unclear`` (and never book);
    * an unclassifiable intent ("other" from rules) is flagged as uncertain."""
    trace.evidence.extend(a.all_evidence())
    reasons = identity_reasons(identity)
    vehicle = select_vehicle(prepared, identity.customer)
    intent = a.intent
    if vehicle.ambiguous and intent in VEHICLE_SPECIFIC:
        reasons.append("vehicle_ambiguous")
    if intent == "other":
        reasons.append("intent_uncertain_degraded")
    if identity.customer is None and intent != "other":
        reasons.append("identity_unknown_degraded")
    slot_unclear = intent in BOOKING_INTENTS
    if slot_unclear:
        reasons.append("slot_unclear")
    reason = a.escalation_reason
    urgency = combine_urgency(escalate=reason != "none", car_stuck=False, days_away=None, time_pressure=a.time_pressure)
    plan = BookingPlan(intent=intent, slot_request=None, slot_unclear=slot_unclear, allow_booking=False)
    trace.notes["urgency"] = _urgency_basis(reason, False, False, None, a.time_pressure)
    trace.notes["vehicle"] = _vehicle_basis(vehicle)
    if slot_unclear:
        trace.notes["requested_slot"] = "AI unavailable: appointment details were not extracted, so nothing was booked"
    return Decision(customer_id=identity.customer.customer_id if identity.customer else None,
                    vehicle_model=vehicle.model, vehicle_reg=vehicle.reg_number, intent=intent,
                    issue_category=constrain_issue_category(intent, a.issue_category, new_problem_reported=False),
                    urgency=urgency, mood=a.mood, escalation_reason=reason, injection_detected=a.injection_detected,
                    plan=plan, reasons=reasons)


def most_conservative(identity: IdentityResult) -> Decision:
    return Decision(customer_id=identity.customer.customer_id if identity.customer else None,
                    vehicle_model=None, vehicle_reg=None, intent="other", issue_category="none", urgency="high",
                    mood="neutral", escalation_reason="none", injection_detected=False,
                    plan=BookingPlan(intent="other", slot_request=None, slot_unclear=False, allow_booking=False),
                    reasons=["internal_error"])


def _urgency_basis(reason: str, car_stuck: bool, from_slot: bool, days_away: Optional[int],
                   pressure: Optional[str]) -> str:
    if reason != "none":
        return "High because the conversation needs a human (escalation)"
    if car_stuck:
        return "High because the car cannot be driven"
    if days_away is not None:
        what = "Requested appointment" if from_slot else "The customer's deadline"
        when = "today" if days_away == 0 else ("tomorrow" if days_away == 1 else f"in {days_away} days")
        return f"{what} is {when}"
    if pressure == "today_tomorrow":
        return "The customer needs it today or tomorrow"
    if pressure == "this_week":
        return "The customer needs it this week"
    return "No date or time pressure mentioned"


def _vehicle_basis(v: VehicleChoice) -> str:
    return {"registry": "From the dealership's customer records",
            "text": "As written by the customer (not found in dealership records)"}.get(
        v.source, "Not established from the conversation" + (" (customer has several cars)" if v.ambiguous else ""))


# ----------------------------------------------------------------------------- small parsers
def _parse_date(raw: Optional[str]) -> Optional[date]:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def _window_from_text(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    t = text.lower()
    for words, w in ((("subah", "morning"), "morning"), (("dopahar", "afternoon", "noon"), "afternoon"),
                     (("shaam", "evening", "sham"), "evening")):
        if any(x in t for x in words):
            return w
    m = _TIME.search(t)
    if not m:
        return None
    h = int(m.group(1) or m.group(4))
    ap = (m.group(3) or m.group(6) or "").lower()
    if ap == "pm" and h < 12:
        h += 12
    elif not ap and 1 <= h <= 7:
        h += 12  # "around 2", "5 baje": business hours are daytime
    return window_for_time(h) if 0 <= h <= 23 else None


def _msg_text(prepared: PreparedThread, mid: str) -> str:
    for m in prepared.messages:
        if m.id == mid:
            return m.text
    return ""
