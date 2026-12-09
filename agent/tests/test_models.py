"""Input/output models against the official schemas."""
from __future__ import annotations

import json

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from servix.models.thread import Thread
from servix.models.ticket import Ticket
from servix.schema_check import ticket_schema_errors

from .conftest import REPO, all_thread_files

THREAD_SCHEMA = Draft202012Validator(json.loads((REPO / "schema" / "thread.schema.json").read_text()))


def _valid_ticket() -> dict:
    return {
        "thread_id": "D001", "customer_id": "C0004", "intent": "service_booking",
        "vehicle": {"model": "Maruti Dzire", "reg_number": "KA51JX1253"},
        "issue_category": "periodic_service", "urgency": "medium", "mood": "neutral",
        "requested_slot": {"date": "2027-01-16", "window": "afternoon"},
        "booking": {"status": "booked", "slot_id": "S0116A", "ticket_id": "T00001"},
        "escalation": {"escalate": False, "reason": "none"},
        "sales_lead": {"is_lead": False, "interest": "none", "evidence": []},
        "injection_detected": False, "needs_human": False,
        "usage": {"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0},
    }


def test_every_dev_thread_parses_and_matches_official_thread_schema():
    files = all_thread_files()
    assert len(files) == 100
    for f in files:
        raw = json.loads(f.read_text(encoding="utf-8"))
        assert not list(THREAD_SCHEMA.iter_errors(raw)), f.name
        Thread.model_validate(raw)


@pytest.mark.parametrize("mutate", [
    lambda t: t.update(extra="x"),
    lambda t: t["messages"][0].update(extra="x"),
    lambda t: t["messages"][0].update(sender="bot"),
    lambda t: t["messages"][0].update(channel="email"),
    lambda t: t.update(messages=[]),
    lambda t: t.pop("now"),
    lambda t: t["messages"][0].update(text="x" * 5000),
])
def test_invalid_threads_are_rejected(mutate):
    raw = json.loads((REPO / "dev/labelled/threads/D001.json").read_text())
    mutate(raw)
    with pytest.raises(ValidationError):
        Thread.model_validate(raw)


def test_ticket_model_and_official_schema_agree_on_valid_ticket():
    t = _valid_ticket()
    assert ticket_schema_errors(t) == []
    assert Ticket.model_validate(t).model_dump(mode="json") == t


@pytest.mark.parametrize("mutate", [
    lambda t: t.update(confidence=0.9),  # additionalProperties: false at the root
    lambda t: t["booking"].update(note="x"),  # ... and in nested objects
    lambda t: t.update(intent="refund"),
    lambda t: t["requested_slot"].update(date="16-01-2027"),
    lambda t: t["usage"].update(llm_calls=-1),
    lambda t: t.pop("needs_human"),
])
def test_ticket_model_rejects_what_the_official_schema_rejects(mutate):
    t = _valid_ticket()
    mutate(t)
    assert ticket_schema_errors(t), "official schema should reject this"
    with pytest.raises(ValidationError):
        Ticket.model_validate(t)
