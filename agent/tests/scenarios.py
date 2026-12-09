"""Scripted AI readings of selected supplied samples, for deterministic tests only.

Each entry is what a correct model reading of that conversation looks like (the model only lists
facts and quotes; the real pipeline still verifies every quote, checks dealership records, checks
availability and books with the real mock tools). Used by the backend cockpit tests and by the
browser test app (tests/ui_app.py). Never shipped: the Docker image copies only agent/servix.

These are written from the conversation text, not copied from the evaluation labels.
"""
from __future__ import annotations

from .fakes import extraction


def slot(date: str, window, msg: str, time_text=None) -> dict:
    return {"date": date, "window": window, "time_text": time_text, "msg": msg}


QUOTES = {
    "D047": "wife ke liye ek chhoti automatic gaadi dekh rahe hai, city mein chalane ke liye. Kya options hai aapke paas?",
    "D015": "waise aajkal purani gaadi ka kitna mil jata hai? soch raha hu badal du ab",
    "D045": "do you guys sell accessories? Looking for a dashcam and proper seat covers",
    "D042": "Also, how much is the extended warranty for a 2021 Nexon? Mine's at 90k already",
}

# thread id -> (distinctive customer text that identifies the thread in the prompt, extraction)
SCENARIOS: dict[str, tuple[str, dict]] = {
    "D021": ("police complaint karunga", extraction(
        intent="complaint", intent_msg=["m1", "m4"], vehicle={"model": "Swift"}, issue_category="none", mood="angry",
        angry=True, legal_threat=True, escalation_quotes=["Warna main seedha police complaint karunga, FIR karwa dunga."])),
    "D001": ("Dzire serviced this Saturday", extraction(
        intent="service_booking", intent_msg=["m1"], vehicle={"model": "Dzire"}, issue_category="periodic_service",
        wants_slot=True, vehicle_handover="customer_brings_car",
        slot_requests=[slot("2027-01-16", "morning", "m1"), slot("2027-01-16", "afternoon", "m3", "around 2")])),
    "D052": ("can I book Verna service Friday morning", extraction(
        intent="service_booking", intent_msg=["m1"], vehicle={"reg": "TN09ZK5748", "model": "Verna"},
        issue_category="periodic_service", wants_slot=True, vehicle_handover="customer_brings_car",
        slot_requests=[slot("2027-01-15", "morning", "m1"), slot("2027-01-16", "morning", "m8"),
                       slot("2027-01-18", "evening", "m11")])),
    "D017": ("full service for my Swift", extraction(
        intent="service_booking", intent_msg=["m2"], vehicle={"reg": "MH12YA1245", "model": "Swift"},
        issue_category="periodic_service", wants_slot=True, vehicle_handover="customer_brings_car",
        slot_requests=[slot("2027-01-23", "morning", "m2")])),
    "D002": ("Baleno ki service 20 tareekh", extraction(
        intent="service_booking", intent_msg=["m2"], vehicle={"model": "Baleno"}, issue_category="periodic_service",
        wants_slot=True, slot_requests=[slot("2027-01-20", None, "m2")])),
    "D018": ("Usko Sunday kar sakte ho", extraction(
        intent="reschedule", intent_msg=["m1"], vehicle={"model": "Sonet"}, issue_category="none", wants_slot=True,
        slot_requests=[slot("2027-01-17", "morning", "m1")])),
    "D047": ("wife ke liye ek chhoti automatic", extraction(
        intent="other", intent_msg=["m1"], vehicle={"model": "Creta"}, mood="positive",
        sales_interest="new_car", sales_quotes=[QUOTES["D047"]])),
    "D015": ("Venue 1.37 lakh", extraction(
        intent="service_booking", intent_msg=["m1"], vehicle={"model": "Venue"}, issue_category="periodic_service",
        wants_slot=True, vehicle_handover="customer_brings_car", slot_requests=[slot("2027-01-25", "morning", "m1")],
        sales_interest="exchange", sales_quotes=[QUOTES["D015"]])),
    "D045": ("recently moved to Bangalore", extraction(
        intent="service_booking", intent_msg=["m1"], vehicle={"reg": "TS09EK4471", "model": "Creta"},
        issue_category="periodic_service", wants_slot=True, vehicle_handover="customer_brings_car",
        slot_requests=[slot("2027-01-15", "evening", "m1")], sales_interest="accessories", sales_quotes=[QUOTES["D045"]])),
    "D042": ("do you offer pickup? I'm in Whitefield", extraction(
        intent="pickup_drop", intent_msg=["m1"], vehicle={"model": "Nexon"}, issue_category="periodic_service",
        wants_slot=True, vehicle_handover="dealer_pickup_or_drop", slot_requests=[slot("2027-01-14", "morning", "m1", "10am")],
        sales_interest="extended_warranty", sales_quotes=[QUOTES["D042"]])),
    "D058": ("WHEEL ALIGNMENT KARWAYA", extraction(  # angry; "AGLI BAAR SE HYUNDAI LUNGA" is not a lead
        intent="complaint", intent_msg=["m1"], vehicle={"model": "Dzire"}, issue_category="tyres", mood="angry",
        angry=True, escalation_quotes=["TIME KI KOI VALUE NAHI HAI AAPKO"])),
}
