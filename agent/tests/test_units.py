"""Pure-function units: normalisation, calendar, policy, config, deadline."""
from __future__ import annotations

from datetime import date

import pytest

from servix.config import ConfigError, RetryPolicy
from servix.deadline import Deadline
from servix.normalize import extract_regs, mask_phone, normalize_phone, normalize_reg
from servix.pipeline.calendar import BookingCalendar, window_for_time
from servix.pipeline.policy import combine_urgency, constrain_issue_category, escalation_reason, urgency_for_days

from .conftest import make_settings


@pytest.mark.parametrize("raw,expected", [
    ("+917232425978", "+917232425978"), ("917232425978", "+917232425978"), ("+91 72324-25978", "+917232425978"),
    ("0091 7232425978", "+917232425978"), ("12345", None), ("", None), ("+91abc", None),
])
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("KA05MH1234", "KA05MH1234"), ("ka-05 mh 1234", "KA05MH1234"), ("MH12 FZ 2674", "MH12FZ2674"),
    ("22BH1234AB", "22BH1234AB"), ("ZZ99ZZ9999", None), ("hello", None), (None, None),
])
def test_normalize_reg(raw, expected):
    assert normalize_reg(raw) == expected


def test_extract_regs_from_free_text():
    assert extract_regs("Creta MH12 FZ 2674, also TN 09 ZK 5748 and KA51XY6374") == \
        ["MH12FZ2674", "TN09ZK5748", "KA51XY6374"]
    assert extract_regs("5100 ka pending bill, 20 tareekh ko, Rs 9,700") == []
    assert extract_regs("call 9876543210") == []


def test_mask_phone_keeps_last_four_only():
    assert mask_phone("+917232425978").endswith("5978") and "7232" not in mask_phone("+917232425978")


def test_calendar_covers_whole_booking_horizon_plus_margin():
    cal = BookingCalendar(date(2027, 1, 11), date(2027, 1, 12), date(2027, 2, 6), margin_days=14)
    assert cal.days[0].day == date(2027, 1, 11) and cal.days[0].offset_days == 0
    assert cal.last_day == date(2027, 2, 20)
    assert cal.covers(date(2027, 2, 6))
    assert cal.closed_reason(date(2027, 1, 17)) == "closed_sunday"
    assert cal.closed_reason(date(2027, 1, 11)) == "out_of_range"
    assert cal.closed_reason(date(2027, 2, 8)) == "out_of_range"
    assert cal.closed_reason(date(2027, 1, 16)) is None
    assert cal.days_until(date(2027, 1, 13)) == 2


@pytest.mark.parametrize("h,w", [(9, "morning"), (11, "morning"), (12, "afternoon"), (14, "afternoon"),
                                 (15, "afternoon"), (16, "evening"), (19, "evening")])
def test_window_for_time(h, w):
    assert window_for_time(h) == w


def test_escalation_precedence_legal_over_safety_over_angry():
    assert escalation_reason(["angry", "safety_risk", "legal_threat"]) == "legal_threat"
    assert escalation_reason(["angry", "safety_risk"]) == "safety_risk"
    assert escalation_reason(["angry"]) == "angry"
    assert escalation_reason([]) == "none"


@pytest.mark.parametrize("days,u", [(0, "high"), (1, "high"), (2, "medium"), (6, "medium"), (8, "medium"),
                                    (10, "low"), (14, "low")])
def test_urgency_bands(days, u):
    assert urgency_for_days(days) == u


def test_escalation_forces_high_urgency():
    assert combine_urgency(escalate=True, car_stuck=False, days_away=20, time_pressure=None) == "high"
    assert combine_urgency(escalate=False, car_stuck=False, days_away=None, time_pressure=None) == "low"


def test_issue_category_constraints():
    assert constrain_issue_category("reschedule", "periodic_service", new_problem_reported=False) == "none"
    assert constrain_issue_category("cancel", "brakes", new_problem_reported=True) == "brakes"
    assert constrain_issue_category("payment_query", "ac", new_problem_reported=False) == "none"
    assert constrain_issue_category("service_booking", "ac", new_problem_reported=False) == "ac"


def test_settings_reject_reserve_that_cannot_hold_worst_case_ticket_retries():
    slow = RetryPolicy(max_attempts=10, attempt_timeout_s=6.0, backoff_base_s=0.3, backoff_cap_s=2.0)
    with pytest.raises(ConfigError):
        make_settings(ticket_policy=slow, ticket_reserve_s=10.0)
    make_settings(ticket_policy=slow, ticket_reserve_s=30.0)  # 4 x 6 s + 2.1 s backoff fits


def test_default_settings_are_consistent(monkeypatch):
    from servix.config import load_settings
    monkeypatch.delenv("REQUEST_DEADLINE_S", raising=False)
    monkeypatch.delenv("TICKET_RESERVE_S", raising=False)
    s = load_settings()
    assert s.ticket_policy.worst_case_s(s.ticket_guaranteed_attempts) <= s.ticket_reserve_s < s.request_deadline_s
    assert s.request_deadline_s < 120  # eval runner timeout


@pytest.mark.parametrize("url", ["ftp://x", "http://", "http://host/admin", "http://host?x=1"])
def test_settings_reject_unsafe_tool_urls(url):
    with pytest.raises(ConfigError):
        make_settings(mock_tools_url=url)


def test_deadline_reserve_never_extends():
    now = [100.0]
    d = Deadline.after(10, clock=lambda: now[0])
    r = d.reserve(4)
    assert r.remaining() == pytest.approx(6) and d.remaining() == pytest.approx(10)
    now[0] = 107
    assert r.expired() and d.remaining() == pytest.approx(3)
