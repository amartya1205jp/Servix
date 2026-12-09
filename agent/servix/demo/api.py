"""Cockpit API (/api/*): the advisor's workspace.

* Every call carries ``X-Servix-Workspace`` (an opaque per-browser id) so visitors of the public
  demo never see each other's conversations. No sign-in by design.
* The workspace starts empty. The only way to add a conversation is to pick one of the sample
  conversations supplied with the Trackaroo starter kit (dev/labelled/threads and
  dev/unlabelled/threads, thread files only). They are labelled as assignment-provided samples and
  keep their original ids (D001...), so reading one here gives the same ticket as POST /process.
  Ground-truth labels are never loaded, so they cannot reach the browser.
* No manual entry, no file import, no channel connectors: there is no WhatsApp or SMS integration.
* Processing runs the REAL pipeline (the same code path as POST /process). The grading endpoint
  POST /process is untouched and not subject to these rate limits.
* Everything returned is masked server-side.
"""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
from collections import Counter
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from ..deadline import Deadline
from ..llm.prompt import PROMPT_VERSION
from ..pipeline.orchestrator import ServiceContext, process_thread
from ..runtime import Overloaded, ThreadBusy
from . import catalog
from .masking import mask_ticket
from .ratelimit import SlidingWindow, client_key
from .advice import appointment_advice
from .sales import KEPT, NOTICE as SALES_NOTICE, build_opportunity
from .views import build_evidence, now_iso, sanitized_trace
from .workspace import WORKSPACE_ID, Conversation, Workspace, WorkspaceStore

DEV_EVAL_PATH = Path(__file__).resolve().parent / "dev_eval.json"

router = APIRouter(prefix="/api")
_read_limit = SlidingWindow(limit=300, window_s=60)
_process_limit = SlidingWindow(limit=8, window_s=60)
_demo_slots = asyncio.Semaphore(2)  # hard cap on concurrent AI runs from the cockpit (protects the free quota)

SAMPLE_ID = re.compile(r"^D\d{3}$")
SAMPLE_NOTICE = ("Sample conversations supplied with the Trackaroo assignment starter kit. They are synthetic test "
                 "data, not live customer traffic. Phone numbers and registration plates are partly hidden.")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _channel_label(thread) -> str:
    channels = {m.channel for m in thread.messages}
    return "WhatsApp" if channels == {"whatsapp"} else "SMS" if channels == {"sms"} else "WhatsApp and SMS"


def _limited(request: Request) -> None:
    ok, retry = _read_limit.allow(client_key(request))
    if not ok:
        raise HTTPException(429, detail={"error": "rate_limited", "message": "Too many requests. Please wait a moment.",
                                         "retry_after_s": round(retry)})


def workspace(request: Request) -> Workspace:
    ws_id = request.headers.get("x-servix-workspace", "")
    if not WORKSPACE_ID.match(ws_id):
        raise HTTPException(400, detail={"error": "workspace_missing", "message": "Reload the page to start a workspace."})
    store: WorkspaceStore = request.app.state.workspaces
    return store.get(ws_id)


class ProcessBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thread_id: str = Field(min_length=1, max_length=64)


class HandoverBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["take", "release"]
    note: Optional[str] = Field(default=None, max_length=280)


class SalesStatusBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["new", "reviewed", "follow_up", "qualified", "not_qualified"]


HANDOVER_NOTICE = {
    "take": "Marked in this workspace only. Nobody was notified. This mark is kept until the Servix server restarts.",
    "release": "Returned to the queue in this workspace. Nobody was notified.",
}


def _summary(c: Conversation) -> dict:
    preview, last = catalog.preview_of(c.thread)
    return {"thread_id": c.id, "preview": preview, "last_message_at": last, "message_count": len(c.thread.messages),
            "has_voice_note": any(m.type == "voice_note_transcript" for m in c.thread.messages),
            "processed": c.record is not None, "ticket": c.record["ticket"] if c.record else None,
            "handover": c.handover if c.record else None, **c.meta}


def _record_view(c: Conversation) -> Optional[dict]:
    if not c.record:
        return None
    thread = _thread_view(c)
    # Cockpit-only metadata, derived from the stored record and the masked conversation. Never part of /process.
    return {**c.record, "handover": c.handover, "meta": c.meta,
            "advice": {"appointment": appointment_advice(c.record, thread)},
            "sales": build_opportunity(c.record, thread, c.sales)}


def _thread_view(c: Conversation) -> dict:
    return catalog.masked_view(c.thread, c.meta)


async def _process(c: Conversation, request: Request) -> Optional[JSONResponse]:
    """Run the real pipeline on a workspace conversation. Returns an error response or None."""
    ok, retry = _process_limit.allow(client_key(request))
    if not ok:
        return JSONResponse({"error": "rate_limited", "message": "Servix reads up to 8 conversations a minute in this "
                             "preview to protect the free AI quota. Please wait a minute.", "retry_after_s": round(retry)},
                            status_code=429, headers={"Retry-After": str(round(retry))})
    if _demo_slots.locked():
        return JSONResponse({"error": "busy", "message": "Servix is reading other conversations. Try again in a few seconds."},
                            status_code=429, headers={"Retry-After": "5"})
    ctx: ServiceContext = request.app.state.ctx
    s = ctx.settings
    async with _demo_slots:
        deadline = Deadline.after(s.request_deadline_s)
        try:
            async with request.app.state.admission.admit(deadline, min_processing_s=s.ticket_reserve_s + 5):
                result = await process_thread(c.thread, ctx, deadline)
        except Overloaded:
            return JSONResponse({"error": "overloaded", "message": "Servix is at capacity right now. The conversation "
                                 "is saved but not read yet. Please try again shortly."}, status_code=503,
                                headers={"Retry-After": "5"})
        except ThreadBusy:
            return JSONResponse({"error": "busy", "message": "This conversation is already being read."},
                                status_code=409, headers={"Retry-After": "5"})
    ticket = result.ticket.model_dump(mode="json")
    c.record = {"thread_id": c.id, "processed_at": now_iso(), "ticket": mask_ticket(ticket),
                "trace": sanitized_trace(result.trace),
                "evidence": build_evidence(ticket, result.trace, _thread_view(c))}
    return None


# ----------------------------------------------------------------------------- conversations
@router.get("/threads", dependencies=[Depends(_limited)])
async def list_threads(ws: Workspace = Depends(workspace)) -> dict:
    return {"items": [_summary(c) for c in ws.all()], "count": len(ws.all())}


@router.get("/threads/{thread_id}", dependencies=[Depends(_limited)])
async def get_thread(thread_id: str, ws: Workspace = Depends(workspace)) -> dict:
    c = ws.get(thread_id)
    if c is None:
        raise HTTPException(404, detail={"error": "not_found", "message": "Conversation not found in this workspace."})
    return {"thread": _thread_view(c), "record": _record_view(c)}


@router.delete("/threads/{thread_id}", dependencies=[Depends(_limited)])
async def delete_thread(thread_id: str, ws: Workspace = Depends(workspace)) -> dict:
    if not ws.remove(thread_id):
        raise HTTPException(404, detail={"error": "not_found", "message": "Conversation not found in this workspace."})
    return {"deleted": thread_id}


# ----------------------------------------------------------------------------- sample conversations
def _sample_or_404(sample_id: str):
    entry = catalog.get_thread(sample_id) if SAMPLE_ID.match(sample_id) else None
    if entry is None:
        raise HTTPException(404, detail={"error": "not_found", "message": "There is no sample conversation with this id."})
    return entry


@router.get("/samples", dependencies=[Depends(_limited)])
async def list_samples(ws: Workspace = Depends(workspace)) -> dict:
    items = []
    for sid, entry in catalog.load_catalog().items():
        t = entry.thread
        preview, last = catalog.preview_of(t)
        c = ws.get(sid)
        items.append({"id": sid, "channel_label": _channel_label(t), "message_count": len(t.messages),
                      "has_voice_note": any(m.type == "voice_note_transcript" for m in t.messages),
                      "has_forwarded": any(m.type == "forwarded" for m in t.messages),
                      "preview": preview, "last_message_at": last,
                      "in_workspace": c is not None, "processed": bool(c and c.record)})
    return {"items": items, "count": len(items), "notice": SAMPLE_NOTICE}


@router.get("/samples/{sample_id}", dependencies=[Depends(_limited)])
async def get_sample(sample_id: str) -> dict:
    entry = _sample_or_404(sample_id)
    return {"thread": catalog.masked_view(entry.thread, {"source": "sample", "channel_label": _channel_label(entry.thread)}),
            "notice": SAMPLE_NOTICE}


@router.post("/samples/{sample_id}", dependencies=[Depends(_limited)])
async def read_sample(sample_id: str, request: Request, ws: Workspace = Depends(workspace)):
    """Add a sample to this workspace and read it with the real pipeline. Already read: just return it."""
    entry = _sample_or_404(sample_id)
    c = ws.get(sample_id)
    if c is None:
        c = ws.add(Conversation(id=sample_id, thread=entry.thread,
                                meta={"source": "sample", "channel_label": _channel_label(entry.thread),
                                      "created_at": utc_now()}))
    body = lambda: {"conversation": _summary(c), "record": _record_view(c), "thread": _thread_view(c)}  # noqa: E731
    if c.record is not None:
        return body()
    err = await _process(c, request)
    if err is not None:  # saved, but not read: tell the user honestly
        payload = json.loads(err.body)
        return JSONResponse({**body(), "warning": payload["message"], "error": payload["error"]}, status_code=202)
    return body()


@router.post("/process")
async def process_demo(body: ProcessBody, request: Request, ws: Workspace = Depends(workspace)):
    c = ws.get(body.thread_id)
    if c is None:
        return JSONResponse({"error": "not_found", "message": "Conversation not found in this workspace."}, status_code=404)
    err = await _process(c, request)
    if err is not None:
        return err
    return {**_record_view(c), "thread": _thread_view(c)}


# ----------------------------------------------------------------------------- tickets
@router.get("/tickets", dependencies=[Depends(_limited)])
async def list_tickets(ws: Workspace = Depends(workspace)) -> dict:
    return {"items": [_record_view(c) for c in ws.all() if c.record]}


@router.get("/tickets/{thread_id}", dependencies=[Depends(_limited)])
async def get_ticket(thread_id: str, ws: Workspace = Depends(workspace)) -> dict:
    c = ws.get(thread_id)
    if c is None or c.record is None:
        raise HTTPException(404, detail={"error": "not_found", "message": "This conversation has not been read yet."})
    return {**_record_view(c), "thread": _thread_view(c)}


@router.post("/tickets/{thread_id}/handover", dependencies=[Depends(_limited)])
async def handover(thread_id: str, body: HandoverBody, ws: Workspace = Depends(workspace)) -> dict:
    c = ws.set_handover(thread_id, body.action == "take", body.note)
    if c is None:
        raise HTTPException(404, detail={"error": "not_found", "message": "Read the conversation before handing it over."})
    return {"thread_id": thread_id, "handover": c.handover, "notice": HANDOVER_NOTICE[body.action]}


@router.post("/sales/{thread_id}", dependencies=[Depends(_limited)])
async def set_sales_status(thread_id: str, body: SalesStatusBody, ws: Workspace = Depends(workspace)) -> dict:
    """Record an advisor's follow-up status for a sales opportunity. Workspace-only; nobody is notified."""
    c = ws.get(thread_id)
    if c is None or c.record is None:
        raise HTTPException(404, detail={"error": "not_found", "message": "Read the conversation first."})
    if not c.record["ticket"]["sales_lead"]["is_lead"]:
        raise HTTPException(409, detail={"error": "no_sales_opportunity",
                                         "message": "This conversation has no sales opportunity."})
    ws.set_sales_status(thread_id, body.status)
    view = _record_view(c)
    return {"thread_id": thread_id, "sales": view["sales"], "notice": f"{SALES_NOTICE[body.status]} {KEPT}"}


# ----------------------------------------------------------------------------- metrics
@router.get("/metrics", dependencies=[Depends(_limited)])
async def metrics(request: Request, ws: Workspace = Depends(workspace)) -> dict:
    ctx: ServiceContext = request.app.state.ctx
    adm = request.app.state.admission
    convs = ws.all()
    recs = [(c, c.record) for c in convs if c.record]
    tickets = [r["ticket"] for _, r in recs]

    def avg(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 1) if xs else None

    session = {
        "conversations": len(convs), "tickets": len(recs),
        "booked": sum(t["booking"]["status"] == "booked" for t in tickets),
        "awaiting_customer": sum(t["booking"]["status"] == "awaiting_customer" for t in tickets),
        "escalations": sum(t["escalation"]["escalate"] for t in tickets),
        "escalations_open": sum(r["ticket"]["escalation"]["escalate"] and c.handover["status"] != "with_human" for c, r in recs),
        "sales_opportunities": sum(t["sales_lead"]["is_lead"] for t in tickets),
        "needs_review": sum(t["needs_human"] for t in tickets),
        "injection_blocked": sum(t["injection_detected"] for t in tickets),
        "intents": dict(Counter(t["intent"] for t in tickets)),
        "avg_latency_ms": avg([r["trace"]["latency_ms"] for _, r in recs]),
        "avg_llm_calls": avg([r["ticket"]["usage"]["llm_calls"] for _, r in recs]),
        "avg_tokens": avg([r["ticket"]["usage"]["prompt_tokens"] + r["ticket"]["usage"]["completion_tokens"] for _, r in recs]),
        "fallback_to_rules": sum(r["trace"]["mode"] != "llm" for _, r in recs),
        "models": dict(Counter(r["trace"]["llm_model"] for _, r in recs if r["trace"]["llm_model"])),
        "sources": dict(Counter(c.meta.get("source") for c in convs)),
    }
    s = ctx.settings
    dev_eval = json.loads(DEV_EVAL_PATH.read_text(encoding="utf-8")) if DEV_EVAL_PATH.is_file() else None
    return {
        "generated_at": now_iso(), "session": session,
        "runtime": {"active_requests": adm.active, "queue_depth": adm.waiting, "max_active": adm.max_active,
                    "max_queue": adm.max_waiting, "counters": dict(ctx.metrics.counters),
                    "llm": ctx.router.snapshot() if ctx.router else None},
        "evaluation": dev_eval,
        "config": {"prompt_version": PROMPT_VERSION, "llm_enabled": bool(ctx.router and ctx.router.enabled),
                   "model_order": [f"{m.spec.provider}/{m.spec.model}" for m in (ctx.router.models if ctx.router else [])],
                   "max_llm_calls_per_conversation": s.llm_max_attempts_per_thread,
                   "request_deadline_s": s.request_deadline_s, "max_concurrent": s.max_concurrent_threads,
                   "max_queue": s.max_queued_threads},
    }
