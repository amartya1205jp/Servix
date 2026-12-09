"""Typed client for the dealership tool server.

Security properties:
* Exactly three operations exist (customer lookup, slot availability, create ticket). There is no
  generic ``request(path)`` method, and ``_send`` refuses any (method, path) outside the allowlist,
  so nothing in the agent can reach ``/admin/*`` or any other URL.
* Every argument is validated locally before a request is made.
* The base URL comes only from configuration.

Reliability properties:
* HTTP 5xx, 429, timeouts and transport errors are retried with full-jitter exponential backoff.
* 400/404/409 are never retried; they are mapped to return values or specific exceptions.
* Every attempt's timeout is clipped to the shared request ``Deadline``; the loop stops early rather
  than overrun it.
* ``create_ticket`` sends the same caller-supplied ``Idempotency-Key`` on every attempt.
"""
from __future__ import annotations

import asyncio
import random
import re
import time
from datetime import date
from typing import Any, Awaitable, Callable, Optional

import httpx
from pydantic import ValidationError

from ..config import RetryPolicy
from ..deadline import Deadline
from ..models.ticket import Intent
from ..models.tools import CreatedTicket, Customer, SlotCheck
from ..models.trace import ToolAttempt, Trace
from ..normalize import normalize_phone, normalize_reg
from .errors import InvalidToolArgument, SlotFull, ToolRejected, ToolUnavailable, UnknownSlot

OP_LOOKUP = "customer_lookup"
OP_SLOTS = "slot_availability"
OP_TICKET = "create_ticket"

_ALLOWED: dict[str, tuple[str, str]] = {
    OP_LOOKUP: ("GET", "/customer_lookup"),
    OP_SLOTS: ("GET", "/slot_availability"),
    OP_TICKET: ("POST", "/create_ticket"),
}
_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
_WINDOWS = frozenset({"morning", "afternoon", "evening"})
_INTENTS = frozenset(Intent.__args__)  # type: ignore[attr-defined]
_CUSTOMER_ID = re.compile(r"^C\d{3,8}$")
_SLOT_ID = re.compile(r"^S\d{4}[MAE]$")
_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9:._\-]{1,200}$")
_NAME = re.compile(r"^[^\W\d_][^\W\d_ .'\-]*(?:[ .'\-][^\W\d_]+)*$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
MAX_SUMMARY_CHARS = 500

Sleep = Callable[[float], Awaitable[None]]


class MockToolsClient:
    def __init__(self, http: httpx.AsyncClient, *, lookup_policy: RetryPolicy,
                 availability_policy: RetryPolicy, ticket_policy: RetryPolicy,
                 rng: Optional[random.Random] = None, sleep: Sleep = asyncio.sleep) -> None:
        self._http = http
        self._policies = {OP_LOOKUP: lookup_policy, OP_SLOTS: availability_policy, OP_TICKET: ticket_policy}
        self._rng = rng or random.Random()
        self._sleep = sleep

    # ------------------------------------------------------------------ customer_lookup
    async def lookup_by_phone(self, phone: str, *, deadline: Deadline, trace: Trace) -> Optional[Customer]:
        p = normalize_phone(phone)
        if p is None:
            raise InvalidToolArgument(OP_LOOKUP, "phone is not E.164")
        return await self._lookup_one({"phone": p}, deadline, trace)

    async def lookup_by_reg(self, reg_number: str, *, deadline: Deadline, trace: Trace) -> Optional[Customer]:
        r = normalize_reg(reg_number)
        if r is None:
            raise InvalidToolArgument(OP_LOOKUP, "registration number is not plausible")
        return await self._lookup_one({"reg_number": r}, deadline, trace)

    async def search_by_name(self, name: str, *, deadline: Deadline, trace: Trace) -> list[Customer]:
        n = " ".join(name.split())
        if not (2 <= len(n) <= 60) or not _NAME.match(n):
            raise InvalidToolArgument(OP_LOOKUP, "name must be 2-60 letters")
        resp = await self._send(OP_LOOKUP, params={"name": n}, deadline=deadline, trace=trace)
        if resp.status_code != 200:
            raise ToolRejected(OP_LOOKUP, f"HTTP {resp.status_code}")
        try:
            matches = resp.json().get("matches", [])
            return [Customer.model_validate(m) for m in matches][:5]
        except (ValueError, AttributeError, ValidationError) as exc:
            raise ToolRejected(OP_LOOKUP, "malformed response") from exc

    async def _lookup_one(self, params: dict[str, str], deadline: Deadline, trace: Trace) -> Optional[Customer]:
        resp = await self._send(OP_LOOKUP, params=params, deadline=deadline, trace=trace)
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise ToolRejected(OP_LOOKUP, f"HTTP {resp.status_code}")
        try:
            return Customer.model_validate(resp.json())
        except (ValueError, ValidationError) as exc:
            raise ToolRejected(OP_LOOKUP, "malformed response") from exc

    # ------------------------------------------------------------------ slot_availability
    async def check_slot(self, day: date, window: str, *, deadline: Deadline, trace: Trace) -> SlotCheck:
        if not isinstance(day, date):
            raise InvalidToolArgument(OP_SLOTS, "date must be a date")
        if window not in _WINDOWS:
            raise InvalidToolArgument(OP_SLOTS, "invalid window")
        iso = day.isoformat()
        resp = await self._send(OP_SLOTS, params={"date": iso, "window": window}, deadline=deadline, trace=trace)
        if resp.status_code == 404:
            reason = _json_field(resp, "reason")
            state = reason if reason in ("closed_sunday", "out_of_range") else "out_of_range"
            return SlotCheck(state=state, date=iso, window=window)
        if resp.status_code != 200:
            raise ToolRejected(OP_SLOTS, f"HTTP {resp.status_code}")
        try:
            body = resp.json()
            slot_id = body["slot_id"]
            available = bool(body["available"])
            remaining = int(body.get("remaining", 0))
        except (ValueError, KeyError, TypeError) as exc:
            raise ToolRejected(OP_SLOTS, "malformed response") from exc
        if not isinstance(slot_id, str) or not _SLOT_ID.match(slot_id):
            raise ToolRejected(OP_SLOTS, "unexpected slot id format")
        return SlotCheck(state="available" if available else "full", date=iso, window=window,
                         slot_id=slot_id, remaining=remaining)

    # ------------------------------------------------------------------ create_ticket
    async def create_ticket(self, *, thread_id: str, customer_id: Optional[str], intent: str,
                            slot_id: Optional[str], summary: str, escalate: bool,
                            idempotency_key: str, deadline: Deadline, trace: Trace) -> CreatedTicket:
        if not thread_id or len(thread_id) > 128:
            raise InvalidToolArgument(OP_TICKET, "thread_id length")
        if customer_id is not None and not _CUSTOMER_ID.match(customer_id):
            raise InvalidToolArgument(OP_TICKET, "customer_id format")
        if intent not in _INTENTS:
            raise InvalidToolArgument(OP_TICKET, "intent not in enum")
        if slot_id is not None and not _SLOT_ID.match(slot_id):
            raise InvalidToolArgument(OP_TICKET, "slot_id format")
        if not _IDEMPOTENCY_KEY.match(idempotency_key):
            raise InvalidToolArgument(OP_TICKET, "idempotency key format")
        body = {
            "thread_id": thread_id,
            "customer_id": customer_id,
            "intent": intent,
            "slot_id": slot_id,
            "summary": _CONTROL.sub(" ", summary)[:MAX_SUMMARY_CHARS],
            "escalate": bool(escalate),
        }
        resp = await self._send(OP_TICKET, json=body, headers={"Idempotency-Key": idempotency_key},
                                deadline=deadline, trace=trace)
        if resp.status_code == 409:
            raise SlotFull(OP_TICKET)
        if resp.status_code == 404:
            raise UnknownSlot(OP_TICKET)
        if resp.status_code != 200:
            raise ToolRejected(OP_TICKET, f"HTTP {resp.status_code}")
        try:
            j = resp.json()
            return CreatedTicket(ticket_id=str(j["ticket_id"]), slot_id=j.get("slot_id"),
                                 status=str(j.get("status", "")),
                                 idempotent_replay=bool(j.get("idempotent_replay", False)))
        except (ValueError, KeyError, TypeError) as exc:
            raise ToolRejected(OP_TICKET, "malformed response") from exc

    # ------------------------------------------------------------------ transport + retry
    async def _send(self, operation: str, *, deadline: Deadline, trace: Trace,
                    params: Optional[dict[str, str]] = None, json: Optional[dict[str, Any]] = None,
                    headers: Optional[dict[str, str]] = None) -> httpx.Response:
        if operation not in _ALLOWED:
            raise InvalidToolArgument(operation, "operation not allowlisted")
        method, path = _ALLOWED[operation]
        policy = self._policies[operation]
        attempt = 0
        last = "no_attempt"
        while attempt < policy.max_attempts:
            remaining = deadline.remaining()
            if remaining < policy.min_attempt_s:
                last = "deadline"
                break
            attempt += 1
            timeout = min(policy.attempt_timeout_s, remaining)
            t0 = time.perf_counter()
            retry_after: Optional[float] = None
            try:
                # httpx timeouts apply per phase (pool, connect, write, read); the outer
                # asyncio.timeout is the genuine total wall-clock bound for this attempt.
                async with asyncio.timeout(timeout):
                    resp = await self._http.request(method, path, params=params, json=json, headers=headers,
                                                    timeout=httpx.Timeout(timeout))
            except (httpx.TimeoutException, TimeoutError):
                _record(trace, operation, attempt, None, "timeout", t0)
                last = "timeout"
            except httpx.TransportError:
                _record(trace, operation, attempt, None, "transport_error", t0)
                last = "transport_error"
            else:
                code = resp.status_code
                if code not in _RETRYABLE_STATUS:
                    _record(trace, operation, attempt, code, _outcome(code), t0)
                    return resp
                _record(trace, operation, attempt, code, "retryable", t0)
                last = f"http_{code}"
                if code == 429:
                    retry_after = _retry_after_seconds(resp)
            if attempt >= policy.max_attempts:
                break
            delay = self._rng.uniform(0.0, min(policy.backoff_cap_s, policy.backoff_base_s * 2 ** (attempt - 1)))
            if retry_after is not None:
                delay = max(delay, retry_after)
            if delay + policy.min_attempt_s > deadline.remaining():
                last = "deadline"
                break
            await self._sleep(delay)
        raise ToolUnavailable(operation, f"{attempt} attempts, last={last}")


def _record(trace: Trace, operation: str, attempt: int, code: Optional[int], outcome: str, t0: float) -> None:
    trace.tool_attempts.append(ToolAttempt(operation=operation, attempt=attempt, status_code=code,
                                           outcome=outcome,
                                           latency_ms=round((time.perf_counter() - t0) * 1000)))


def _outcome(code: int) -> str:
    if 200 <= code < 300:
        return "ok"
    return {404: "not_found", 409: "conflict"}.get(code, "rejected")


def _retry_after_seconds(resp: httpx.Response) -> Optional[float]:
    raw = resp.headers.get("retry-after")
    try:
        return max(0.0, float(raw)) if raw is not None else None
    except ValueError:
        return None


def _json_field(resp: httpx.Response, key: str) -> Optional[str]:
    try:
        v = resp.json().get(key)
        return v if isinstance(v, str) else None
    except (ValueError, AttributeError):
        return None
