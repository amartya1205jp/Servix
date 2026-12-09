"""Servix agent HTTP service.

Endpoints:
* ``GET  /health``  — liveness; touches neither the tool server nor any LLM provider.
* ``POST /process`` — one thread in, one ticket out (exactly the official schema).
* ``GET  /metrics`` — process-local runtime metrics (no identifiers, no secrets).

Status codes for /process:
* 200 — a schema-valid ticket. ``booking.ticket_id`` is non-null only when create_ticket was confirmed.
* 409 — the same thread_id is already being processed (bounded lock wait expired). No ticket claimed.
* 413 — body too large (enforced on the bytes actually received, chunked uploads included).
* 422 — invalid thread. No ticket.
* 503 — admission refused (capacity and bounded queue full). No ticket. ``Retry-After`` is set.
Cockpit endpoints (``/api/*``, Step 4) get their own public rate limits; /process does not.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .asgi import BodySizeLimit
from .config import Settings, get_settings
from .demo.api import router as demo_router
from .demo.workspace import WorkspaceStore
from .deadline import Deadline
from .llm.adapters import Adapter, GeminiAdapter, GroqAdapter
from .llm.router import ModelRouter
from .logging_utils import configure_logging, log_event
from .models.thread import Thread
from .pipeline.orchestrator import ServiceContext, process_thread
from .runtime import AdmissionController, KeyedLocks, Metrics, Overloaded, ThreadBusy
from .schema_check import ticket_validator
from .tools.client import MockToolsClient

log = logging.getLogger("servix.api")


def build_tools(settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> tuple[httpx.AsyncClient, MockToolsClient]:
    http = httpx.AsyncClient(base_url=settings.mock_tools_url, transport=transport, follow_redirects=False,
                             limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
                             headers={"User-Agent": "servix-agent"})
    tools = MockToolsClient(http, lookup_policy=settings.lookup_policy,
                            availability_policy=settings.availability_policy, ticket_policy=settings.ticket_policy)
    return http, tools


def build_router(settings: Settings, http: httpx.AsyncClient) -> Optional[ModelRouter]:
    adapters: dict[str, Adapter] = {}
    if settings.gemini_api_key:
        adapters["gemini"] = GeminiAdapter(http, settings.gemini_api_key)
    if settings.groq_api_key:
        adapters["groq"] = GroqAdapter(http, settings.groq_api_key)
    if not adapters:
        return None
    return ModelRouter(adapters, {"gemini": settings.gemini_models, "groq": settings.groq_models},
                       settings.provider_order,
                       concurrency={"gemini": settings.gemini_concurrency, "groq": settings.groq_concurrency},
                       attempt_timeout_s=settings.llm_attempt_timeout_s, min_attempt_s=settings.llm_min_attempt_s,
                       provider_wait_s=settings.provider_wait_s, breaker_threshold=settings.breaker_threshold,
                       breaker_base_s=settings.breaker_base_s, breaker_max_s=settings.breaker_max_s)


def create_app(settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None,
               router: Optional[ModelRouter] = None, use_env_router: bool = True):
    """App factory. Tests inject ``transport`` (in-process mock tools) and/or a ``router`` with fake
    adapters; ``use_env_router=False`` disables provider calls entirely."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        s = settings or get_settings()
        ticket_validator()  # fail fast if the official schema is missing
        tools_http, tools = build_tools(s, transport)
        llm_http = httpx.AsyncClient(limits=httpx.Limits(max_connections=16, max_keepalive_connections=8),
                                     follow_redirects=False, headers={"User-Agent": "servix-agent"})
        r = router if router is not None else (build_router(s, llm_http) if use_env_router else None)
        metrics = Metrics()
        app.state.ctx = ServiceContext(settings=s, tools=tools, router=r, locks=KeyedLocks(), metrics=metrics)
        app.state.admission = AdmissionController(s.max_concurrent_threads, s.max_queued_threads, s.queue_wait_s, metrics)
        app.state.workspaces = WorkspaceStore()
        log_event(log, "startup", llm_router=bool(r and r.enabled),
                  models=[f"{m.spec.provider}/{m.spec.model}" for m in (r.models if r else [])],
                  request_deadline_s=s.request_deadline_s, ticket_reserve_s=s.ticket_reserve_s,
                  max_concurrent=s.max_concurrent_threads, max_queued=s.max_queued_threads)
        try:
            yield
        finally:
            await tools_http.aclose()
            await llm_http.aclose()

    app = FastAPI(title="Servix Agent", version="0.2.0", lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url=None)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Invalid input is the caller's error: 422, no ticket, and no echo of the submitted values.
        issues = [{"loc": [str(p) for p in e.get("loc", ())], "type": e.get("type", "invalid")}
                  for e in exc.errors()[:20]]
        err = "invalid_request" if request.url.path.startswith("/api/") else "invalid_thread"
        return JSONResponse({"error": err, "issues": issues}, status_code=422)

    @app.exception_handler(Exception)
    async def internal_error(_: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled_error", exc_info=exc, extra={"fields": {"event": "unhandled_error"}})
        return JSONResponse({"error": "internal_error"}, status_code=500)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        body = exc.detail if isinstance(exc.detail, dict) else {"error": "error", "message": str(exc.detail)}
        return JSONResponse(body, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    app.include_router(demo_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics")
    async def metrics(request: Request) -> dict:
        ctx: ServiceContext = request.app.state.ctx
        adm: AdmissionController = request.app.state.admission
        m = ctx.metrics
        return {"active_requests": adm.active, "queue_depth": adm.waiting, "max_active": adm.max_active,
                "max_queue": adm.max_waiting, "peak_active": m.peak_active, "peak_queue": m.peak_waiting,
                "counters": dict(m.counters), "llm": ctx.router.snapshot() if ctx.router else None}

    @app.post("/process")
    async def process(thread: Thread, request: Request) -> JSONResponse:
        ctx: ServiceContext = request.app.state.ctx
        s = ctx.settings
        deadline = Deadline.after(s.request_deadline_s)  # starts at arrival: queue wait is included
        try:
            async with request.app.state.admission.admit(deadline, min_processing_s=s.ticket_reserve_s + 5):
                result = await process_thread(thread, ctx, deadline)
        except Overloaded as exc:
            log_event(log, "admission_refused", thread_id=thread.thread_id, reason=exc.reason)
            return JSONResponse({"error": "overloaded", "reason": exc.reason}, status_code=503,
                                headers={"Retry-After": "5"})
        except ThreadBusy:
            ctx.metrics.inc("rejected_thread_busy")
            return JSONResponse({"error": "thread_in_progress"}, status_code=409, headers={"Retry-After": "5"})
        t, tr = result.ticket, result.trace
        ctx.metrics.inc("processed")
        log_event(log, "thread_processed", thread_id=t.thread_id, mode=tr.mode, llm_model=tr.llm_model,
                  latency_ms=tr.latency_ms, http_requests=tr.http_requests, intent=t.intent,
                  booking_status=t.booking.status, ticket_created=t.booking.ticket_id is not None,
                  ticket_replayed=tr.ticket_replayed, escalation=t.escalation.reason, injection=t.injection_detected,
                  needs_human=t.needs_human, needs_human_reasons=tr.needs_human_reasons, errors=tr.errors,
                  llm_calls=t.usage.llm_calls, prompt_tokens=t.usage.prompt_tokens,
                  completion_tokens=t.usage.completion_tokens,
                  llm_attempts=[f"{a['model']}:{a['outcome']}" for a in tr.llm_attempts], llm_skipped=tr.llm_skipped)
        return JSONResponse(t.model_dump(mode="json"))

    # Pure ASGI middleware: counts bytes actually received, so chunked bodies are bounded too.
    app.add_middleware(BodySizeLimit, max_bytes=settings.max_body_bytes if settings else 1_000_000)
    return app


app = create_app()
