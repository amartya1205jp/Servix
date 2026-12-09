"""Provider adapters behind one interface: ``await adapter.generate(spec, request) -> LLMResult``.

Gemini and Groq differ in endpoint, auth header, structured-output parameters, usage fields and
error formats, so each adapter owns its request building, response parsing and error
classification. Neither adapter retries; the router decides what happens after a failure.
API keys are sent only in headers (never in URLs, which tend to end up in logs).
"""
from __future__ import annotations

import json
import time
from typing import Any, Optional, Protocol

import httpx
from pydantic import ValidationError

from .catalog import ModelSpec
from .extraction import Extraction
from .ratelimit import duration_in_message, parse_duration, seconds_until_pacific_midnight
from .types import FailureKind, LLMFailure, LLMRequest, LLMResult, RateLimitInfo

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
GROQ_BASE = "https://api.groq.com/openai/v1"


class Adapter(Protocol):
    provider: str

    async def generate(self, spec: ModelSpec, req: LLMRequest, timeout_s: float) -> LLMResult: ...


def _validated(text: str, provider: str, model: str, usage: tuple[int, int]) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        raise LLMFailure(FailureKind.INVALID_OUTPUT, detail="response is not JSON", prompt_tokens=usage[0],
                         completion_tokens=usage[1])
    try:
        return Extraction.model_validate(data).model_dump()
    except ValidationError as exc:
        raise LLMFailure(FailureKind.INVALID_OUTPUT, detail=f"schema violation ({exc.error_count()} errors)",
                         prompt_tokens=usage[0], completion_tokens=usage[1])


def _transport_failure(exc: Exception) -> LLMFailure:
    return LLMFailure(FailureKind.TRANSIENT, detail=type(exc).__name__)


# ============================================================================ Gemini
class GeminiAdapter:
    provider = "gemini"

    def __init__(self, http: httpx.AsyncClient, api_key: str, base_url: str = GEMINI_BASE) -> None:
        self._http, self._key, self._base = http, api_key, base_url.rstrip("/")

    def build_body(self, spec: ModelSpec, req: LLMRequest) -> dict[str, Any]:
        gen: dict[str, Any] = {"responseMimeType": "application/json", "responseJsonSchema": req.schema,
                               "maxOutputTokens": req.max_output_tokens}
        if spec.thinking_level:
            gen["thinkingConfig"] = {"thinkingLevel": spec.thinking_level}
        if spec.temperature is not None:
            gen["temperature"] = spec.temperature
        return {"systemInstruction": {"parts": [{"text": req.system}]},
                "contents": [{"role": "user", "parts": [{"text": req.user}]}],
                "generationConfig": gen}

    async def generate(self, spec: ModelSpec, req: LLMRequest, timeout_s: float) -> LLMResult:
        t0 = time.perf_counter()
        try:
            resp = await self._http.post(f"{self._base}/models/{spec.model}:generateContent",
                                         json=self.build_body(spec, req),
                                         headers={"x-goog-api-key": self._key}, timeout=timeout_s)
        except httpx.HTTPError as exc:
            raise _transport_failure(exc)
        latency = round((time.perf_counter() - t0) * 1000)
        if resp.status_code != 200:
            raise classify_gemini(resp)
        try:
            body = resp.json()
        except ValueError:
            raise LLMFailure(FailureKind.INVALID_OUTPUT, status=200, detail="body is not JSON")
        um = body.get("usageMetadata") or {}
        prompt = int(um.get("promptTokenCount") or 0)
        # Thinking tokens are billed as output, so they are counted as completion tokens.
        completion = int(um.get("candidatesTokenCount") or 0) + int(um.get("thoughtsTokenCount") or 0)
        cands = body.get("candidates") or []
        if not cands:
            reason = (body.get("promptFeedback") or {}).get("blockReason", "no candidates")
            raise LLMFailure(FailureKind.INVALID_OUTPUT, status=200, detail=str(reason),
                             prompt_tokens=prompt, completion_tokens=completion)
        cand = cands[0]
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if cand.get("finishReason") not in (None, "STOP"):
            raise LLMFailure(FailureKind.INVALID_OUTPUT, status=200, detail=f"finishReason={cand.get('finishReason')}",
                             prompt_tokens=prompt, completion_tokens=completion)
        data = _validated(text, self.provider, spec.model, (prompt, completion))
        return LLMResult(self.provider, spec.model, data, prompt, completion, latency)


def classify_gemini(resp: httpx.Response) -> LLMFailure:
    """Handles both documented error shapes:
    * legacy google.rpc: {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message", "details": [...]}}
    * current: {"error": {"code": "rate_limit_exceeded" | "quota_exceeded" | ..., "message"}}
    """
    status = resp.status_code
    try:
        err = resp.json().get("error", {})
    except (ValueError, AttributeError):
        err = {}
    code = str(err.get("code", "")).lower()
    rpc_status = str(err.get("status", "")).upper()
    msg = str(err.get("message", ""))
    details = err.get("details") or []
    blob = json.dumps(details).lower() + " " + msg.lower()
    retry = parse_duration(resp.headers.get("retry-after"))
    for d in details:
        if isinstance(d, dict) and "retryDelay" in d:
            retry = parse_duration(d.get("retryDelay")) or retry

    if status == 401 or code == "authentication" or rpc_status == "UNAUTHENTICATED" or "api key not valid" in blob \
            or "api_key_invalid" in blob or "reported as leaked" in blob:
        return LLMFailure(FailureKind.AUTH, scope="provider", status=status, detail=code or rpc_status)
    if status == 403 or code == "permission_denied" or rpc_status == "PERMISSION_DENIED":
        return LLMFailure(FailureKind.PERMISSION, scope="provider", status=status, detail=code or rpc_status)
    if status == 404 or code in ("not_found", "model_not_found") or rpc_status == "NOT_FOUND":
        return LLMFailure(FailureKind.MODEL_UNAVAILABLE, status=status, detail=code or rpc_status)
    if status == 429 or code in ("rate_limit_exceeded", "quota_exceeded", "too_many_requests") \
            or rpc_status == "RESOURCE_EXHAUSTED":
        if "limit: 0" in blob or "not available on the free tier" in blob:
            return LLMFailure(FailureKind.MODEL_UNAVAILABLE, status=status, detail="no free-tier quota")
        # Gemini free-tier quotas are normally per project AND per model ("...PerProjectPerModel..."):
        # another model still has quota. A violated quota without "PerModel" covers the whole project.
        quota_ids = [str(v.get("quotaId", "")).lower() for d in details if isinstance(d, dict)
                     for v in (d.get("violations") or []) if isinstance(v, dict)]
        scope = "provider" if quota_ids and not any("permodel" in q for q in quota_ids) else "model"
        if code == "quota_exceeded" or "perday" in blob or "per day" in blob or "daily" in blob:
            # Prefer the provider's own RetryInfo; fall back to the documented midnight-Pacific reset.
            return LLMFailure(FailureKind.QUOTA_DAILY, scope=scope, status=status, detail="daily quota",
                              retry_after_s=retry or seconds_until_pacific_midnight())
        kind = FailureKind.RATE_TPM if ("token" in blob and "perminute" in blob.replace(" ", "")) else FailureKind.RATE_RPM
        return LLMFailure(kind, scope=scope, status=status, retry_after_s=retry or 60.0, detail=code or rpc_status)
    if status == 400 or code in ("invalid_request", "failed_precondition") or rpc_status == "INVALID_ARGUMENT":
        return LLMFailure(FailureKind.BAD_REQUEST, status=status, detail=code or rpc_status)
    if status == 402 or code == "payment_required":
        return LLMFailure(FailureKind.PERMISSION, scope="provider", status=status, detail="payment_required")
    return LLMFailure(FailureKind.TRANSIENT, status=status, retry_after_s=retry, detail=code or rpc_status or "server")


# ============================================================================ Groq (OpenAI-compatible)
class GroqAdapter:
    provider = "groq"

    def __init__(self, http: httpx.AsyncClient, api_key: str, base_url: str = GROQ_BASE) -> None:
        self._http, self._key, self._base = http, api_key, base_url.rstrip("/")

    def build_body(self, spec: ModelSpec, req: LLMRequest) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": spec.model,
            "messages": [{"role": "system", "content": req.system}, {"role": "user", "content": req.user}],
            "temperature": 0,
            "max_completion_tokens": req.max_output_tokens,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": req.schema_name, "strict": spec.strict_json, "schema": req.schema}},
        }
        if spec.reasoning_effort:
            body["reasoning_effort"] = spec.reasoning_effort
        if spec.include_reasoning is not None:
            body["include_reasoning"] = spec.include_reasoning
        return body

    async def generate(self, spec: ModelSpec, req: LLMRequest, timeout_s: float) -> LLMResult:
        t0 = time.perf_counter()
        try:
            resp = await self._http.post(f"{self._base}/chat/completions", json=self.build_body(spec, req),
                                         headers={"Authorization": f"Bearer {self._key}"}, timeout=timeout_s)
        except httpx.HTTPError as exc:
            raise _transport_failure(exc)
        latency = round((time.perf_counter() - t0) * 1000)
        rate = groq_rate_info(resp)
        if resp.status_code != 200:
            f = classify_groq(resp, rate)
            raise f
        try:
            body = resp.json()
        except ValueError:
            raise LLMFailure(FailureKind.INVALID_OUTPUT, status=200, detail="body is not JSON")
        usage = body.get("usage") or {}
        prompt = int(usage.get("prompt_tokens") or 0)
        completion = int(usage.get("completion_tokens") or 0)  # includes reasoning tokens (OpenAI semantics)
        choices = body.get("choices") or []
        if not choices:
            raise LLMFailure(FailureKind.INVALID_OUTPUT, status=200, detail="no choices",
                             prompt_tokens=prompt, completion_tokens=completion)
        ch = choices[0]
        if ch.get("finish_reason") not in (None, "stop"):
            raise LLMFailure(FailureKind.INVALID_OUTPUT, status=200, detail=f"finish_reason={ch.get('finish_reason')}",
                             prompt_tokens=prompt, completion_tokens=completion)
        text = (ch.get("message") or {}).get("content") or ""
        data = _validated(text, self.provider, spec.model, (prompt, completion))
        return LLMResult(self.provider, spec.model, data, prompt, completion, latency, rate)


def groq_rate_info(resp: httpx.Response) -> RateLimitInfo:
    h = resp.headers

    def _int(name: str) -> Optional[int]:
        try:
            return int(float(h[name])) if name in h else None
        except ValueError:
            return None

    return RateLimitInfo(remaining_requests=_int("x-ratelimit-remaining-requests"),
                         remaining_tokens=_int("x-ratelimit-remaining-tokens"),
                         reset_requests_s=parse_duration(h.get("x-ratelimit-reset-requests")),
                         reset_tokens_s=parse_duration(h.get("x-ratelimit-reset-tokens")))


def classify_groq(resp: httpx.Response, rate: Optional[RateLimitInfo] = None) -> LLMFailure:
    status = resp.status_code
    try:
        err = resp.json().get("error", {}) or {}
    except (ValueError, AttributeError):
        err = {}
    msg = str(err.get("message", ""))
    low = msg.lower()
    etype = str(err.get("type", "")).lower()
    code = str(err.get("code", "")).lower()
    retry = parse_duration(resp.headers.get("retry-after")) or duration_in_message(msg)
    rate = rate or RateLimitInfo()

    if status == 401 or code == "invalid_api_key":
        return LLMFailure(FailureKind.AUTH, scope="provider", status=status, detail=code or "unauthorized")
    if status == 403:
        scope = "model" if "model" in low else "provider"
        kind = FailureKind.MODEL_UNAVAILABLE if scope == "model" else FailureKind.PERMISSION
        return LLMFailure(kind, scope=scope, status=status, detail=code or "forbidden")
    if status == 404 or code in ("model_not_found", "model_decommissioned") or "decommissioned" in low:
        return LLMFailure(FailureKind.MODEL_UNAVAILABLE, status=status, detail=code or "not_found")
    if status == 413:
        return LLMFailure(FailureKind.REQUEST_TOO_LARGE, status=status, detail="request too large")
    if status == 429:
        if "(tpd)" in low or "tokens per day" in low or "(rpd)" in low or "requests per day" in low \
                or rate.remaining_requests == 0:
            reset = rate.reset_requests_s if rate.remaining_requests == 0 else None
            return LLMFailure(FailureKind.QUOTA_DAILY, status=status, detail="daily limit",
                              retry_after_s=retry or reset or 1800.0)
        if "(tpm)" in low or "tokens per minute" in low or etype == "tokens" or rate.remaining_tokens == 0:
            return LLMFailure(FailureKind.RATE_TPM, status=status, detail="tokens per minute",
                              retry_after_s=retry or rate.reset_tokens_s or 30.0)
        return LLMFailure(FailureKind.RATE_RPM, status=status, detail="requests per minute",
                          retry_after_s=retry or 10.0)
    if status in (400, 422):
        if code == "json_validate_failed" or "does not match the expected schema" in low \
                or "failed to generate json" in low:
            return LLMFailure(FailureKind.INVALID_OUTPUT, status=status, detail=code or "json_validate_failed")
        return LLMFailure(FailureKind.BAD_REQUEST, status=status, detail=code or etype or "bad_request")
    if status == 498:
        return LLMFailure(FailureKind.PROVIDER_LIMIT, scope="provider", status=status, detail="capacity",
                          retry_after_s=retry or 30.0)
    return LLMFailure(FailureKind.TRANSIENT, status=status, retry_after_s=retry, detail=code or "server")
