"""Cockpit API (/api/*): empty workspace by default; the supplied sample conversations are browsable,
masked, labelled as assignment samples and never carry ground truth; reading one runs the real
pipeline; workspace isolation; cockpit-only handover; no intake/import/channel endpoints; rate
limits; and the unchanged /process contract."""
from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager

import httpx
import pytest

from servix.demo import api as demo_api
from servix.demo.masking import mask_reg, mask_text
from servix.demo.ratelimit import SlidingWindow
from servix.llm.router import ModelRouter
from servix.main import create_app
from servix.schema_check import thread_schema_errors, ticket_schema_errors

from .conftest import LABELLED, make_settings
from .fakes import FakeAdapter, extraction

RAW_PHONE = re.compile(r"\+91\d{10}|\b91\d{10}\b|\b[6-9]\d{9}\b")
RAW_PLATE = re.compile(r"\b(?:KA|MH|TN|AP|TS)\s?\d{2}\s?[A-Z]{1,3}\s?\d{4}\b")
WS = {"X-Servix-Workspace": "test-workspace-0001"}
WS2 = {"X-Servix-Workspace": "test-workspace-0002"}
BOOKING = extraction(intent="service_booking", issue_category="periodic_service", intent_msg=["m1"], wants_slot=True,
                     vehicle_handover="customer_brings_car",
                     slot_requests=[{"date": "2027-01-16", "window": "afternoon", "time_text": None, "msg": "m1"}])


@pytest.fixture(autouse=True)
def fresh_limits(monkeypatch):
    monkeypatch.setattr(demo_api, "_read_limit", SlidingWindow(1000, 60))
    monkeypatch.setattr(demo_api, "_process_limit", SlidingWindow(1000, 60))


@asynccontextmanager
async def client(transport, adapter=None):
    r = ModelRouter({"gemini": adapter}, {"gemini": ("g1",)}, ("gemini",), concurrency={"gemini": 2},
                    min_attempt_s=0.05) if adapter else None
    app = create_app(settings=make_settings(), transport=transport, router=r, use_env_router=False)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://agent", timeout=60) as c:
            yield c


def test_masking_functions():
    assert mask_reg("KA51JX1253") == "KA51••53"
    t = mask_text("Call +919812345678 about TN 09 ZK 5748, or 9812345678")
    assert "9812345678" not in t and "5748" not in t and "••••••5678" in t and "TN09••48" in t
    assert mask_text("5100 ka bill, 20 tareekh") == "5100 ka bill, 20 tareekh"


async def test_workspace_starts_empty_and_requires_an_id(mock_server, recording):
    async with client(recording) as c:
        no_id = await c.get("/api/threads")
        lst = (await c.get("/api/threads", headers=WS)).json()
        tickets = (await c.get("/api/tickets", headers=WS)).json()
        m = (await c.get("/api/metrics", headers=WS)).json()
    assert no_id.status_code == 400 and no_id.json()["error"] == "workspace_missing"
    assert lst == {"items": [], "count": 0} and tickets == {"items": []}
    assert m["session"]["tickets"] == 0 and m["session"]["avg_latency_ms"] is None  # nothing seeded or invented
    assert m["evaluation"]["label"] == "Measured on 60 labelled development conversations. Not production or hidden-test accuracy."
    assert m["evaluation"]["intent_f1"] == json.loads((LABELLED.parents[1] / "results.json").read_text())["intent_f1"]  # one source of truth


def _sample(sid):
    return json.loads((LABELLED.parent / ("labelled" if int(sid[1:]) <= 60 else "unlabelled") / "threads" / f"{sid}.json").read_text())


async def test_all_supplied_samples_are_listed_masked_and_labelled(mock_server, recording):
    async with client(recording) as c:
        r = await c.get("/api/samples", headers=WS)
        one = await c.get("/api/samples/D021", headers=WS)
        bad = await c.get("/api/samples/../labels/D021", headers=WS)
        unknown = await c.get("/api/samples/D999", headers=WS)
    body = r.json()
    ids = [i["id"] for i in body["items"]]
    assert ids == [f"D{n:03d}" for n in range(1, 101)]  # 60 labelled + 40 unlabelled threads, nothing else
    assert "not live customer traffic" in body["notice"] and "Trackaroo" in body["notice"]
    assert all(not i["in_workspace"] and not i["processed"] for i in body["items"])
    text = json.dumps(body) + one.text
    assert not RAW_PHONE.search(text) and not RAW_PLATE.search(text)
    assert one.json()["thread"]["source"] == "sample" and one.json()["thread"]["thread_id"] == "D021"
    assert bad.status_code == 404 and unknown.status_code == 404
    assert mock_server.TICKETS == []  # browsing reads nothing and books nothing


async def test_ground_truth_never_reaches_the_cockpit(mock_server, recording):
    label = json.loads((LABELLED / "labels" / "D001.json").read_text())
    async with client(recording, FakeAdapter("gemini", {"g1": [BOOKING]})) as c:
        texts = [(await c.get("/api/samples", headers=WS)).text, (await c.get("/api/samples/D001", headers=WS)).text,
                 (await c.post("/api/samples/D001", headers=WS)).text, (await c.get("/api/threads", headers=WS)).text,
                 (await c.get("/api/metrics", headers=WS)).text]
    for t in texts:
        for key in ("acceptable_abstain", "forbidden_actions", '"expected"', '"notes"'):
            assert key not in t
        if label.get("notes"):
            assert label["notes"] not in t


def test_every_sample_conforms_to_the_official_thread_schema():
    from servix.demo.catalog import load_catalog
    cat = load_catalog()
    assert len(cat) == 100
    for sid in cat:
        assert thread_schema_errors(_sample(sid)) == []


async def test_reading_a_sample_runs_the_real_pipeline_and_keeps_its_id(mock_server, recording):
    async with client(recording, FakeAdapter("gemini", {"g1": [BOOKING]})) as c:
        r = await c.post("/api/samples/D001", headers=WS)
        again = await c.post("/api/samples/D001", headers=WS)  # already read: returned, not re-run
        lst = (await c.get("/api/threads", headers=WS)).json()
        samples = {i["id"]: i for i in (await c.get("/api/samples", headers=WS)).json()["items"]}
        m = (await c.get("/api/metrics", headers=WS)).json()
    body = r.json()
    conv, rec = body["conversation"], body["record"]
    assert r.status_code == 200 and conv["thread_id"] == "D001" and conv["source"] == "sample"
    assert rec["ticket"]["thread_id"] == "D001"
    assert rec["trace"]["idempotency_key"] == "servix:D001" and rec["trace"]["latency_ms"] is not None
    assert rec["ticket"]["usage"]["llm_calls"] == 1
    assert again.status_code == 200 and again.json()["record"]["processed_at"] == rec["processed_at"]
    assert [t["thread_id"] for t in lst["items"]] == ["D001"]
    assert samples["D001"]["in_workspace"] and samples["D001"]["processed"] and not samples["D002"]["in_workspace"]
    assert len(mock_server.TICKETS) == 1 and mock_server.TICKETS[0]["thread_id"] == "D001"
    assert m["session"]["tickets"] == 1 and m["session"]["sources"] == {"sample": 1}
    dumped = json.dumps(body)
    assert not RAW_PHONE.search(dumped) and not RAW_PLATE.search(dumped)
    msgs = {m["id"]: m for m in body["thread"]["messages"]}
    for item in rec["evidence"]:
        for src in item["sources"]:
            assert src["quote"] in msgs[src["message_id"]]["text"]


async def test_cockpit_matches_post_process_for_the_same_sample(mock_server, recording):
    async with client(recording, FakeAdapter("gemini", {"g1": [BOOKING, BOOKING]})) as c:
        official = (await c.post("/process", json=_sample("D001"))).json()
        cockpit = (await c.post("/api/samples/D001", headers=WS)).json()["record"]["ticket"]
    assert cockpit["booking"] == official["booking"] and cockpit["intent"] == official["intent"]
    assert len(mock_server.TICKETS) == 1  # same idempotency key: one ticket per conversation, never a duplicate


async def test_arbitrary_creation_endpoints_are_gone(mock_server, recording):
    async with client(recording) as c:
        codes = [(await c.post(p, headers=WS, json={})).status_code for p in ("/api/intake", "/api/intake/import", "/api/examples/D001")]
        codes += [(await c.get(p, headers=WS)).status_code for p in ("/api/channels", "/api/examples")]
    assert all(code in (404, 405) for code in codes)


async def test_workspaces_are_isolated(mock_server, recording):
    async with client(recording, FakeAdapter("gemini", {"g1": [BOOKING]})) as c:
        await c.post("/api/samples/D001", headers=WS)
        other = (await c.get("/api/threads", headers=WS2)).json()
        peek = await c.get("/api/threads/D001", headers=WS2)
        sample_view = {i["id"]: i for i in (await c.get("/api/samples", headers=WS2)).json()["items"]}
    assert other["count"] == 0 and peek.status_code == 404 and not sample_view["D001"]["in_workspace"]


async def test_handover_is_workspace_only_and_delete_removes(mock_server, recording):
    async with client(recording, FakeAdapter("gemini", {"g1": [extraction(intent="complaint", legal_threat=True)]})) as c:
        await c.post("/api/samples/D021", headers=WS)
        took = (await c.post("/api/tickets/D021/handover", headers=WS, json={"action": "take"})).json()
        m = (await c.get("/api/metrics", headers=WS)).json()
        gone = await c.delete("/api/threads/D021", headers=WS)
        after = (await c.get("/api/threads", headers=WS)).json()
    assert took["handover"]["status"] == "with_human" and "Nobody was notified" in took["notice"] and "until the Servix server restarts" in took["notice"]
    assert m["session"]["escalations"] == 1 and m["session"]["escalations_open"] == 0
    assert gone.status_code == 200 and after["count"] == 0


async def test_ai_rate_limit_saves_the_conversation_and_says_so(mock_server, recording, monkeypatch):
    monkeypatch.setattr(demo_api, "_process_limit", SlidingWindow(1, 60))
    async with client(recording, FakeAdapter("gemini", {})) as c:
        first = await c.post("/api/samples/D010", headers=WS)
        second = await c.post("/api/samples/D011", headers=WS)
        contract = await c.post("/process", json=_sample("D010"))
    assert first.status_code == 200 and second.status_code == 202
    assert second.json()["record"] is None and "8 conversations a minute" in second.json()["warning"]
    assert second.json()["conversation"]["thread_id"] == "D011"  # saved in the inbox as "Not read yet"
    assert contract.status_code == 200 and ticket_schema_errors(contract.json()) == []
    assert set(contract.json()) == set(json.loads((LABELLED.parents[1] / "schema/ticket.schema.json").read_text())["properties"])
