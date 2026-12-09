"""MockToolsClient: allowlist, argument validation, retry classification, deadline, idempotency."""
from __future__ import annotations

from datetime import date

import httpx
import pytest

from servix.config import RetryPolicy
from servix.deadline import Deadline
from servix.models.trace import Trace
from servix.tools.client import MockToolsClient
from servix.tools.errors import InvalidToolArgument, SlotFull, ToolRejected, ToolUnavailable

from .conftest import make_tools

CUSTOMER = {"customer_id": "C0001", "name": "Test", "phones": ["+917232425978"],
            "vehicles": [{"reg_number": "KA05RY5217", "model": "Kia Seltos"}]}


class Script(httpx.AsyncBaseTransport):
    """Returns scripted responses in order (last one repeats) and records requests."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request):
        self.requests.append(request)
        r = self.responses[min(len(self.requests), len(self.responses)) - 1]
        if isinstance(r, Exception):
            raise r
        status, body, headers = r if len(r) == 3 else (*r, {})
        return httpx.Response(status, json=body, headers=headers)


def deadline(seconds=60.0):
    return Deadline.after(seconds)


async def test_retries_503_then_succeeds(trace):
    t = Script((503, {"error": "x"}), (503, {"error": "x"}), (200, CUSTOMER))
    c = await make_tools(t).lookup_by_phone("+917232425978", deadline=deadline(), trace=trace)
    assert c.customer_id == "C0001"
    assert len(t.requests) == 3 and trace.requests_for("customer_lookup") == 3
    assert [a.outcome for a in trace.tool_attempts] == ["retryable", "retryable", "ok"]


async def test_timeouts_and_transport_errors_are_retried(trace):
    t = Script(httpx.ReadTimeout("slow"), httpx.ConnectError("down"), (200, CUSTOMER))
    assert await make_tools(t).lookup_by_phone("+917232425978", deadline=deadline(), trace=trace)
    assert [a.outcome for a in trace.tool_attempts] == ["timeout", "transport_error", "ok"]


async def test_404_lookup_is_a_result_not_retried(trace):
    t = Script((404, {"error": "not_found"}))
    assert await make_tools(t).lookup_by_phone("+917232425978", deadline=deadline(), trace=trace) is None
    assert len(t.requests) == 1


async def test_400_is_not_retried(trace):
    t = Script((400, {"error": "bad_request"}))
    with pytest.raises(ToolRejected):
        await make_tools(t).check_slot(date(2027, 1, 14), "morning", deadline=deadline(), trace=trace)
    assert len(t.requests) == 1


async def test_409_is_not_retried(trace):
    t = Script((409, {"error": "slot_full"}))
    with pytest.raises(SlotFull):
        await make_tools(t).create_ticket(thread_id="D1", customer_id=None, intent="service_booking",
                                          slot_id="S0116M", summary="s", escalate=False,
                                          idempotency_key="servix:D1", deadline=deadline(), trace=trace)
    assert len(t.requests) == 1


async def test_gives_up_after_max_attempts(trace):
    t = Script((503, {"error": "x"}))
    policy = RetryPolicy(max_attempts=4, attempt_timeout_s=1, backoff_base_s=0, backoff_cap_s=0, min_attempt_s=0.1)
    with pytest.raises(ToolUnavailable):
        await make_tools(t, policy).lookup_by_phone("+917232425978", deadline=deadline(), trace=trace)
    assert len(t.requests) == 4


async def test_retry_loop_never_overruns_the_shared_deadline(trace):
    """Fake clock: every backoff sleep advances time. The loop must stop before the deadline."""
    clock = [0.0]

    async def fake_sleep(s):
        clock[0] += s

    t = Script((503, {"error": "x"}))
    policy = RetryPolicy(max_attempts=50, attempt_timeout_s=2, backoff_base_s=1, backoff_cap_s=4, min_attempt_s=0.5)
    d = Deadline(10.0, clock=lambda: clock[0])
    with pytest.raises(ToolUnavailable):
        await make_tools(t, policy, sleep=fake_sleep).lookup_by_phone("+917232425978", deadline=d, trace=trace)
    assert clock[0] <= 10.0
    assert len(t.requests) < 50


async def test_429_retry_after_is_honoured(trace):
    slept = []

    async def rec_sleep(s):
        slept.append(s)

    t = Script((429, {"error": "rate"}, {"Retry-After": "1.5"}), (200, CUSTOMER))
    await make_tools(t, sleep=rec_sleep).lookup_by_phone("+917232425978", deadline=deadline(), trace=trace)
    assert slept and slept[0] >= 1.5


async def test_create_ticket_reuses_the_same_idempotency_key_on_every_retry(trace):
    t = Script((503, {"error": "x"}), (503, {"error": "x"}),
               (200, {"ticket_id": "T00001", "slot_id": None, "status": "open"}))
    r = await make_tools(t).create_ticket(thread_id="D1", customer_id="C0001", intent="other", slot_id=None,
                                          summary="s", escalate=False, idempotency_key="servix:D1",
                                          deadline=deadline(), trace=trace)
    assert r.ticket_id == "T00001"
    assert [q.headers["Idempotency-Key"] for q in t.requests] == ["servix:D1"] * 3


@pytest.mark.parametrize("call", [
    lambda c, d, tr: c.lookup_by_phone("12", deadline=d, trace=tr),
    lambda c, d, tr: c.lookup_by_reg("DROP TABLE", deadline=d, trace=tr),
    lambda c, d, tr: c.search_by_name("x' OR 1=1 --", deadline=d, trace=tr),
    lambda c, d, tr: c.check_slot(date(2027, 1, 14), "night", deadline=d, trace=tr),
    lambda c, d, tr: c.create_ticket(thread_id="D1", customer_id="admin", intent="other", slot_id=None,
                                     summary="s", escalate=False, idempotency_key="k", deadline=d, trace=tr),
    lambda c, d, tr: c.create_ticket(thread_id="D1", customer_id=None, intent="mark_paid", slot_id=None,
                                     summary="s", escalate=False, idempotency_key="k", deadline=d, trace=tr),
    lambda c, d, tr: c.create_ticket(thread_id="D1", customer_id=None, intent="other", slot_id="../admin",
                                     summary="s", escalate=False, idempotency_key="k", deadline=d, trace=tr),
])
async def test_invalid_arguments_are_rejected_before_any_request(call, trace):
    t = Script((200, {}))
    with pytest.raises(InvalidToolArgument):
        await call(make_tools(t), deadline(), trace)
    assert t.requests == []


async def test_only_allowlisted_operations_exist(trace):
    t = Script((200, {}))
    client = make_tools(t)
    with pytest.raises(InvalidToolArgument):
        await client._send("admin_reset", deadline=deadline(), trace=trace)
    public = {n for n in dir(MockToolsClient) if not n.startswith("_")}
    assert public == {"lookup_by_phone", "lookup_by_reg", "search_by_name", "check_slot", "create_ticket"}
    assert t.requests == []


async def test_summary_is_sanitised_and_bounded(trace):
    t = Script((200, {"ticket_id": "T1", "slot_id": None, "status": "open"}))
    await make_tools(t).create_ticket(thread_id="D1", customer_id=None, intent="other", slot_id=None,
                                      summary="a\x00b" + "x" * 900, escalate=False, idempotency_key="servix:D1",
                                      deadline=deadline(), trace=trace)
    import json
    body = json.loads(t.requests[0].content)
    assert "\x00" not in body["summary"] and len(body["summary"]) <= 500
    assert set(body) == {"thread_id", "customer_id", "intent", "slot_id", "summary", "escalate"}
