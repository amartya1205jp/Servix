"""Booking calendar anchored on the thread's ``now`` (never the machine clock).

Covers every day from ``now`` through the end of the dealership's slot range plus a margin, so any
relative expression a customer can use for a real booking ("kal", "parso", "agle hafte Wednesday",
"6 Feb") lands inside the table. Step 2 renders this table into the LLM prompt so the model looks
dates up instead of doing calendar arithmetic; Step 1 uses it to validate slot requests.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal, Optional

ClosedReason = Literal["closed_sunday", "out_of_range"]
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# Clock-time -> window. Assumption (documented): before 12:00 morning, 12:00-15:59 afternoon,
# 16:00 onwards evening.
AFTERNOON_START_HOUR = 12
EVENING_START_HOUR = 16


@dataclass(frozen=True)
class CalendarDay:
    day: date
    weekday: str
    offset_days: int  # 0 = today, 1 = tomorrow
    closed_reason: Optional[ClosedReason]

    @property
    def bookable(self) -> bool:
        return self.closed_reason is None


class BookingCalendar:
    def __init__(self, today: date, slot_start: date, slot_end: date, margin_days: int) -> None:
        self.today = today
        self.slot_start = slot_start
        self.slot_end = slot_end
        last = max(today, slot_end + timedelta(days=margin_days))
        n = (last - today).days + 1
        self.days: tuple[CalendarDay, ...] = tuple(
            CalendarDay(day=d, weekday=WEEKDAYS[d.weekday()], offset_days=i, closed_reason=self.closed_reason(d))
            for i, d in ((i, today + timedelta(days=i)) for i in range(n)))

    @property
    def last_day(self) -> date:
        return self.days[-1].day

    def covers(self, d: date) -> bool:
        return self.today <= d <= self.last_day

    def closed_reason(self, d: date) -> Optional[ClosedReason]:
        if d.weekday() == 6:
            return "closed_sunday"
        if not (self.slot_start <= d <= self.slot_end):
            return "out_of_range"
        return None

    def days_until(self, d: date) -> int:
        return (d - self.today).days


def window_for_time(hour: int, minute: int = 0) -> str:
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("invalid clock time")
    if hour < AFTERNOON_START_HOUR:
        return "morning"
    if hour < EVENING_START_HOUR:
        return "afternoon"
    return "evening"
