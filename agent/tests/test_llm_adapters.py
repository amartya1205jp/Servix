"""Adapter request building, response parsing, token accounting and error classification."""
from __future__ import annotations

import json

import httpx
import pytest

from servix.llm.adapters import GeminiAdapter, GroqAdapter, classify_gemini, classify_groq, groq_rate_info
from servix.llm.catalog import spec_for
from servix.llm.extraction import EXTRACTION_SCHEMA, Extraction
from servix.llm.ratelimit import parse_duration, seconds_until_pacific_midnight
from servix.llm.types import FailureKind, LLMFailure, LLMRequest

from .fakes import extraction

REQ = LLMRequest(system="sys", user="usr", schema=EXTRACTION_SCHEMA)


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def gemini_ok(data, thoughts=40):
    return httpx.Response(200, json={
        "candidates": [{"content": {"parts": [{"text": "thinking...", "thought": True},
                                              {"text": json.dumps(data)}]}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 2000, "candidatesTokenCount": 150, "thoughtsTokenCount": thoughts}})


async def test_gemini_request_shape_auth_header_and_token_accounting():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return gemini_ok(extraction(intent="cancel"))

    res = await GeminiAdapter(client(handler), "test-key").generate(spec_for("gemini", "gemini-3.5-flash-lite"), REQ, 10)
    assert res.data["intent"] == "cancel"
    assert (res.prompt_tokens, res.completion_tokens) == (2000, 190)  # thinking tokens counted as output
    assert "key=" not in seen["url"] and seen["headers"]["x-goog-api-key"] == "test-key"  # key never in URL
    gen = seen["body"]["generationConfig"]
    assert gen["responseMimeType"] == "application/json" and gen["responseJsonSchema"] == EXTRACTION_SCHEMA
    assert gen["thinkingConfig"] == {"thinkingLevel": "MINIMAL"}
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "sys"


async def test_groq_request_shape_and_rate_headers():
    seen = {}

    def handler(request):
        seen["headers"], seen["body"] = request.headers, json.loads(request.content)
        return httpx.Response(200, headers={"x-ratelimit-remaining-tokens": "5300", "x-ratelimit-reset-tokens": "7.66s",
                                            "x-ratelimit-remaining-requests": "999", "x-ratelimit-reset-requests": "2m59.56s"},
                              json={"choices": [{"message": {"content": json.dumps(extraction(intent="complaint"))},
                                                 "finish_reason": "stop"}],
                                    "usage": {"prompt_tokens": 2300, "completion_tokens": 400}})

    res = await GroqAdapter(client(handler), "gk").generate(spec_for("groq", "openai/gpt-oss-20b"), REQ, 10)
    assert res.data["intent"] == "complaint" and (res.prompt_tokens, res.completion_tokens) == (2300, 400)
    assert seen["headers"]["authorization"] == "Bearer gk"
    rf = seen["body"]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    assert seen["body"]["reasoning_effort"] == "low" and seen["body"]["include_reasoning"] is False
    assert res.rate.remaining_tokens == 5300 and res.rate.reset_tokens_s == pytest.approx(7.66)
    assert res.rate.reset_requests_s == pytest.approx(179.56)


@pytest.mark.parametrize("content", ["not json at all", json.dumps({"intent": "refund"}),
                                     json.dumps({**extraction(), "extra_field": 1})])
async def test_invalid_json_or_schema_violation_is_invalid_output(content):
    def handler(_):
        return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 10, "completion_tokens": 5}})

    with pytest.raises(LLMFailure) as e:
        await GroqAdapter(client(handler), "k").generate(spec_for("groq", "openai/gpt-oss-20b"), REQ, 10)
    assert e.value.kind == FailureKind.INVALID_OUTPUT
    assert (e.value.prompt_tokens, e.value.completion_tokens) == (10, 5)  # tokens still accounted


async def test_truncated_output_is_invalid_output():
    def handler(_):
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{\"intent\""}]},
                                                         "finishReason": "MAX_TOKENS"}],
                                         "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 9}})

    with pytest.raises(LLMFailure) as e:
        await GeminiAdapter(client(handler), "k").generate(spec_for("gemini", "gemini-3.1-flash-lite"), REQ, 10)
    assert e.value.kind == FailureKind.INVALID_OUTPUT


def g_err(status, body, headers=None):
    return httpx.Response(status, json=body, headers=headers or {})


@pytest.mark.parametrize("resp,kind,scope", [
    (g_err(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded", "details": [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure",
         "violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37s"}]}}), FailureKind.RATE_RPM, "model"),
    (g_err(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "details": [
        {"violations": [{"quotaId": "GenerateContentInputTokensPerModelPerMinute-FreeTier"}]}]}}), FailureKind.RATE_TPM, "model"),
    (g_err(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "details": [
        {"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}), FailureKind.QUOTA_DAILY, "model"),
    (g_err(429, {"error": {"code": "quota_exceeded", "message": "You exceeded your daily quota"}}), FailureKind.QUOTA_DAILY, "model"),
    (g_err(429, {"error": {"code": "rate_limit_exceeded", "message": "per-minute limit"}}), FailureKind.RATE_RPM, "model"),
    (g_err(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "limit: 0, model: x"}}),
     FailureKind.MODEL_UNAVAILABLE, "model"),
    (g_err(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "API key not valid. Please pass a valid API key."}}),
     FailureKind.AUTH, "provider"),
    (g_err(401, {"error": {"code": "authentication", "message": "The API key is missing, invalid, or expired."}}),
     FailureKind.AUTH, "provider"),
    (g_err(403, {"error": {"code": "permission_denied", "message": "FREE_TIER_VERIFICATION_REQUIRED"}}),
     FailureKind.PERMISSION, "provider"),
    (g_err(404, {"error": {"code": 404, "status": "NOT_FOUND", "message": "models/gemini-9 is not found"}}),
     FailureKind.MODEL_UNAVAILABLE, "model"),
    (g_err(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "Unknown field thinkingLevel"}}),
     FailureKind.BAD_REQUEST, "model"),
    (g_err(503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "The model is overloaded"}}),
     FailureKind.TRANSIENT, "model"),
])
def test_gemini_error_classification(resp, kind, scope):
    f = classify_gemini(resp)
    assert (f.kind, f.scope) == (kind, scope)


def test_gemini_rate_limit_uses_retry_delay_and_daily_uses_pacific_midnight():
    f = classify_gemini(g_err(429, {"error": {"status": "RESOURCE_EXHAUSTED", "details": [
        {"violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]}, {"retryDelay": "37s"}]}}))
    assert f.retry_after_s == pytest.approx(37)
    d = classify_gemini(g_err(429, {"error": {"code": "quota_exceeded"}}))
    assert 60 <= d.retry_after_s <= 86400  # no hint -> midnight Pacific
    # Shape observed live (2026-12-09) for gemini-3.6-flash on the free tier.
    live = classify_gemini(g_err(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "details": [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{
            "quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
            "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "quotaValue": "20"}]},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "1865s"}]}}))
    assert live.kind == FailureKind.QUOTA_DAILY and live.retry_after_s == pytest.approx(1865)


def q_err(status, message, headers=None, etype="", code=""):
    return httpx.Response(status, json={"error": {"message": message, "type": etype, "code": code}}, headers=headers or {})


@pytest.mark.parametrize("resp,kind", [
    (q_err(429, "Rate limit reached for model `openai/gpt-oss-120b` on tokens per minute (TPM): Limit 8000, Used 7000, "
                "Requested 2500. Please try again in 7.5s.", etype="tokens", code="rate_limit_exceeded"), FailureKind.RATE_TPM),
    (q_err(429, "Rate limit reached ... on requests per minute (RPM): Limit 30", etype="requests"), FailureKind.RATE_RPM),
    (q_err(429, "Rate limit reached ... on tokens per day (TPD): Limit 200000"), FailureKind.QUOTA_DAILY),
    (q_err(429, "Rate limit reached ... on requests per day (RPD): Limit 1000"), FailureKind.QUOTA_DAILY),
    (q_err(401, "Invalid API Key", code="invalid_api_key"), FailureKind.AUTH),
    (q_err(404, "The model `qwen/qwen9` does not exist or you do not have access to it.", code="model_not_found"),
     FailureKind.MODEL_UNAVAILABLE),
    (q_err(400, "The model `x` has been decommissioned", code="model_decommissioned"), FailureKind.MODEL_UNAVAILABLE),
    (q_err(400, "Generated JSON does not match the expected schema.", code="json_validate_failed"), FailureKind.INVALID_OUTPUT),
    (q_err(400, "unknown parameter foo"), FailureKind.BAD_REQUEST),
    (q_err(413, "Request too large for model on tokens per minute"), FailureKind.REQUEST_TOO_LARGE),
    (q_err(498, "flex tier capacity exceeded"), FailureKind.PROVIDER_LIMIT),
    (q_err(503, "Service Unavailable"), FailureKind.TRANSIENT),
])
def test_groq_error_classification(resp, kind):
    assert classify_groq(resp, groq_rate_info(resp)).kind == kind


def test_groq_retry_after_header_and_message_parsing():
    f = classify_groq(q_err(429, "tokens per minute (TPM) ... Please try again in 1m2.5s."))
    assert f.retry_after_s == pytest.approx(62.5)
    g = classify_groq(q_err(429, "requests per minute (RPM)", headers={"retry-after": "3"}))
    assert g.retry_after_s == pytest.approx(3)


@pytest.mark.parametrize("raw,sec", [("2m59.56s", 179.56), ("7.66s", 7.66), ("500ms", 0.5), ("37s", 37), ("12", 12),
                                     ("1h", 3600), ("bogus", None), (None, None)])
def test_parse_duration(raw, sec):
    assert parse_duration(raw) == (pytest.approx(sec) if sec is not None else None)


def test_pacific_midnight_is_within_a_day():
    assert 60 <= seconds_until_pacific_midnight() <= 86400


def test_extraction_schema_is_strict_mode_compatible():
    """Groq strict mode: every object lists all properties as required and forbids extras."""
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False
                assert set(node["required"]) == set(node["properties"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(EXTRACTION_SCHEMA)
    Extraction.model_validate(extraction())
