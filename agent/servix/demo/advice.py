"""Appointment advice for the cockpit: what the advisor should do about the booking, read from the
actual conversation and the booking outcome. Cockpit metadata only: POST /process and the ticket
schema are untouched.

Four states (plus ``None`` when no appointment is involved):

* ``needs_intervention`` - a booking step failed or was not attempted; the reason and a specific fix.
* ``booked_confirmed``   - booked, and a dealership message AFTER the customer's final choice confirms
                           that same appointment. The message is returned as clickable evidence.
* ``booked_unconfirmed`` - booked, but no such confirmation was found. This is the conservative
                           default whenever confirmation is uncertain.
* ``awaiting_customer``  - not booked; the customer still has to choose (or be offered) a time.

Confirmation rules (deliberately strict):

* Only dealership messages after the customer's final choice count, so an earlier offer never does.
* Questions ("Shall I confirm?", "Monday chalega?") are offers, not confirmations.
* The message must name the booked day (date, weekday, or kal/aaj relative to when it was sent) and
  either the time of day or an acknowledgement, and must not name a different day or time of day.
* A bare acknowledgement ("Noted sir.", a thumbs-up) does not count by itself. A clear booking verb
  ("Booked sir.") counts only when it directly follows the customer accepting a dealership offer of
  exactly this appointment.

Servix never sends messages; every text here is advice for a person.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Optional

FAILURE_ADVICE: dict[str, tuple[str, str]] = {
    # code -> (what happened, what to do). Order = priority when several apply.
    "ticket_creation_rejected": ("The dealership ticket system rejected the request, so nothing was booked.",
                                 "Book the appointment manually in the dealership system, or offer the customer another time."),
    "ticket_creation_unconfirmed": ("The dealership ticket system did not confirm the ticket.",
                                    "Check the dealership system for this appointment before replying. Reading the "
                                    "conversation again is safe: it reuses the same ticket and never creates a duplicate."),
    "slot_lost_before_booking": ("The requested time filled up just before Servix could book it. Nothing was booked.",
                                 "Offer the customer another time."),
    "availability_unverified": ("The availability check failed, so Servix did not book anything.",
                                "Check availability in the dealership system, then book the time or offer another one."),
    "booking_disabled_degraded_mode": ("The AI was unavailable, so Servix did not attempt a booking.",
                                       "Read the conversation again, or book the requested time manually."),
    "slot_source_unverified": ("The requested time could not be traced to the customer's own words, so nothing was booked.",
                               "Check the conversation and confirm the time with the customer before booking."),
    "slot_in_past": ("The requested date has already passed.", "Ask the customer for a new date."),
}

WEEKDAYS: dict[int, tuple[str, ...]] = {
    0: ("monday", "mon", "somvar", "सोमवार"), 1: ("tuesday", "tues", "tue", "mangalvar", "मंगलवार"),
    2: ("wednesday", "wed", "budhvar", "बुधवार"), 3: ("thursday", "thurs", "thu", "guruvar", "गुरुवार"),
    4: ("friday", "fri", "shukravar", "शुक्रवार"), 5: ("saturday", "sat", "shanivar", "शनिवार"),
    6: ("sunday", "sun", "ravivar", "रविवार"),
}
WINDOWS: dict[str, tuple[str, ...]] = {
    "morning": ("morning", "subah", "सुबह"), "afternoon": ("afternoon", "dopahar", "दोपहर", "noon"),
    "evening": ("evening", "shaam", "sham", "शाम"),
}
MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
ACK = re.compile(r"\b(noted|booked|book|confirmed|done|scheduled|see you|kar diya|kar di|kar dete|ho gaya|ho gayi)\b|बुक|नोट|पक्का",
                 re.IGNORECASE)
STRONG_ACK = re.compile(r"\b(booked|confirmed|done|scheduled|kar diya|kar di|ho gaya|ho gayi)\b|बुक", re.IGNORECASE)
OFFER = re.compile(r"\?|\b(shall i|should i|kar dein|karein|chalega|available|open)\b", re.IGNORECASE)
ACCEPT = re.compile(r"\b(yes|haan|ha|ok|okay|sure|fine|please|confirm|theek|thik|done|go ahead|book)\b|हाँ|ठीक", re.IGNORECASE)
DEFER = re.compile(r"let me check|get back|will (?:confirm|let you know|revert|tell)|check with|batat[aiu]|bataung|"
                   r"soch ?ke|puch ?ke|pooch ?ke|confirm kar|बताता|बताती|सोच", re.IGNORECASE)
TIME = re.compile(r"\b(\d{1,2})(?::\d{2})?\s?(am|pm)\b|\bat (\d{1,2})\b", re.IGNORECASE)


def _word(text: str, token: str) -> bool:
    if re.fullmatch(r"[a-z ]+", token):
        return re.search(rf"\b{re.escape(token)}\b", text, re.IGNORECASE) is not None
    return token in text  # Devanagari: no word boundaries in Python's \b for these scripts


def _windows_in(text: str) -> set[str]:
    found = {w for w, toks in WINDOWS.items() if any(_word(text, t) for t in toks)}
    for m in TIME.finditer(text):
        hour = int(m.group(1) or m.group(3))
        pm = (m.group(2) or "").lower() == "pm" or (m.group(3) is not None and hour <= 7)
        h24 = hour + 12 if pm and hour < 12 else hour
        found.add("morning" if h24 < 12 else "afternoon" if h24 < 16 else "evening")
    return found


def _day_numbers(text: str) -> set[int]:
    """Explicit calendar days: ordinals (16th), day-month (16-Jan, 16 Jan), month-day (Jan 16)."""
    nums = set()
    for m in re.finditer(rf"(?<![\d.,])(\d{{1,2}})(?:st|nd|rd|th)\b|(?<![\d.,])(\d{{1,2}})[\s\-]?(?:{MONTHS})[a-z]*\b|"
                         rf"\b(?:{MONTHS})[a-z]*\.?\s(\d{{1,2}})\b", text, re.IGNORECASE):
        nums.add(int(next(g for g in m.groups() if g)))
    return nums


def _bare_day(text: str, day: int) -> bool:
    """A plain number equal to the day (e.g. "kal 13 evening"), not a time, amount or odometer reading."""
    for m in re.finditer(rf"(?<![\d.,:₹])0?{day}(?![\d.,:])", text):
        after = text[m.end():m.end() + 6].lower()
        before = text[max(0, m.start() - 4):m.start()].lower()
        if re.match(r"\s?(am|pm|baje|k\b|lakh|km|%)", after) or before.endswith(("at ", "rs ", "rs.")):
            continue
        return True
    return False


def _weekdays_in(text: str) -> set[int]:
    return {wd for wd, toks in WEEKDAYS.items() if any(_word(text, t) for t in toks)}


def matches_slot(text: str, slot_day: date, window: str, sent: date) -> tuple[bool, bool, bool]:
    """(names the booked day, names its time of day, names a DIFFERENT day or time of day)."""
    nums, wds, wins = _day_numbers(text), _weekdays_in(text), _windows_in(text)
    relative = ((slot_day == sent + timedelta(days=1) and re.search(r"\b(kal|tomorrow|tmrw)\b|कल", text, re.IGNORECASE))
                or (slot_day == sent and re.search(r"\b(aaj|today)\b|आज", text, re.IGNORECASE)))
    day_ok = slot_day.day in nums or slot_day.weekday() in wds or bool(relative) or _bare_day(text, slot_day.day)
    conflict = bool(nums - {slot_day.day}) or bool(wds - {slot_day.weekday()}) or bool(wins - {window})
    return day_ok, window in wins, conflict


def _msg_date(m: dict) -> date:
    return datetime.fromisoformat(m["ts"]).date()


def _ev(m: dict) -> dict:
    return {"message_id": m["id"], "ts": m["ts"], "sender": m["sender"], "quote": m["text"]}


def _confirmation(msgs: list[dict], final_ts: str, slot_day: date, window: str) -> Optional[dict]:
    """The dealership message after the customer's final choice that confirms this exact appointment."""
    for i, m in enumerate(msgs):
        if m["sender"] != "dealer" or m["ts"] <= final_ts or OFFER.search(m["text"]):
            continue
        day_ok, win_ok, conflict = matches_slot(m["text"], slot_day, window, _msg_date(m))
        if conflict:
            continue
        if day_ok and (win_ok or ACK.search(m["text"])):
            return _ev(m)
        if STRONG_ACK.search(m["text"]) and _accepted_offer(msgs[:i], slot_day, window):
            return _ev(m)
    return None


def _accepted_offer(before: list[dict], slot_day: date, window: str) -> bool:
    """The customer's last message(s) accepted the dealership's latest offer, and that offer was exactly this slot."""
    tail_customer = []
    for m in reversed(before):
        if m["sender"] == "customer":
            tail_customer.append(m)
            continue
        day_ok, win_ok, conflict = matches_slot(m["text"], slot_day, window, _msg_date(m))
        return (bool(tail_customer) and day_ok and win_ok and not conflict
                and any(ACCEPT.search(c["text"]) for c in tail_customer))
    return False


def _slot_label(slot_day: date, window: str) -> str:
    return f"{slot_day.strftime('%a %d %b').replace(' 0', ' ')}, {window}"


def appointment_advice(record: dict, thread: dict) -> Optional[dict[str, Any]]:
    """Advice for the record's appointment, or None when no appointment is involved."""
    t = record["ticket"]
    booking, slot = t["booking"], t.get("requested_slot")
    reasons = [r["code"] for r in record["trace"].get("needs_human_reasons", [])]
    msgs = sorted(thread["messages"], key=lambda m: m["ts"])

    failure = next((c for c in FAILURE_ADVICE if c in reasons), None)
    if failure:
        what, todo = FAILURE_ADVICE[failure]
        return {"state": "needs_intervention", "reason_code": failure, "text": todo, "detail": what, "evidence": None}

    if booking["status"] == "not_needed":
        return None

    slot_ev = next((e for e in record.get("evidence", []) if e["key"] == "requested_slot"), None)
    customer_src = [s for s in (slot_ev or {}).get("sources", []) if s["sender"] == "customer"]
    final_ts = max((s["ts"] for s in customer_src), default=None)

    if booking["status"] == "booked" and slot:
        slot_day = date.fromisoformat(slot["date"])
        label = f"{_slot_label(slot_day, slot['window'])}, slot {booking['slot_id']}, ticket {booking['ticket_id']}"
        conf = _confirmation(msgs, final_ts, slot_day, slot["window"]) if final_ts else None
        if conf:
            return {"state": "booked_confirmed", "reason_code": None,
                    "text": "No reply needed. The dealership already confirmed this time in the conversation.",
                    "detail": f"Booked: {label}", "evidence": conf}
        return {"state": "booked_unconfirmed", "reason_code": None,
                "text": "Let the customer know their appointment is booked.",
                "detail": f"Booked: {label}. The conversation has no dealership message confirming this time.",
                "evidence": None}

    # Not booked: has the customer been offered or asked something, or said they would come back?
    customers = [m for m in msgs if m["sender"] == "customer"]
    last_c = customers[-1] if customers else None
    after = [m for m in msgs if last_c and m["ts"] > last_c["ts"] and m["sender"] == "dealer"]
    offer = next((m for m in reversed(after) if OFFER.search(m["text"])), None)
    deferred = last_c is not None and DEFER.search(last_c["text"]) is not None
    if offer or deferred:
        ev = _ev(offer) if offer else _ev(last_c)
        detail = ("The dealership has already offered or asked, and the customer has not chosen yet."
                  if offer else "The customer said they would get back to the dealership.")
        if slot:
            detail += f" They first asked for {_slot_label(date.fromisoformat(slot['date']), slot['window'])}, which was not available."
        return {"state": "awaiting_customer", "reason_code": "customer_to_choose",
                "text": "Waiting for the customer to choose. Follow up if there is no reply.", "detail": detail, "evidence": ev}
    if slot:
        return {"state": "awaiting_customer", "reason_code": "slot_unavailable", "text": "Offer the customer another time.",
                "detail": f"{_slot_label(date.fromisoformat(slot['date']), slot['window'])} is full or closed. Nothing else was booked.",
                "evidence": None}
    return {"state": "awaiting_customer", "reason_code": "slot_unclear", "text": "Ask the customer for a day and time.",
            "detail": "The customer wants an appointment but has not given a specific day and time of day.", "evidence": None}
