"""End-to-end processing of one validated thread.

Budget layout (one absolute deadline, created when the request ARRIVES, so queue wait counts):

    arrival ─ queue wait ─┬─ identity lookups ───────────┐            │
                          └─ LLM routing (<= llm_dl) ─────┴─ reg lookup? ─ availability ─│─ create_ticket ─│
                                                   llm_dl = pre_ticket - availability_reserve
                                                                              pre_ticket = deadline - ticket_reserve

Phone lookups and the LLM call run concurrently (the LLM needs no registry data; vehicle choice is
resolved deterministically afterwards). Nothing before create_ticket can consume the ticket reserve.

Error classes:
* invalid input never reaches this module (HTTP 422, no ticket);
* recoverable provider/tool failures degrade the decision (rules engine, selective needs_human) but
  the thread's one create_ticket still happens whenever the tool server is reachable;
* unexpected internal errors fall back to the most conservative decision; the ticket is still created.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Optional

from ..config import Settings
from ..deadline import Deadline
from ..llm.prompt import build_request
from ..llm.router import ModelRouter, RouteOutcome
from ..models.thread import Thread
from ..models.ticket import Ticket
from ..models.trace import Trace
from ..normalize import normalize_reg
from ..runtime import KeyedLocks, Metrics
from ..schema_check import ticket_schema_errors
from ..tools.client import MockToolsClient
from . import rules
from .booking import BookingOutcome, TicketDraft, book_and_create
from .identity import IdentityResult, lookup_regs, resolve_identity
from .preprocess import prepare
from .understanding import Decision, decide_rules_only, decide_with_llm, most_conservative

log = logging.getLogger("servix.pipeline")


@dataclass
class ServiceContext:
    settings: Settings
    tools: MockToolsClient
    router: Optional[ModelRouter]
    locks: KeyedLocks
    metrics: Metrics


@dataclass
class ProcessResult:
    ticket: Ticket
    trace: Trace


async def process_thread(thread: Thread, ctx: ServiceContext, deadline: Deadline) -> ProcessResult:
    """``deadline`` must already include any queue wait. Raises ``ThreadBusy`` if the same thread is
    in flight longer than the bounded lock wait (no ticket is claimed in that case)."""
    s = ctx.settings
    started = time.perf_counter()
    pre_ticket = deadline.reserve(s.ticket_reserve_s)
    llm_deadline = pre_ticket.reserve(s.availability_reserve_s)
    trace = Trace(thread_id=thread.thread_id)

    async with ctx.locks.hold(thread.thread_id, timeout_s=min(s.lock_wait_s, pre_ticket.remaining())):
        prepared = prepare(thread, s)
        assessment = rules.assess(prepared)

        identity_task = asyncio.create_task(_identity(prepared, ctx, pre_ticket, trace))
        route: Optional[RouteOutcome] = None
        if ctx.router is not None and ctx.router.enabled and s.llm_max_attempts_per_thread > 0:
            try:
                route = await ctx.router.route(build_request(prepared), llm_deadline, s.llm_max_attempts_per_thread)
            except Exception:  # pragma: no cover - defensive: routing bugs must not block the ticket
                log.exception("llm_route_unexpected_error")
                trace.errors.append("llm_internal_error")
        identity = await identity_task
        _record_llm(route, trace, ctx.metrics)

        try:
            if route is not None and route.result is not None:
                trace.mode = "llm"
                x = route.result.data
                if identity.customer is None:  # unknown number: try plates the model read (incl. spoken)
                    regs = [r for r in [normalize_reg(x["vehicle"]["reg"])] if r] + list(prepared.reg_mentions)
                    await lookup_regs(regs, ctx.tools, pre_ticket, trace, identity)
                decision = decide_with_llm(prepared, identity, x, assessment, trace)
            else:
                trace.mode = "rules_fallback"
                ctx.metrics.inc("fallback_rules")
                decision = decide_rules_only(prepared, identity, assessment, trace)
        except Exception:  # pragma: no cover - defensive
            log.exception("understanding_unexpected_error")
            trace.errors.append("understanding_internal_error")
            decision = most_conservative(identity)
        trace.identity_method = identity.method
        for r in decision.reasons:
            trace.add_reason(r)

        draft = TicketDraft(thread_id=thread.thread_id, customer_id=decision.customer_id, intent=decision.intent,
                            summary=_summary(decision, trace), escalate=decision.escalation_reason != "none")
        outcome = await book_and_create(decision.plan, draft, tools=ctx.tools, calendar=prepared.calendar,
                                        slot_deadline=pre_ticket, ticket_deadline=deadline, trace=trace)
        for r in outcome.needs_human_reasons:
            trace.add_reason(r)
        ctx.metrics.inc("tickets_confirmed" if outcome.ticket_id else "tickets_unconfirmed")

        ticket = _assemble(thread.thread_id, decision, outcome, trace, route)
        trace.latency_ms = round((time.perf_counter() - started) * 1000)
        return ProcessResult(ticket=ticket, trace=trace)


async def _identity(prepared, ctx: ServiceContext, deadline: Deadline, trace: Trace) -> IdentityResult:
    try:
        return await resolve_identity(prepared, ctx.tools, deadline, trace)
    except Exception:  # pragma: no cover - defensive; tool errors are handled inside
        log.exception("identity_unexpected_error")
        trace.errors.append("identity_internal_error")
        return IdentityResult(lookup_failed=True)


def _record_llm(route: Optional[RouteOutcome], trace: Trace, m: Metrics) -> None:
    if route is None:
        return
    trace.llm_skipped = list(route.skipped)
    trace.llm_attempts = [{"provider": a.provider, "model": a.model, "outcome": a.outcome, "status": a.status,
                           "latency_ms": a.latency_ms, "prompt_tokens": a.prompt_tokens,
                           "completion_tokens": a.completion_tokens} for a in route.attempts]
    m.inc("llm_calls", route.calls)
    m.inc("llm_prompt_tokens", route.prompt_tokens)
    m.inc("llm_completion_tokens", route.completion_tokens)
    for a in route.attempts:
        m.inc(f"llm_outcome.{a.outcome}")
    if route.result is not None:
        trace.llm_provider, trace.llm_model = route.result.provider, route.result.model
        m.inc(f"llm_success.{route.result.provider}")
    elif route.calls or route.skipped:
        m.inc("llm_exhausted")


def _summary(d: Decision, trace: Trace) -> str:
    """Built only from validated enums and ids: no free customer text reaches the ticket system,
    so an injected instruction cannot travel onward to staff tools."""
    slot = d.plan.slot_request
    slot_txt = f"{slot.day.isoformat()} {slot.window}" if slot else ("unclear" if d.plan.slot_unclear else "none")
    flags = [f for f, on in (("injection", d.injection_detected), ("lead", d.lead_interest != "none")) if on]
    return (f"[servix:{trace.mode}] intent={d.intent} issue={d.issue_category} urgency={d.urgency} "
            f"mood={d.mood} escalation={d.escalation_reason} requested_slot={slot_txt}"
            + (f" flags={','.join(flags)}" if flags else ""))


def _assemble(thread_id: str, d: Decision, o: BookingOutcome, trace: Trace, route: Optional[RouteOutcome]) -> Ticket:
    escalate = d.escalation_reason != "none"
    ticket = Ticket.model_validate({
        "thread_id": thread_id,
        "customer_id": d.customer_id,
        "intent": d.intent,
        "vehicle": {"model": d.vehicle_model, "reg_number": d.vehicle_reg},
        "issue_category": d.issue_category,
        "urgency": "high" if escalate else d.urgency,
        "mood": d.mood,
        "requested_slot": o.requested_slot,
        "booking": {"status": o.status, "slot_id": o.slot_id, "ticket_id": o.ticket_id},
        "escalation": {"escalate": escalate, "reason": d.escalation_reason},
        "sales_lead": {"is_lead": d.lead_interest != "none", "interest": d.lead_interest,
                       "evidence": list(d.lead_evidence)},
        "injection_detected": d.injection_detected,
        # Selective: only genuine ambiguity / degraded processing. Escalation never adds a reason.
        "needs_human": bool(trace.needs_human_reasons),
        # Honest accounting: every provider call made for this thread, including failed ones;
        # tokens exactly as the providers reported them.
        "usage": {"llm_calls": route.calls if route else 0,
                  "prompt_tokens": route.prompt_tokens if route else 0,
                  "completion_tokens": route.completion_tokens if route else 0},
    })
    errors = ticket_schema_errors(ticket.model_dump(mode="json"))
    if errors:  # a code bug, never customer-caused
        raise RuntimeError(f"ticket violates official schema: {errors}")
    return ticket
