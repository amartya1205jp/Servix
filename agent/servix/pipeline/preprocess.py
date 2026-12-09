"""Deterministic preprocessing of a validated thread. No network, no LLM."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from ..config import Settings
from ..models.thread import Message, Thread
from ..normalize import extract_regs, normalize_phone
from .calendar import BookingCalendar


@dataclass(frozen=True)
class PreparedThread:
    thread: Thread
    now: datetime
    today: date
    messages: tuple[Message, ...]  # chronological (stable for equal timestamps)
    customer_messages: tuple[Message, ...]  # sender == customer, any type
    own_words: tuple[Message, ...]  # customer messages that are not forwarded third-party content
    customer_phones: tuple[str, ...]  # E.164, de-duplicated, most recent first
    reg_mentions: tuple[str, ...]  # normalised plates mentioned by the customer, first mention first
    calendar: BookingCalendar


def prepare(thread: Thread, settings: Settings) -> PreparedThread:
    msgs = tuple(sorted(thread.messages, key=lambda m: m.ts))
    customer = tuple(m for m in msgs if m.sender == "customer")
    own = tuple(m for m in customer if m.type != "forwarded")

    phones: list[str] = []
    for m in reversed(customer):  # most recent first: the latest number is the likeliest current one
        p = normalize_phone(m.phone)
        if p and p not in phones:
            phones.append(p)

    regs: list[str] = []
    for m in own:  # plates inside forwarded third-party content are not the customer's claim
        for r in extract_regs(m.text):
            if r not in regs:
                regs.append(r)

    today = thread.now.date()
    cal = BookingCalendar(today, settings.slot_range_start, settings.slot_range_end, settings.calendar_margin_days)
    return PreparedThread(thread=thread, now=thread.now, today=today, messages=msgs, customer_messages=customer,
                          own_words=own, customer_phones=tuple(phones), reg_mentions=tuple(regs), calendar=cal)
