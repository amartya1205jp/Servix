"""Provider-neutral types shared by the adapters and the router."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class FailureKind(str, Enum):
    RATE_RPM = "rate_rpm"  # per-minute request limit (temporary)
    RATE_TPM = "rate_tpm"  # per-minute token limit (temporary)
    QUOTA_DAILY = "quota_daily"  # requests/tokens per day exhausted
    PROVIDER_LIMIT = "provider_limit"  # limit/capacity applying to the whole provider/account
    AUTH = "auth"  # invalid/missing/revoked credentials (configuration)
    PERMISSION = "permission"  # account not allowed (e.g. free-tier verification) (configuration)
    MODEL_UNAVAILABLE = "model_unavailable"  # unknown/decommissioned/not on this tier (configuration)
    BAD_REQUEST = "bad_request"  # request rejected for this model (e.g. unsupported parameter)
    REQUEST_TOO_LARGE = "request_too_large"  # this request can never fit this model's limits
    TRANSIENT = "transient"  # 5xx, overload, timeout, network
    INVALID_OUTPUT = "invalid_output"  # 200 but no/invalid JSON or schema violation


# Which kinds say something about the model/provider state (vs this one request).
CONFIG_KINDS = frozenset({FailureKind.AUTH, FailureKind.PERMISSION, FailureKind.MODEL_UNAVAILABLE,
                          FailureKind.BAD_REQUEST})


class LLMFailure(Exception):
    def __init__(self, kind: FailureKind, *, scope: str = "model", retry_after_s: Optional[float] = None,
                 status: Optional[int] = None, detail: str = "", prompt_tokens: int = 0,
                 completion_tokens: int = 0) -> None:
        self.kind = kind
        self.scope = scope  # "model" | "provider"
        self.retry_after_s = retry_after_s
        self.status = status
        self.detail = detail[:200]  # never includes prompt text or keys
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        super().__init__(f"{kind.value} ({scope}) status={status} {self.detail}")


@dataclass(frozen=True)
class LLMRequest:
    system: str
    user: str
    schema: dict[str, Any]
    schema_name: str = "servix_extraction"
    max_output_tokens: int = 1200


@dataclass
class RateLimitInfo:
    """Proactive limit hints from response headers (Groq documents these; Gemini does not)."""

    remaining_requests: Optional[int] = None  # Groq: per day
    remaining_tokens: Optional[int] = None  # Groq: per minute
    reset_requests_s: Optional[float] = None
    reset_tokens_s: Optional[float] = None


@dataclass
class LLMResult:
    provider: str
    model: str
    data: dict[str, Any]
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    rate: RateLimitInfo = field(default_factory=RateLimitInfo)


@dataclass
class AttemptRecord:
    provider: str
    model: str
    outcome: str  # "ok" or a FailureKind value
    status: Optional[int]
    latency_ms: int
    prompt_tokens: int = 0
    completion_tokens: int = 0
