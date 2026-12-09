"""Quota-aware model router with a provider-aware failover policy.

Per request it makes at most ``max_attempts`` real provider calls (default 3), all inside the
caller's shared deadline. It never loops: every iteration either makes one call or retires one
candidate, each model is tried at most once per request, and the candidate list is finite.

Which model comes next depends on why the last call failed:

* model-specific limit (RPM/TPM/daily quota on that model)  -> next eligible model of the SAME
  provider (its other models have their own quotas), then the other provider;
* provider-wide limit (account/project quota, Groq 498 capacity) -> the provider is cooled down and
  the router moves to the OTHER provider;
* temporary failure (5xx, overload, network error): the first one in a request tries the same
  provider's next model (Gemini overloads are often per model); a second one in the same request
  moves to the OTHER provider. A timeout moves to the other provider at once (the deadline is
  shared, so a slow provider must not use it up). If outages hit two different models of a provider
  in a row, the provider is cooled briefly so the next requests start on the other provider;
* invalid credentials / no permission -> recorded as a configuration problem (provider or model
  disabled until restart, logged once); never retried;
* invalid output / rejected parameters / request too large -> next model in priority order;
* nothing eligible (or no time left) -> no result: the caller uses the deterministic Python rules.

State kept per model and per provider (process-local; one replica, see docs/PLAN.md):
* ``disabled``: configuration failures. Not retried until restart.
* ``cooldown_until``: rate/quota limits, from Retry-After / RetryInfo / reset headers.
* circuit breaker per model: consecutive transient/invalid-output failures open it with exponential
  backoff; after it expires one live request is allowed through (half-open) to probe recovery.
* proactive skip: Groq's remaining-tokens/requests headers mark a model as cooling before a 429.

Hard blocks (disabled, provider-reported limits, open breaker) exclude a model. Soft blocks (the
provider outage cooldown and the proactive low-tokens skip) are only predictions, so they rank a
model last instead: if nothing else is eligible, the soft-blocked model is still tried rather than
dropping to the rules without a single call.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from ..deadline import Deadline
from .adapters import Adapter
from .catalog import ModelSpec, spec_for
from .ratelimit import Pacer
from .types import AttemptRecord, FailureKind, LLMFailure, LLMRequest, LLMResult

log = logging.getLogger("servix.llm")
Clock = Callable[[], float]


@dataclass
class ModelState:
    spec: ModelSpec
    pacer: Pacer
    disabled: Optional[str] = None
    cooldown_until: float = 0.0
    cooldown_reason: Optional[str] = None
    cooldown_soft: bool = False  # proactive (predicted) rather than reported by the provider
    consecutive_failures: int = 0
    breaker_open_until: float = 0.0
    breaker_trips: int = 0
    probing: bool = False
    calls: int = 0
    successes: int = 0

    def blocked_reason(self, now: float) -> Optional[str]:
        if self.disabled:
            return f"disabled:{self.disabled}"
        if now < self.cooldown_until:
            return f"cooldown:{self.cooldown_reason}"
        if now < self.breaker_open_until:
            return "breaker_open"
        if self.probing:
            return "half_open_probe_in_flight"
        return None


@dataclass
class ProviderState:
    name: str
    semaphore: asyncio.Semaphore
    capacity: int
    disabled: Optional[str] = None
    cooldown_until: float = 0.0
    cooldown_reason: Optional[str] = None
    cooldown_soft: bool = False
    in_flight: int = 0
    saturated_skips: int = 0
    failing_models: set = field(default_factory=set)  # distinct models with an outage since the last success


@dataclass
class RouteOutcome:
    result: Optional[LLMResult]
    attempts: list[AttemptRecord] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # "provider/model:reason" (no call made)

    @property
    def calls(self) -> int:
        return len(self.attempts)

    @property
    def prompt_tokens(self) -> int:
        return sum(a.prompt_tokens for a in self.attempts)

    @property
    def completion_tokens(self) -> int:
        return sum(a.completion_tokens for a in self.attempts)


class ModelRouter:
    def __init__(self, adapters: dict[str, Adapter], models: dict[str, tuple[str, ...]],
                 order: tuple[str, ...], *, concurrency: dict[str, int], attempt_timeout_s: float = 20.0,
                 min_attempt_s: float = 3.0, provider_wait_s: float = 4.0, breaker_threshold: int = 3,
                 breaker_base_s: float = 30.0, breaker_max_s: float = 300.0, provider_outage_threshold: int = 2,
                 provider_outage_cooldown_s: float = 20.0, clock: Clock = time.monotonic) -> None:
        self._adapters = adapters
        self._clock = clock
        self.attempt_timeout_s, self.min_attempt_s, self.provider_wait_s = attempt_timeout_s, min_attempt_s, provider_wait_s
        self.breaker_threshold, self.breaker_base_s, self.breaker_max_s = breaker_threshold, breaker_base_s, breaker_max_s
        self.provider_outage_threshold, self.provider_outage_cooldown_s = provider_outage_threshold, provider_outage_cooldown_s
        self.providers: dict[str, ProviderState] = {}
        self.models: list[ModelState] = []
        for p in order:
            if p not in adapters or not models.get(p):
                continue
            cap = max(1, concurrency.get(p, 2))
            self.providers[p] = ProviderState(p, asyncio.Semaphore(cap), cap)
            for m in models[p]:
                spec = spec_for(p, m)
                self.models.append(ModelState(spec=spec, pacer=Pacer(spec.rpm, clock)))

    @property
    def enabled(self) -> bool:
        return bool(self.models)

    def _provider_blocked(self, p: ProviderState, now: float) -> Optional[str]:
        if p.disabled:
            return f"provider_disabled:{p.disabled}"
        if now < p.cooldown_until:
            return f"provider_cooldown:{p.cooldown_reason}"
        return None

    async def route(self, req: LLMRequest, deadline: Deadline, max_attempts: int) -> RouteOutcome:
        out = RouteOutcome(result=None)
        if max_attempts <= 0:
            return out
        retired: set[int] = set()  # models tried, skipped or blocked in this request (each at most once)
        prefer: Optional[str] = None  # provider to try first (after a model-specific limit)
        avoid: list[str] = []  # providers to try last (after an outage), most recent last
        transients: dict[str, int] = {}  # temporary failures per provider in this request
        while out.calls < max_attempts:
            if deadline.remaining() < self.min_attempt_s:
                out.skipped.append("deadline")
                break
            ms = self._next(retired, prefer, avoid, out)
            if ms is None:
                break
            retired.add(id(ms))
            prov = self.providers[ms.spec.provider]
            res, failure = await self._attempt(ms, prov, req, deadline, out)
            if res is not None:
                out.result = res
                break
            if failure is None:  # skipped without a call (saturated, paced, no time): try another
                continue
            prefer, avoid = self._steer(failure, ms.spec.provider, avoid, transients)
        return out

    def _blocked(self, ms: ModelState, now: float) -> tuple[Optional[str], bool]:
        """(reason, soft). Soft blocks are predictions; hard blocks are facts."""
        prov = self.providers[ms.spec.provider]
        why = self._provider_blocked(prov, now)
        if why:
            return why, prov.cooldown_soft and not prov.disabled
        why = ms.blocked_reason(now)
        if why:
            return why, ms.cooldown_soft and why.startswith("cooldown:")
        return None, False

    def _next(self, retired: set[int], prefer: Optional[str], avoid: list[str], out: RouteOutcome) -> Optional[ModelState]:
        """The highest-priority eligible model, honouring the failover preference. Hard-blocked models
        are recorded once in ``out.skipped`` and retired for this request; a soft-blocked model is
        returned only when nothing else is eligible."""
        def rank(ms: ModelState) -> tuple[int, int]:
            p = ms.spec.provider
            if p == prefer:
                return (0, 0)
            if p in avoid:
                return (2, avoid.index(p))
            return (1, 0)

        now = self._clock()
        soft: list[tuple[ModelState, str]] = []
        for ms in sorted((m for m in self.models if id(m) not in retired), key=rank):  # stable: keeps priority order
            why, is_soft = self._blocked(ms, now)
            if why and is_soft:
                soft.append((ms, why))
                continue
            if why:
                retired.add(id(ms))
                out.skipped.append(f"{ms.spec.provider}/{ms.spec.model}:{why}")
                continue
            for sm, sw in soft:  # passed over in favour of a model with no predicted limit
                note = f"{sm.spec.provider}/{sm.spec.model}:{sw}"
                if note not in out.skipped:
                    out.skipped.append(note)
            return ms
        if soft:
            ms, why = soft[0]
            out.skipped.append(f"{ms.spec.provider}/{ms.spec.model}:{why}:tried_anyway")
            return ms
        return None

    @staticmethod
    def _steer(f: LLMFailure, provider: str, avoid: list[str],
               transients: dict[str, int]) -> tuple[Optional[str], list[str]]:
        k = f.kind
        if k in (FailureKind.RATE_RPM, FailureKind.RATE_TPM, FailureKind.QUOTA_DAILY) and f.scope != "provider":
            return provider, avoid  # model-specific limit: the provider's other models have their own quota
        if k == FailureKind.TRANSIENT:
            transients[provider] = transients.get(provider, 0) + 1
            if f.detail != "timeout" and transients[provider] == 1:
                return provider, avoid  # first 5xx/overload: often one model; try the provider's next model
            return None, [p for p in avoid if p != provider] + [provider]  # timeout or repeated: other provider
        return None, avoid  # provider-wide limit / config problem (provider now blocked) or model-specific issue

    async def _attempt(self, ms: ModelState, prov: ProviderState, req: LLMRequest, deadline: Deadline,
                       out: RouteOutcome) -> tuple[Optional[LLMResult], Optional[LLMFailure]]:
        """One provider call. Returns (result, None), (None, failure) or (None, None) if skipped without a call."""
        name = f"{ms.spec.provider}/{ms.spec.model}"
        wait = min(self.provider_wait_s, max(0.0, deadline.remaining() - self.min_attempt_s))
        try:
            await asyncio.wait_for(prov.semaphore.acquire(), timeout=wait)
        except (asyncio.TimeoutError, TimeoutError):
            prov.saturated_skips += 1
            out.skipped.append(f"{name}:provider_saturated")
            return None, None
        half_open = ms.consecutive_failures >= self.breaker_threshold  # breaker expired -> this is the probe
        if half_open:
            ms.probing = True
        prov.in_flight += 1
        try:
            if not await ms.pacer.reserve(max_wait=min(self.provider_wait_s,
                                                       max(0.0, deadline.remaining() - self.min_attempt_s))):
                out.skipped.append(f"{name}:paced")
                return None, None
            timeout = min(self.attempt_timeout_s, deadline.remaining())
            if timeout < self.min_attempt_s:
                out.skipped.append(f"{name}:deadline")
                return None, None
            adapter = self._adapters[ms.spec.provider]
            t0 = time.perf_counter()
            ms.calls += 1
            try:
                async with asyncio.timeout(timeout):  # hard wall clock, independent of httpx phases
                    res = await adapter.generate(ms.spec, req, timeout)
            except (asyncio.TimeoutError, TimeoutError):
                f = LLMFailure(FailureKind.TRANSIENT, detail="timeout")
                self._on_failure(ms, prov, f)
                out.attempts.append(AttemptRecord(ms.spec.provider, ms.spec.model, "timeout", None,
                                                  round((time.perf_counter() - t0) * 1000)))
                return None, f
            except LLMFailure as f:
                self._on_failure(ms, prov, f)
                out.attempts.append(AttemptRecord(ms.spec.provider, ms.spec.model, f.kind.value, f.status,
                                                  round((time.perf_counter() - t0) * 1000),
                                                  f.prompt_tokens, f.completion_tokens))
                return None, f
            self._on_success(ms, res, prov)
            out.attempts.append(AttemptRecord(ms.spec.provider, ms.spec.model, "ok", 200, res.latency_ms,
                                              res.prompt_tokens, res.completion_tokens))
            return res, None
        finally:
            ms.probing = False
            prov.in_flight -= 1
            prov.semaphore.release()

    # ------------------------------------------------------------------ state transitions
    def _on_success(self, ms: ModelState, res: LLMResult, prov: Optional[ProviderState] = None) -> None:
        if prov is not None:
            prov.failing_models.clear()
        ms.successes += 1
        ms.consecutive_failures = 0
        ms.breaker_open_until = 0.0
        ms.breaker_trips = 0
        r = res.rate
        now = self._clock()
        # Proactive: stop before the provider has to refuse us.
        if r.remaining_requests is not None and r.remaining_requests <= 0:
            self._cool(ms, now + (r.reset_requests_s or 1800.0), "daily_requests_exhausted")  # hard: nothing left
        elif r.remaining_tokens is not None and r.remaining_tokens < max(2500, res.prompt_tokens + res.completion_tokens):
            # Not enough per-minute tokens left for another request of the size we just sent.
            self._cool(ms, now + (r.reset_tokens_s or 30.0), "tokens_per_minute_low", soft=True)

    def _on_failure(self, ms: ModelState, prov: ProviderState, f: LLMFailure) -> None:
        now = self._clock()
        k = f.kind
        if k in (FailureKind.AUTH, FailureKind.PERMISSION) and f.scope == "provider":
            prov.disabled = k.value  # configuration problem: fix the key/account, then restart
            log.error("llm_provider_disabled", extra={"fields": {"event": "llm_provider_disabled", "config_problem": True,
                                                                  "provider": prov.name, "reason": k.value}})
        elif k in (FailureKind.MODEL_UNAVAILABLE, FailureKind.BAD_REQUEST, FailureKind.PERMISSION):
            ms.disabled = k.value
            log.error("llm_model_disabled", extra={"fields": {"event": "llm_model_disabled", "model": ms.spec.model,
                                                               "reason": k.value, "detail": f.detail}})
        elif k in (FailureKind.RATE_RPM, FailureKind.RATE_TPM, FailureKind.QUOTA_DAILY) and f.scope == "provider":
            self._cool_provider(prov, now + (f.retry_after_s or 60.0), k.value)  # account-wide limit
        elif k in (FailureKind.RATE_RPM, FailureKind.RATE_TPM, FailureKind.QUOTA_DAILY):
            self._cool(ms, now + (f.retry_after_s or 60.0), k.value)
        elif k == FailureKind.PROVIDER_LIMIT:
            self._cool_provider(prov, now + (f.retry_after_s or 30.0), "capacity")
        elif k == FailureKind.REQUEST_TOO_LARGE:
            pass  # this request only; the model stays healthy for smaller ones
        else:  # TRANSIENT, INVALID_OUTPUT
            if k == FailureKind.TRANSIENT:
                prov.failing_models.add(ms.spec.model)
                if len(prov.failing_models) >= self.provider_outage_threshold:
                    # Outages on several different models: likely provider-wide. Start the next
                    # requests elsewhere (a soft block: still used if nothing else is available).
                    self._cool_provider(prov, now + self.provider_outage_cooldown_s, "outage", soft=True)
                    prov.failing_models.clear()
            ms.consecutive_failures += 1
            if ms.consecutive_failures >= self.breaker_threshold:
                ms.breaker_trips += 1
                backoff = min(self.breaker_max_s, self.breaker_base_s * 2 ** (ms.breaker_trips - 1))
                ms.breaker_open_until = now + backoff

    def _cool_provider(self, prov: ProviderState, until: float, reason: str, soft: bool = False) -> None:
        if until > prov.cooldown_until:
            prov.cooldown_until, prov.cooldown_reason, prov.cooldown_soft = until, reason, soft
        log.warning("llm_provider_cooldown", extra={"fields": {"event": "llm_provider_cooldown", "provider": prov.name,
                                                                "reason": reason, "seconds": round(until - self._clock(), 1)}})

    def _cool(self, ms: ModelState, until: float, reason: str, soft: bool = False) -> None:
        # A reported (hard) limit always wins over a predicted (soft) one; otherwise keep the later end.
        if until > ms.cooldown_until or (ms.cooldown_soft and not soft):
            ms.cooldown_until = max(ms.cooldown_until, until)
            ms.cooldown_reason, ms.cooldown_soft = reason, soft

    # ------------------------------------------------------------------ observability
    def snapshot(self) -> dict:
        now = self._clock()
        return {
            "providers": {p.name: {"disabled": p.disabled, "config_problem": p.disabled is not None,
                                   "cooldown_s": round(max(0.0, p.cooldown_until - now), 1),
                                   "cooldown_reason": p.cooldown_reason if now < p.cooldown_until else None,
                                   "in_flight": p.in_flight, "capacity": p.capacity,
                                   "saturated_skips": p.saturated_skips} for p in self.providers.values()},
            "models": [{"provider": m.spec.provider, "model": m.spec.model,
                        "state": m.blocked_reason(now) or "available",
                        "cooldown_s": round(max(0.0, m.cooldown_until - now), 1),
                        "consecutive_failures": m.consecutive_failures, "calls": m.calls,
                        "successes": m.successes} for m in self.models],
        }
