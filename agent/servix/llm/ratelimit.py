"""Parsing of rate-limit hints and a small per-model pacing limiter."""
from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

_DURATION_PART = re.compile(r"(\d+(?:\.\d+)?)(ms|h|m|s)")
_TRY_AGAIN = re.compile(r"(?:try again in|retry in|retry after)\s+((?:\d+(?:\.\d+)?(?:ms|h|m|s))+)", re.I)
PACIFIC = ZoneInfo("America/Los_Angeles")


def parse_duration(raw: Optional[str]) -> Optional[float]:
    """'2m59.56s' -> 179.56, '7.66s' -> 7.66, '500ms' -> 0.5, '37s' -> 37, '12' -> 12."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    try:
        return max(0.0, float(s))
    except ValueError:
        pass
    parts = _DURATION_PART.findall(s)
    if not parts or "".join(n + u for n, u in parts) != s.replace(" ", ""):
        return None
    mult = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}
    return sum(float(n) * mult[u] for n, u in parts)


def duration_in_message(message: str) -> Optional[float]:
    m = _TRY_AGAIN.search(message or "")
    return parse_duration(m.group(1)) if m else None


def seconds_until_pacific_midnight(now: Optional[datetime] = None) -> float:
    """Gemini RPD quotas reset at midnight Pacific time (rate-limits docs)."""
    now = now or datetime.now(PACIFIC)
    now = now.astimezone(PACIFIC)
    nxt = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(60.0, (nxt - now).total_seconds())


class Pacer:
    """Spaces calls to one model at least 60/rpm seconds apart (process-local)."""

    def __init__(self, rpm: Optional[int], clock=time.monotonic) -> None:
        self.interval = 60.0 / rpm if rpm else 0.0
        self._next = 0.0
        self._clock = clock
        self._lock = asyncio.Lock()

    def wait_needed(self) -> float:
        return max(0.0, self._next - self._clock()) if self.interval else 0.0

    async def reserve(self, max_wait: float) -> bool:
        """Reserve the next send slot; wait for it if within ``max_wait``. False = skip this model."""
        if not self.interval:
            return True
        async with self._lock:
            now = self._clock()
            start = max(now, self._next)
            if start - now > max_wait:
                return False
            self._next = start + self.interval
        if start > now:
            await asyncio.sleep(start - now)
        return True
