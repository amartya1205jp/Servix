"""Sliding-window rate limiter for the PUBLIC cockpit endpoints (/api/*) only.

POST /process (the grading contract) is deliberately not subject to these limits.
Client identity: first X-Forwarded-For hop when present (Vercel → Railway adds it), else the
socket peer. XFF can be spoofed, so this is abuse damping for a demo, not authentication; the
global demo-processing concurrency limit is the hard protection for the LLM quota.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Request


def client_key(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()[:64]
    return request.client.host if request.client else "unknown"


class SlidingWindow:
    def __init__(self, limit: int, window_s: float, max_keys: int = 10_000) -> None:
        self.limit, self.window_s, self.max_keys = limit, window_s, max_keys
        self._hits: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str) -> tuple[bool, float]:
        now = time.monotonic()
        q = self._hits[key]
        while q and now - q[0] > self.window_s:
            q.popleft()
        if len(q) >= self.limit:
            return False, max(1.0, self.window_s - (now - q[0]))
        q.append(now)
        if len(self._hits) > self.max_keys:  # bounded memory: drop idle keys
            for k in [k for k, v in self._hits.items() if not v][:1000]:
                self._hits.pop(k, None)
        return True, 0.0
