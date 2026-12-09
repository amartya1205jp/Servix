"""ModelRouter: priority order, quota-aware fallback, cooldown recovery, breakers, bounded attempts."""
from __future__ import annotations

import asyncio
import time

import pytest

from servix.deadline import Deadline
from servix.llm.extraction import EXTRACTION_SCHEMA
from servix.llm.router import ModelRouter
from servix.llm.types import FailureKind, LLMRequest

from .fakes import FakeAdapter, extraction, fail

REQ = LLMRequest(system="s", user="u", schema=EXTRACTION_SCHEMA)
G = ("g1", "g2")
Q = ("q1", "q2")


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def router(gem: FakeAdapter, groq: FakeAdapter, clock=None, **kw):
    return ModelRouter({"gemini": gem, "groq": groq}, {"gemini": G, "groq": Q}, ("gemini", "groq"),
                       concurrency={"gemini": 2, "groq": 2}, clock=clock or time.monotonic, min_attempt_s=0.05, **kw)


def dl(s=30.0):
    return Deadline.after(s)


async def test_gemini_primary_success_makes_one_call():
    gem, groq = FakeAdapter("gemini", {}), FakeAdapter("groq", {})
    out = await router(gem, groq).route(REQ, dl(), 3)
    assert out.result.model == "g1" and out.calls == 1 and groq.calls == []
    assert (out.prompt_tokens, out.completion_tokens) == (1000, 200)


async def test_gemini_429_then_secondary_gemini_succeeds_and_first_cools_down():
    clock = Clock()
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.RATE_RPM, retry_after_s=30)]})
    r = router(gem, FakeAdapter("groq", {}), clock)
    out = await r.route(REQ, dl(), 3)
    assert out.result.model == "g2" and [a.outcome for a in out.attempts] == ["rate_rpm", "ok"]
    out2 = await r.route(REQ, dl(), 3)  # g1 is cooling: not called again
    assert out2.result.model == "g2" and gem.calls == ["g1", "g2", "g2"]
    assert any("g1:cooldown:rate_rpm" in s for s in out2.skipped)


async def test_gemini_daily_quota_exhaustion_falls_through_to_groq():
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.QUOTA_DAILY, retry_after_s=3600)],
                                 "g2": [fail(FailureKind.QUOTA_DAILY, retry_after_s=3600)]})
    groq = FakeAdapter("groq", {})
    r = router(gem, groq)
    out = await r.route(REQ, dl(), 3)
    assert out.result.provider == "groq" and out.result.model == "q1" and out.calls == 3
    out2 = await r.route(REQ, dl(), 3)  # known-exhausted Gemini models are skipped without calls
    assert out2.calls == 1 and out2.result.model == "q1" and gem.calls == ["g1", "g2"]


async def test_all_providers_unavailable_returns_no_result_within_attempt_cap():
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.TRANSIENT)], "g2": [fail(FailureKind.TRANSIENT)]})
    groq = FakeAdapter("groq", {"q1": [fail(FailureKind.TRANSIENT)], "q2": [fail(FailureKind.TRANSIENT)]})
    out = await router(gem, groq).route(REQ, dl(), 2)
    assert out.result is None and out.calls == 2  # cap respected


async def test_no_infinite_loop_even_with_huge_attempt_cap():
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.TRANSIENT)], "g2": [fail(FailureKind.INVALID_OUTPUT)]})
    groq = FakeAdapter("groq", {"q1": [fail(FailureKind.RATE_TPM, retry_after_s=5)], "q2": [fail(FailureKind.TRANSIENT)]})
    out = await asyncio.wait_for(router(gem, groq).route(REQ, dl(), 10_000), timeout=2)
    assert out.result is None and out.calls == 4  # at most one call per configured model


async def test_model_recovers_after_cooldown_expires():
    clock = Clock()
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.RATE_TPM, retry_after_s=20), extraction(intent="cancel")]})
    r = router(gem, FakeAdapter("groq", {}), clock)
    assert (await r.route(REQ, dl(), 2)).result.model == "g2"
    clock.t += 21
    out = await r.route(REQ, dl(), 2)
    assert out.result.model == "g1" and out.result.data["intent"] == "cancel"  # highest priority again


async def test_invalid_credentials_disable_the_provider_not_the_other():
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.AUTH, scope="provider")]})
    groq = FakeAdapter("groq", {})
    r = router(gem, groq)
    out = await r.route(REQ, dl(), 3)
    assert out.result.provider == "groq" and gem.calls == ["g1"]  # g2 not tried with the same bad key
    await r.route(REQ, dl(), 3)
    assert gem.calls == ["g1"]  # never retried
    assert r.snapshot()["providers"]["gemini"]["disabled"] == "auth"


async def test_unsupported_model_is_disabled_permanently():
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.MODEL_UNAVAILABLE, status=404)]})
    r = router(gem, FakeAdapter("groq", {}))
    for _ in range(3):
        assert (await r.route(REQ, dl(), 2)).result.model == "g2"
    assert gem.calls.count("g1") == 1


async def test_invalid_output_opens_breaker_then_half_open_probe_recovers():
    clock = Clock()
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.INVALID_OUTPUT)] * 3 + [extraction(intent="cancel")]})
    r = router(gem, FakeAdapter("groq", {}), clock, breaker_threshold=3, breaker_base_s=10)
    for _ in range(3):
        await r.route(REQ, dl(), 2)
    out = await r.route(REQ, dl(), 2)
    assert any("g1:breaker_open" in s for s in out.skipped) and gem.calls.count("g1") == 3
    clock.t += 11  # breaker expired -> one probe goes through
    out = await r.route(REQ, dl(), 2)
    assert out.result.model == "g1" and r.models[0].consecutive_failures == 0


async def test_failed_attempt_tokens_are_still_counted():
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.INVALID_OUTPUT, prompt_tokens=900, completion_tokens=50)]})
    out = await router(gem, FakeAdapter("groq", {})).route(REQ, dl(), 2)
    assert out.calls == 2 and out.prompt_tokens == 900 + 1000 and out.completion_tokens == 50 + 200


async def test_hard_timeout_bounds_a_hanging_provider_call():
    gem = FakeAdapter("gemini", {"g1": [30.0]})  # sleeps 30 s
    r = ModelRouter({"gemini": gem}, {"gemini": ("g1",)}, ("gemini",), concurrency={"gemini": 1},
                    attempt_timeout_s=0.3, min_attempt_s=0.05)
    t0 = time.perf_counter()
    out = await r.route(REQ, dl(5), 1)
    assert out.result is None and out.attempts[0].outcome == "timeout"
    assert time.perf_counter() - t0 < 1.0


async def test_route_never_starts_a_call_without_enough_deadline_left():
    gem = FakeAdapter("gemini", {})
    r = ModelRouter({"gemini": gem}, {"gemini": ("g1",)}, ("gemini",), concurrency={"gemini": 1}, min_attempt_s=1.0)
    out = await r.route(REQ, Deadline.after(0.5), 2)
    assert out.calls == 0 and gem.calls == [] and "deadline" in out.skipped


async def test_saturated_provider_is_skipped_quickly_instead_of_queued_forever():
    gem = FakeAdapter("gemini", {"g1": [2.0], "g2": [2.0]})
    groq = FakeAdapter("groq", {})
    r = ModelRouter({"gemini": gem, "groq": groq}, {"gemini": G, "groq": Q}, ("gemini", "groq"),
                    concurrency={"gemini": 1, "groq": 1}, provider_wait_s=0.1, min_attempt_s=0.05)
    first = asyncio.create_task(r.route(REQ, dl(), 1))  # occupies the single Gemini slot
    await asyncio.sleep(0.05)
    out = await r.route(REQ, dl(), 1)
    assert out.result.provider == "groq" and any("provider_saturated" in s for s in out.skipped)
    await first


async def test_proactive_cooldown_from_low_remaining_tokens_header():
    from servix.llm.types import LLMResult, RateLimitInfo

    class LowTokens(FakeAdapter):
        async def generate(self, spec, req, timeout_s):
            self.calls.append(spec.model)
            return LLMResult("groq", spec.model, extraction(), 2000, 400, 5,
                             RateLimitInfo(remaining_tokens=1200, reset_tokens_s=15))

    clock = Clock()
    groq = LowTokens("groq", {})
    r = ModelRouter({"groq": groq}, {"groq": Q}, ("groq",), concurrency={"groq": 1}, clock=clock, min_attempt_s=0.05)
    await r.route(REQ, dl(), 1)
    out = await r.route(REQ, dl(), 1)
    assert groq.calls == ["q1", "q2"] and any("tokens_per_minute_low" in s for s in out.skipped)


# ---------------------------------------------------------------- cross-provider failover policy
async def test_single_5xx_tries_the_providers_other_model_first():
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.TRANSIENT, status=503)]})
    groq = FakeAdapter("groq", {})
    out = await router(gem, groq).route(REQ, dl(), 3)
    assert out.result.model == "g2" and groq.calls == []  # Gemini overloads are often one model


async def test_second_5xx_in_a_request_fails_over_to_groq():
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.TRANSIENT, status=503)], "g2": [fail(FailureKind.TRANSIENT, status=500)]})
    groq = FakeAdapter("groq", {})
    out = await router(gem, groq).route(REQ, dl(), 3)
    assert [f"{a.provider}/{a.model}" for a in out.attempts] == ["gemini/g1", "gemini/g2", "groq/q1"]
    assert out.result.provider == "groq"


async def test_gemini_timeout_fails_over_to_groq():
    gem = FakeAdapter("gemini", {"g1": [30.0]})
    groq = FakeAdapter("groq", {})
    out = await router(gem, groq, attempt_timeout_s=0.2).route(REQ, dl(5), 3)
    assert [(a.provider, a.outcome) for a in out.attempts] == [("gemini", "timeout"), ("groq", "ok")]


async def test_model_specific_quota_tries_the_same_providers_next_model_first():
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.QUOTA_DAILY, retry_after_s=3600)]})
    groq = FakeAdapter("groq", {})
    out = await router(gem, groq).route(REQ, dl(), 3)
    assert out.result.model == "g2" and groq.calls == []


async def test_provider_wide_quota_moves_to_the_other_provider_and_cools_the_provider():
    clock = Clock()
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.QUOTA_DAILY, scope="provider", retry_after_s=600)]})
    groq = FakeAdapter("groq", {})
    r = router(gem, groq, clock)
    out = await r.route(REQ, dl(), 3)
    assert out.result.provider == "groq" and gem.calls == ["g1"]  # g2 shares the exhausted project quota
    out2 = await r.route(REQ, dl(), 3)
    assert out2.result.provider == "groq" and gem.calls == ["g1"] and out2.calls == 1
    assert r.snapshot()["providers"]["gemini"]["cooldown_reason"] == "quota_daily"
    clock.t += 601
    gem.scripts["g1"] = [extraction()]
    assert (await r.route(REQ, dl(), 3)).result.model == "g1"  # recovers automatically


async def test_groq_capacity_limit_moves_back_to_gemini():
    gem = FakeAdapter("gemini", {"g1": [30.0], "g2": [extraction(intent="cancel")]})  # g1 times out
    groq = FakeAdapter("groq", {"q1": [fail(FailureKind.PROVIDER_LIMIT, scope="provider", retry_after_s=30)]})
    out = await router(gem, groq, attempt_timeout_s=0.2).route(REQ, dl(5), 3)
    assert [f"{a.provider}/{a.model}" for a in out.attempts] == ["gemini/g1", "groq/q1", "gemini/g2"]
    assert out.result.model == "g2" and "q2" not in groq.calls


async def test_outages_on_two_gemini_models_cool_the_provider_so_next_requests_start_on_groq():
    clock = Clock()
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.TRANSIENT, status=503)], "g2": [fail(FailureKind.TRANSIENT, status=503)]})
    groq = FakeAdapter("groq", {})
    r = router(gem, groq, clock, provider_outage_threshold=2, provider_outage_cooldown_s=20)
    await r.route(REQ, dl(), 3)  # g1, g2 fail (two distinct models) -> provider cooldown; q1 answers
    out = await r.route(REQ, dl(), 3)
    assert out.calls == 1 and out.result.provider == "groq" and gem.calls == ["g1", "g2"]
    assert any("provider_cooldown:outage" in s for s in out.skipped)
    clock.t += 21
    gem.scripts["g1"] = [extraction()]
    assert (await r.route(REQ, dl(), 3)).result.provider == "gemini"


async def test_repeated_outages_on_one_model_do_not_cool_the_whole_provider():
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.TRANSIENT, status=503)]})
    r = router(gem, FakeAdapter("groq", {}), Clock(), provider_outage_threshold=2, breaker_threshold=10)
    for _ in range(3):
        out = await r.route(REQ, dl(), 3)
        assert out.result.model == "g2"  # the healthy Gemini model keeps serving
    assert r.snapshot()["providers"]["gemini"]["cooldown_s"] == 0


async def test_predicted_limits_never_leave_a_request_with_zero_calls():
    """Regression (official eval run): Gemini outage cooldown + Groq low-tokens skip at the same time
    used to send threads to the rules without a single call."""
    clock = Clock()
    gem = FakeAdapter("gemini", {})
    groq = FakeAdapter("groq", {})
    r = router(gem, groq, clock)
    r._cool_provider(r.providers["gemini"], clock.t + 20, "outage", soft=True)
    for m in r.models[2:]:
        r._cool(m, clock.t + 30, "tokens_per_minute_low", soft=True)
    out = await r.route(REQ, dl(), 3)
    assert out.result is not None and out.calls == 1
    assert any(s.endswith(":tried_anyway") for s in out.skipped)


async def test_reported_limits_still_block_hard():
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.QUOTA_DAILY, scope="provider", retry_after_s=600)]})
    groq = FakeAdapter("groq", {"q1": [fail(FailureKind.QUOTA_DAILY, retry_after_s=600)],
                                "q2": [fail(FailureKind.QUOTA_DAILY, retry_after_s=600)]})
    r = router(gem, groq, Clock())
    await r.route(REQ, dl(), 3)
    out = await r.route(REQ, dl(), 3)
    assert out.calls == 0 and out.result is None  # every limit was reported by the provider: rules


async def test_bad_credentials_on_both_providers_are_config_problems_and_never_retried():
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.AUTH, scope="provider", status=401)]})
    groq = FakeAdapter("groq", {"q1": [fail(FailureKind.AUTH, scope="provider", status=401)]})
    r = router(gem, groq)
    out = await r.route(REQ, dl(), 3)
    assert out.result is None and out.calls == 2 and gem.calls == ["g1"] and groq.calls == ["q1"]
    out2 = await r.route(REQ, dl(), 3)
    assert out2.calls == 0 and out2.result is None  # caller uses the deterministic rules
    snap = r.snapshot()["providers"]
    assert snap["gemini"]["config_problem"] and snap["groq"]["config_problem"]


async def test_everything_down_stops_at_three_calls_with_exact_usage():
    toks = dict(prompt_tokens=700, completion_tokens=30)
    gem = FakeAdapter("gemini", {"g1": [fail(FailureKind.TRANSIENT, **toks)], "g2": [fail(FailureKind.TRANSIENT, **toks)]})
    groq = FakeAdapter("groq", {"q1": [fail(FailureKind.INVALID_OUTPUT, **toks)], "q2": [fail(FailureKind.TRANSIENT, **toks)]})
    out = await router(gem, groq).route(REQ, dl(), 3)
    assert out.result is None and out.calls == 3
    assert [f"{a.provider}/{a.model}" for a in out.attempts] == ["gemini/g1", "gemini/g2", "groq/q1"]
    assert (out.prompt_tokens, out.completion_tokens) == (2100, 90)


async def test_failover_respects_the_shared_deadline():
    gem = FakeAdapter("gemini", {"g1": [0.5]})  # slow and then times out at the attempt limit
    groq = FakeAdapter("groq", {})
    r = router(gem, groq, attempt_timeout_s=0.3)
    r.min_attempt_s = 0.3
    t0 = time.perf_counter()
    out = await r.route(REQ, Deadline.after(0.5), 3)
    assert out.result is None and out.calls == 1 and "deadline" in out.skipped
    assert time.perf_counter() - t0 < 0.7


def test_gemini_quota_scope_is_read_from_the_quota_id():
    import httpx
    from servix.llm.adapters import classify_gemini

    def resp(quota_id):
        return httpx.Response(429, json={"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "quota",
                                                   "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                                                                "violations": [{"quotaId": quota_id}]}]}})
    per_model = classify_gemini(resp("GenerateRequestsPerDayPerProjectPerModel-FreeTier"))
    project = classify_gemini(resp("GenerateRequestsPerDayPerProject"))
    assert per_model.kind == FailureKind.QUOTA_DAILY and per_model.scope == "model"
    assert project.kind == FailureKind.QUOTA_DAILY and project.scope == "provider"
