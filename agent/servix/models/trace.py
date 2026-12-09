"""Internal processing trace.

Never part of the graded /process response. It records what the agent did and why (tool attempts,
evidence for safety decisions, degraded-mode reasons) and will feed the cockpit in Step 4.
It holds no phone numbers; evidence quotes are exact substrings of customer messages.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional


@dataclass
class ToolAttempt:
    operation: str  # customer_lookup | slot_availability | create_ticket
    attempt: int
    status_code: Optional[int]  # None for transport errors / timeouts
    outcome: str  # ok | not_found | retryable | rejected | conflict | timeout | transport_error
    latency_ms: int


@dataclass
class Evidence:
    field: str  # e.g. escalation.legal_threat, injection, intent
    message_id: str
    quote: str  # exact substring of that message's text


@dataclass
class Trace:
    thread_id: str
    mode: str = "rules_fallback"  # Step 2 adds "llm"
    tool_attempts: list[ToolAttempt] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    needs_human_reasons: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)  # error codes only, never raw messages
    identity_method: Optional[str] = None  # phone | reg | None
    idempotency_key: Optional[str] = None
    ticket_replayed: bool = False
    latency_ms: Optional[int] = None
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    llm_attempts: list[dict[str, Any]] = field(default_factory=list)  # every provider call, incl. failures
    llm_skipped: list[str] = field(default_factory=list)  # candidates skipped without a call
    queue_wait_ms: Optional[int] = None
    # Plain-language basis for derived fields (urgency, vehicle, slot), for the cockpit evidence panel.
    notes: dict[str, str] = field(default_factory=dict)

    @property
    def http_requests(self) -> int:
        return len(self.tool_attempts)

    def requests_for(self, operation: str) -> int:
        return sum(1 for a in self.tool_attempts if a.operation == operation)

    def add_reason(self, reason: str) -> None:
        if reason not in self.needs_human_reasons:
            self.needs_human_reasons.append(reason)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["http_requests"] = self.http_requests
        return d
