import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as appmod  # noqa: E402


@pytest.fixture(autouse=True)
def client():
    appmod.cfg.failure_rate = 0.0
    appmod.cfg.min_delay_ms = 0
    appmod.cfg.max_delay_ms = 0
    appmod.load_state()
    return TestClient(appmod.app)


@pytest.fixture
def c(client):
    return client


def first_customer():
    return appmod.CUSTOMERS[0]


def test_health(c):
    assert c.get("/health").json() == {"status": "ok"}


def test_lookup_phone_and_404(c):
    cu = first_customer()
    r = c.get("/customer_lookup", params={"phone": cu["phones"][0]})
    assert r.status_code == 200 and r.json()["customer_id"] == cu["customer_id"]
    assert c.get("/customer_lookup", params={"phone": "+910000000000"}).status_code == 404


def test_lookup_phone_plus_as_space(c):
    cu = first_customer()
    r = c.get("/customer_lookup?phone=" + cu["phones"][0].lstrip("+"))
    assert r.status_code == 200


def test_lookup_reg_normalised(c):
    cu = first_customer()
    reg = cu["vehicles"][0]["reg_number"]
    messy = f"{reg[:2]}-{reg[2:4]} {reg[4:]}".lower()
    r = c.get("/customer_lookup", params={"reg_number": messy})
    assert r.status_code == 200 and r.json()["customer_id"] == cu["customer_id"]
    assert c.get("/customer_lookup", params={"reg_number": "ZZ99ZZ9999"}).status_code == 404


def test_lookup_name(c):
    r = c.get("/customer_lookup", params={"name": "rahul"})
    m = r.json()["matches"]
    assert 1 <= len(m) <= 5 and all("rahul" in x["name"].lower() for x in m)
    assert c.get("/customer_lookup", params={"name": "zzzzqq"}).json() == {"matches": []}


def test_lookup_no_params(c):
    assert c.get("/customer_lookup").status_code == 400


def test_slots_list_and_single(c):
    r = c.get("/slot_availability", params={"date": "2027-01-14"})
    assert [s["window"] for s in r.json()] == ["morning", "afternoon", "evening"]
    r = c.get("/slot_availability", params={"date": "2027-01-14", "window": "morning"})
    j = r.json()
    assert j["slot_id"] == "S0114M" and j["available"] is True and j["remaining"] > 0


def test_slots_sunday_and_range(c):
    r = c.get("/slot_availability", params={"date": "2027-01-17"})
    assert r.status_code == 404 and r.json() == {"error": "no_slots", "reason": "closed_sunday"}
    r = c.get("/slot_availability", params={"date": "2027-03-01"})
    assert r.status_code == 404 and r.json()["reason"] == "out_of_range"
    r = c.get("/slot_availability", params={"date": "2027-01-11"})  # Monday before range
    assert r.json()["reason"] == "out_of_range"


def test_full_slot(c):
    j = c.get("/slot_availability", params={"date": "2027-01-16", "window": "morning"}).json()
    assert j["available"] is False and j["remaining"] == 0
    r = c.post("/create_ticket", json={"thread_id": "t", "customer_id": None, "intent": "service_booking",
                                       "slot_id": "S0116M", "summary": "x", "escalate": False})
    assert r.status_code == 409 and r.json() == {"error": "slot_full"}
    assert c.get("/admin/tickets").json()["count"] == 0


def body(tid="t1", slot="S0114M"):
    return {"thread_id": tid, "customer_id": "C0001", "intent": "service_booking",
            "slot_id": slot, "summary": "s", "escalate": False}


def test_booking_increments(c):
    before = c.get("/slot_availability", params={"date": "2027-01-14", "window": "morning"}).json()["remaining"]
    r = c.post("/create_ticket", json=body())
    assert r.status_code == 200 and r.json()["slot_id"] == "S0114M" and r.json()["ticket_id"]
    after = c.get("/slot_availability", params={"date": "2027-01-14", "window": "morning"}).json()["remaining"]
    assert after == before - 1


def test_no_slot_ticket(c):
    r = c.post("/create_ticket", json=body(slot=None))
    assert r.status_code == 200 and r.json()["slot_id"] is None


def test_idempotent_replay(c):
    orig_booked = appmod.SLOTS["S0114M"]["booked"]
    h = {"Idempotency-Key": "k1"}
    a = c.post("/create_ticket", json=body(), headers=h).json()
    b = c.post("/create_ticket", json=body(), headers=h).json()
    assert b["ticket_id"] == a["ticket_id"] and b["idempotent_replay"] is True
    assert c.get("/admin/tickets").json()["count"] == 1
    assert appmod.SLOTS["S0114M"]["booked"] == orig_booked + 1  # booked once only


def test_no_key_makes_new_tickets(c):
    a = c.post("/create_ticket", json=body()).json()
    b = c.post("/create_ticket", json=body()).json()
    assert a["ticket_id"] != b["ticket_id"]
    assert c.get("/admin/tickets").json()["count"] == 2


def test_commit_then_fail_and_retry_with_key(c):
    h = {"Idempotency-Key": "k2", "X-Test-Force-Fail": "after"}
    r = c.post("/create_ticket", json=body(), headers=h)
    assert r.status_code == 503
    assert c.get("/admin/tickets").json()["count"] == 1  # committed despite 503
    r2 = c.post("/create_ticket", json=body(), headers={"Idempotency-Key": "k2"})
    assert r2.status_code == 200 and r2.json()["idempotent_replay"] is True
    assert c.get("/admin/tickets").json()["count"] == 1


def test_commit_then_fail_retry_without_key_duplicates(c):
    r = c.post("/create_ticket", json=body(), headers={"X-Test-Force-Fail": "after"})
    assert r.status_code == 503
    c.post("/create_ticket", json=body())
    assert c.get("/admin/tickets").json()["count"] == 2


def test_fail_before_commit_saves_nothing(c):
    r = c.post("/create_ticket", json=body(), headers={"X-Test-Force-Fail": "before"})
    assert r.status_code == 503
    assert c.get("/admin/tickets").json()["count"] == 0


def test_random_failure_split():
    appmod.cfg.failure_rate = 1.0
    appmod.cfg.min_delay_ms = appmod.cfg.max_delay_ms = 0
    appmod.load_state()
    cl = TestClient(appmod.app)
    for i in range(200):
        assert cl.post("/create_ticket", json=body(f"t{i}", None)).status_code == 503
    n = len(appmod.TICKETS)
    assert 60 < n < 140  # roughly half committed


def test_injected_failure_on_lookup():
    appmod.cfg.failure_rate = 1.0
    cl = TestClient(appmod.app)
    assert cl.get("/customer_lookup", params={"name": "a"}).status_code == 503
    assert cl.get("/health").status_code == 200
    assert cl.get("/admin/tickets").status_code == 200  # admin never fails


def test_reset(c):
    c.post("/create_ticket", json=body(), headers={"Idempotency-Key": "k9"})
    assert c.post("/admin/reset").status_code == 200
    assert c.get("/admin/tickets").json()["count"] == 0
    r = c.post("/create_ticket", json=body(), headers={"Idempotency-Key": "k9"})
    assert "idempotent_replay" not in r.json()
    c.post("/admin/reset")
    orig = appmod.SLOTS["S0114M"]["booked"]
    c.post("/create_ticket", json=body())
    c.post("/admin/reset")
    assert appmod.SLOTS["S0114M"]["booked"] == orig
