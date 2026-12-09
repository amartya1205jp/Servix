"""Runtime validation of every outgoing ticket against the official schema/ticket.schema.json.

The Pydantic ``Ticket`` model mirrors the schema; this check makes the official file the final
authority so a drift between the two is caught before a response leaves the service.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

_HERE = Path(__file__).resolve()


def _candidates() -> list[Path]:
    env = os.getenv("TICKET_SCHEMA_PATH")
    paths = [Path(env)] if env else []
    # Docker: /srv/schema ; local checkout: <repo>/schema
    paths += [_HERE.parents[1] / "schema" / "ticket.schema.json", _HERE.parents[2] / "schema" / "ticket.schema.json"]
    return paths


@lru_cache(maxsize=1)
def ticket_validator() -> Draft202012Validator:
    for p in _candidates():
        if p.is_file():
            schema = json.loads(p.read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
            return Draft202012Validator(schema)
    raise RuntimeError("official ticket.schema.json not found (set TICKET_SCHEMA_PATH)")


def ticket_schema_errors(ticket: dict[str, Any]) -> list[str]:
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.validator}"
            for e in ticket_validator().iter_errors(ticket)]


@lru_cache(maxsize=1)
def thread_validator() -> Draft202012Validator:
    for p in _candidates():
        tp = p.with_name("thread.schema.json")
        if tp.is_file():
            schema = json.loads(tp.read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
            return Draft202012Validator(schema)
    raise RuntimeError("official thread.schema.json not found")


def thread_schema_errors(thread: dict[str, Any]) -> list[str]:
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message[:120]}"
            for e in thread_validator().iter_errors(thread)]
