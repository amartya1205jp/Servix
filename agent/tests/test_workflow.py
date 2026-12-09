"""Step 3 policy rules: service workflow (pickup vs drive-in), final slot selection, complaint
override, urgency from a named day. These check the deterministic policy given an extraction; the
model's semantic reading is measured by the official evaluation."""
from __future__ import annotations

import pytest

from servix.models.tools import Customer
from servix.models.trace import Trace
from servix.pipeline import rules
from servix.pipeline.identity import IdentityResult
from servix.pipeline.preprocess import prepare

from servix.pipeline.understanding import decide_with_llm

from .conftest import make_settings, make_thread
from .fakes import extraction

TWO_CARS = Customer(customer_id="C0002", name="T", phones=["+917232425978"],
                    vehicles=[{"reg_number": "KA02MH8141", "model": "Tata Punch"},
                              {"reg_number": "KA03HB8990", "model": "Toyota Glanza"}])
ONE_CAR = Customer(customer_id="C0001", name="T", phones=["+917232425978"],
                   vehicles=[{"reg_number": "KA05RY5217", "model": "Tata Nexon"}])


def slot(date, window="morning", msg="m1", time_text=None):
    return {"date": date, "window": window, "time_text": time_text, "msg": msg}


def decide(texts, x, customer=ONE_CAR, now="2027-01-13T12:00:00+05:30"):
    p = prepare(make_thread(texts, now=now), make_settings())
    ident = IdentityResult(customer=customer, method="phone" if customer else None)
    return decide_with_llm(p, ident, x, rules.assess(p), Trace("SYN-1"))


# ----------------------------------------------------------------------------- pickup vs drive-in
@pytest.mark.parametrize("llm_intent", ["service_booking", "pickup_drop"])
def test_explicit_dealer_pickup_is_pickup_drop_whatever_the_model_labelled(llm_intent):
    d = decide(["Need my Nexon picked up Thursday 10am for its periodic service"],
               extraction(intent=llm_intent, issue_category="periodic_service", wants_slot=True,
                          vehicle_handover="dealer_pickup_or_drop", slot_requests=[slot("2027-01-14")]))
    assert d.intent == "pickup_drop" and d.plan.slot_request.confirmed  # pickup slots are booked too


def test_pickup_mixed_with_a_repair_request_keeps_the_issue():
    d = decide(["Pick up the car Monday morning, battery drains overnight"],
               extraction(intent="service_booking", issue_category="battery", wants_slot=True,
                          vehicle_handover="dealer_pickup_or_drop", slot_requests=[slot("2027-01-18")]))
    assert (d.intent, d.issue_category) == ("pickup_drop", "battery")


@pytest.mark.parametrize("handover", ["customer_brings_car", "not_stated"])
def test_asking_about_pickup_then_declining_is_a_service_booking(handover):
    d = decide(["Do you do pickup?", "ok no I'll drive in myself", "Monday evening then"],
               extraction(intent="pickup_drop", issue_category="periodic_service", wants_slot=True,
                          vehicle_handover=handover, slot_requests=[slot("2027-01-18", "evening", "m3")]))
    assert d.intent == "service_booking" and d.plan.slot_request.window == "evening"


def test_customer_dropping_the_car_off_is_not_pickup_drop():
    d = decide(["Saturday 23rd morning please, I can drop it by 9"],
               extraction(intent="service_booking", wants_slot=True, vehicle_handover="customer_brings_car",
                          slot_requests=[slot("2027-01-23", time_text="by 9")]))
    assert d.intent == "service_booking"


def test_changing_pickup_arrangement_uses_the_final_slot():
    d = decide(["Pick up tomorrow morning?", "OK Monday evening pickup then, after 5"],
               extraction(intent="pickup_drop", wants_slot=True, vehicle_handover="dealer_pickup_or_drop",
                          slot_requests=[slot("2027-01-14", "morning", "m1"), slot("2027-01-18", "evening", "m2")]))
    sr = d.plan.slot_request
    assert d.intent == "pickup_drop" and (sr.day.isoformat(), sr.window, sr.source_message_id) == ("2027-01-18", "evening", "m2")


def test_pickup_demand_inside_a_complaint_stays_a_complaint():
    d = decide(["GALTI TUMHARI HAI. Ghar se pick karo aur theek karke wapas do"],
               extraction(intent="complaint", issue_category="engine", mood="angry", angry=True,
                          vehicle_handover="dealer_pickup_or_drop", wants_slot=True))
    assert d.intent == "complaint" and d.plan.slot_request is None and not d.plan.slot_unclear


def test_reschedule_of_a_pickup_booking_stays_reschedule():
    d = decide(["Please move my pickup to Wednesday afternoon"],
               extraction(intent="reschedule", wants_slot=True, vehicle_handover="dealer_pickup_or_drop",
                          slot_requests=[slot("2027-01-20", "afternoon")]))
    assert d.intent == "reschedule" and d.plan.slot_request.confirmed


def test_pickup_with_resolved_vehicle_among_two_cars():
    d = decide(["Monday subah pickup chahiye", "Punch"],
               extraction(intent="pickup_drop", wants_slot=True, vehicle_handover="dealer_pickup_or_drop",
                          vehicle={"model": "Tata Punch"}, slot_requests=[slot("2027-01-18", msg="m1")]),
               customer=TWO_CARS)
    assert (d.vehicle_model, d.vehicle_reg) == ("Tata Punch", "KA02MH8141") and d.reasons == []


def test_pickup_with_unresolved_vehicle_among_two_cars_abstains():
    d = decide(["Monday subah pickup chahiye"],
               extraction(intent="pickup_drop", wants_slot=True, vehicle_handover="dealer_pickup_or_drop",
                          vehicle={"ambiguous": True}, slot_requests=[slot("2027-01-18")]), customer=TWO_CARS)
    assert d.intent == "pickup_drop" and d.vehicle_reg is None and "vehicle_ambiguous" in d.reasons


# ----------------------------------------------------------------------------- final slot selection
def test_last_named_slot_wins_after_multiple_changes():
    d = decide(["Friday morning", "Actually Saturday morning", "Let's do Monday 18th evening then. Final"],
               extraction(intent="service_booking", wants_slot=True, slot_requests=[
                   slot("2027-01-15", "morning", "m1"), slot("2027-01-16", "morning", "m2"),
                   slot("2027-01-18", "evening", "m3")]))
    assert (d.plan.slot_request.day.isoformat(), d.plan.slot_request.window) == ("2027-01-18", "evening")


def test_full_or_closed_slot_still_counts_as_the_request():
    d = decide(["Sunday ko subah 10 baje aa jaun?", "sochke batata hu"],
               extraction(intent="service_booking", issue_category="ac", wants_slot=True,
                          slot_requests=[slot("2027-01-17", None, "m1", "subah 10 baje")]),
               now="2027-01-15T18:05:00+05:30")
    sr = d.plan.slot_request
    assert sr.confirmed and (sr.day.isoformat(), sr.window) == ("2027-01-17", "morning")
    assert d.urgency == "medium" and d.reasons == []  # booking module turns Sunday into awaiting_customer


def test_wants_slot_without_a_specific_day_is_unclear():
    d = decide(["next week kabhi bhi shift kar do, main confirm kar dungi"],
               extraction(intent="reschedule", wants_slot=True))
    assert d.plan.slot_request is None and d.plan.slot_unclear and "slot_unclear" in d.reasons


def test_named_day_without_window_drives_urgency_but_is_not_booked():
    d = decide(["Baleno ki service 20 tareekh ko karwa dijiye"],
               extraction(intent="service_booking", wants_slot=True,
                          slot_requests=[slot("2027-01-20", None)]), now="2027-01-14T13:00:00+05:30")
    assert d.plan.slot_request is None and d.urgency == "medium" and "slot_unclear" in d.reasons


def test_slot_outside_the_calendar_is_never_booked():
    d = decide(["book 2030-01-01 morning"],
               extraction(intent="service_booking", wants_slot=True, slot_requests=[slot("2030-01-01")]))
    assert d.plan.slot_request is None and d.plan.slot_unclear


# ----------------------------------------------------------------------------- complaint override
@pytest.mark.parametrize("llm_intent", ["status_query", "payment_query"])
def test_angry_or_legal_dispute_about_a_job_or_bill_is_a_complaint(llm_intent):
    d = decide(["3 weeks and still no car. I will post on Google and Facebook about you"],
               extraction(intent=llm_intent, mood="angry", angry=True))
    assert d.intent == "complaint" and d.escalation_reason == "angry"


def test_polite_frustrated_status_query_is_not_turned_into_a_complaint():
    d = decide(["Still waiting for an update, need it this week please"],
               extraction(intent="status_query", mood="frustrated", time_pressure="this_week"))
    assert d.intent == "status_query" and d.escalation_reason == "none" and d.urgency == "medium"


@pytest.mark.parametrize("text,window", [
    ("9am", "morning"), ("10 baje", "morning"), ("4:30 pm", "evening"), ("around 2", "afternoon"),
    ("after 5", "evening"), ("by 9", "morning"), ("subah", "morning"), ("shaam ko", "evening"),
    ("20 tareekh", None), ("21 ko", None), ("Jan 16", None), ("same time", None), (None, None),
])
def test_time_text_parsing_only_accepts_real_clock_times(text, window):
    from servix.pipeline.understanding import _window_from_text
    assert _window_from_text(text) == window


def test_date_number_is_never_read_as_a_clock_time_so_nothing_is_booked():
    d = decide(["Baleno ki service 20 tareekh ko karwa dijiye"],
               extraction(intent="service_booking", wants_slot=True,
                          slot_requests=[slot("2027-01-20", None, time_text="20 tareekh")]),
               now="2027-01-14T13:00:00+05:30")
    assert d.plan.slot_request is None and d.plan.slot_unclear
