"""Runtime configuration, read once from environment variables.

Every timing budget lives here so the whole retry/deadline design can be reviewed in one place.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from urllib.parse import urlsplit


class ConfigError(ValueError):
    """Raised at start-up when the configuration is unsafe or inconsistent."""


@dataclass(frozen=True)
class RetryPolicy:
    """Bounded retry policy for one class of HTTP operation.

    Every attempt is additionally clipped to the shared request deadline, so these numbers are
    upper bounds, never guarantees that the loop will run to ``max_attempts``.
    """

    max_attempts: int
    attempt_timeout_s: float  # per-attempt HTTP timeout (connect + read)
    backoff_base_s: float  # full-jitter backoff: uniform(0, min(cap, base * 2**n))
    backoff_cap_s: float
    min_attempt_s: float = 1.0  # do not start an attempt with less time than this left

    def worst_case_s(self, attempts: int) -> float:
        """Worst-case wall time for ``attempts`` attempts that all time out, plus maximum backoff."""
        backoff = sum(min(self.backoff_cap_s, self.backoff_base_s * 2**n) for n in range(attempts - 1))
        return attempts * self.attempt_timeout_s + backoff


@dataclass(frozen=True)
class Settings:
    mock_tools_url: str
    llm_provider: str | None
    llm_model: str | None
    llm_api_key: str | None = field(repr=False)

    # Shared absolute deadline for one POST /process. The eval runner times out at 120 s and the
    # Vercel proxy has its own limit, so stay well below both.
    request_deadline_s: float = 90.0
    # Time reserved exclusively for create_ticket. Pre-ticket work runs against
    # (deadline - reserve) and therefore cannot eat into it.
    ticket_reserve_s: float = 30.0
    # How many worst-case create_ticket attempts the reserve must be able to hold.
    ticket_guaranteed_attempts: int = 4

    lookup_policy: RetryPolicy = RetryPolicy(max_attempts=5, attempt_timeout_s=6.0,
                                             backoff_base_s=0.3, backoff_cap_s=2.0)
    availability_policy: RetryPolicy = RetryPolicy(max_attempts=5, attempt_timeout_s=6.0,
                                                   backoff_base_s=0.3, backoff_cap_s=2.0)
    ticket_policy: RetryPolicy = RetryPolicy(max_attempts=10, attempt_timeout_s=6.0,
                                             backoff_base_s=0.3, backoff_cap_s=2.0)

    # The dealership's bookable range (README: Mon-Sat, 2027-01-12 .. 2027-02-06).
    slot_range_start: date = date(2027, 1, 12)
    slot_range_end: date = date(2027, 2, 6)
    calendar_margin_days: int = 14

    # Input limits (defence against oversized payloads and runaway token cost).
    max_messages: int = 200
    max_message_chars: int = 4000
    max_body_bytes: int = 1_000_000

    # ---- LLM routing (Step 2) ----
    gemini_api_key: str | None = field(default=None, repr=False)
    groq_api_key: str | None = field(default=None, repr=False)
    gemini_models: tuple[str, ...] = ()
    groq_models: tuple[str, ...] = ()
    provider_order: tuple[str, ...] = ("gemini", "groq")
    llm_max_attempts_per_thread: int = 3  # hard cap on provider calls per thread; typical is 1 (brief: avg <= 3)
    llm_attempt_timeout_s: float = 15.0  # hard wall clock per provider call (benchmark p50 ~1.6 s)
    llm_min_attempt_s: float = 3.0  # do not start a provider call with less time than this left
    availability_reserve_s: float = 10.0  # kept after the LLM step for the slot check
    provider_wait_s: float = 4.0  # max wait for a provider concurrency slot before skipping it
    gemini_concurrency: int = 2
    groq_concurrency: int = 2
    breaker_threshold: int = 3
    breaker_base_s: float = 30.0
    breaker_max_s: float = 300.0

    # ---- Admission control / concurrency ----
    max_concurrent_threads: int = 8
    max_queued_threads: int = 32
    queue_wait_s: float = 20.0
    lock_wait_s: float = 20.0

    def validate(self) -> "Settings":
        parts = urlsplit(self.mock_tools_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ConfigError("MOCK_TOOLS_URL must be an http(s) URL with a host")
        if parts.path not in ("", "/") or parts.query or parts.fragment:
            raise ConfigError("MOCK_TOOLS_URL must not contain a path, query or fragment")
        if not 0 < self.ticket_reserve_s < self.request_deadline_s:
            raise ConfigError("TICKET_RESERVE_S must be positive and below REQUEST_DEADLINE_S")
        needed = self.ticket_policy.worst_case_s(self.ticket_guaranteed_attempts)
        if self.ticket_reserve_s < needed:
            raise ConfigError(
                f"TICKET_RESERVE_S={self.ticket_reserve_s} cannot hold "
                f"{self.ticket_guaranteed_attempts} worst-case create_ticket attempts ({needed:.1f}s)")
        if self.slot_range_end < self.slot_range_start:
            raise ConfigError("slot range end precedes start")
        if self.llm_max_attempts_per_thread < 0 or self.llm_max_attempts_per_thread > 3:
            raise ConfigError("LLM_MAX_ATTEMPTS_PER_THREAD must be between 0 and 3")
        if min(self.max_concurrent_threads, self.gemini_concurrency, self.groq_concurrency) < 1:
            raise ConfigError("concurrency limits must be >= 1")
        if self.max_queued_threads < 0:
            raise ConfigError("MAX_QUEUED_THREADS must be >= 0")
        unknown = set(self.provider_order) - {"gemini", "groq"}
        if unknown:
            raise ConfigError(f"unknown providers in LLM_PROVIDER_ORDER: {sorted(unknown)}")
        return self

    @property
    def llm_enabled(self) -> bool:
        return any(self.models_for(p) and self.key_for(p) for p in self.provider_order)

    def key_for(self, provider: str) -> str | None:
        return {"gemini": self.gemini_api_key, "groq": self.groq_api_key}.get(provider)

    def models_for(self, provider: str) -> tuple[str, ...]:
        return {"gemini": self.gemini_models, "groq": self.groq_models}.get(provider, ())


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw in (None, ""):
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number") from exc


def _env_str(name: str) -> str | None:
    raw = os.getenv(name)
    return raw.strip() if raw and raw.strip() else None


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw in (None, ""):
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer") from exc


def _env_list(name: str) -> tuple[str, ...]:
    raw = _env_str(name)
    return tuple(x.strip() for x in raw.split(",") if x.strip()) if raw else ()


def resolve_llm_routing(env_provider: str | None, env_model: str | None, env_key: str | None,
                        gemini_key: str | None, groq_key: str | None, gemini_models: tuple[str, ...],
                        groq_models: tuple[str, ...], order: tuple[str, ...]) -> dict:
    """Merge the assignment contract (LLM_PROVIDER/LLM_MODEL/LLM_API_KEY, which graders set) with
    the Servix multi-provider variables. The contract's provider/model always goes first."""
    from .llm.catalog import DEFAULT_GEMINI_MODELS, DEFAULT_GROQ_MODELS

    keys = {"gemini": gemini_key, "groq": groq_key}
    models = {"gemini": gemini_models or DEFAULT_GEMINI_MODELS, "groq": groq_models or DEFAULT_GROQ_MODELS}
    prov = (env_provider or "").lower() or None
    if prov is not None and prov not in keys:
        raise ConfigError("LLM_PROVIDER must be 'gemini' or 'groq'")
    if prov:
        if env_key and not keys[prov]:
            keys[prov] = env_key
        if env_model:
            models[prov] = (env_model, *[m for m in models[prov] if m != env_model])
        order = (prov, *[p for p in order if p != prov])
    return {"gemini_api_key": keys["gemini"], "groq_api_key": keys["groq"], "gemini_models": tuple(models["gemini"]),
            "groq_models": tuple(models["groq"]), "provider_order": tuple(order)}


def load_settings() -> Settings:
    routing = resolve_llm_routing(
        _env_str("LLM_PROVIDER"), _env_str("LLM_MODEL"), _env_str("LLM_API_KEY"),
        _env_str("GEMINI_API_KEY"), _env_str("GROQ_API_KEY"),
        _env_list("GEMINI_MODEL_PRIORITY"), _env_list("GROQ_MODEL_PRIORITY"),
        _env_list("LLM_PROVIDER_ORDER") or ("gemini", "groq"))
    return Settings(
        mock_tools_url=(_env_str("MOCK_TOOLS_URL") or "http://localhost:8081").rstrip("/"),
        llm_provider=_env_str("LLM_PROVIDER"),
        llm_model=_env_str("LLM_MODEL"),
        llm_api_key=_env_str("LLM_API_KEY"),
        request_deadline_s=_env_float("REQUEST_DEADLINE_S", 90.0),
        ticket_reserve_s=_env_float("TICKET_RESERVE_S", 30.0),
        llm_max_attempts_per_thread=_env_int("LLM_MAX_ATTEMPTS_PER_THREAD", 3),
        max_concurrent_threads=_env_int("MAX_CONCURRENT_THREADS", 8),
        max_queued_threads=_env_int("MAX_QUEUED_THREADS", 32),
        gemini_concurrency=_env_int("GEMINI_CONCURRENCY", 2),
        groq_concurrency=_env_int("GROQ_CONCURRENCY", 2),
        **routing,
    ).validate()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
