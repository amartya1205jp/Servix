"""Tool-layer exceptions. Business outcomes (404 not found, closed day) are return values, not errors."""
from __future__ import annotations


class ToolError(Exception):
    """Base class. ``code`` is a short machine-readable identifier safe to log."""

    code = "tool_error"

    def __init__(self, operation: str, detail: str = "") -> None:
        self.operation = operation
        self.detail = detail
        super().__init__(f"{operation}: {self.code}{(' - ' + detail) if detail else ''}")


class InvalidToolArgument(ToolError, ValueError):
    """Rejected locally before any HTTP request (backend-side argument validation)."""

    code = "invalid_argument"


class ToolUnavailable(ToolError):
    """Transient failures persisted until the attempt limit or the shared deadline ran out."""

    code = "unavailable"


class ToolRejected(ToolError):
    """A non-retryable client error (e.g. HTTP 400) or a malformed response."""

    code = "rejected"


class SlotFull(ToolError):
    """create_ticket returned 409: the slot filled up. Nothing was committed."""

    code = "slot_full"


class UnknownSlot(ToolError):
    """create_ticket returned 404 for the slot id. Nothing was committed."""

    code = "unknown_slot"
