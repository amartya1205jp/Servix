"""Process-local admission control, per-thread locks and runtime metrics.

All of this coordinates ONE process. With a single Railway replica (the deployment decision) that is
sufficient; with several replicas these semaphores and locks would NOT coordinate across processes
(duplicate tickets would still be prevented by the tool server's idempotency key, but capacity
limits would multiply). See docs/PLAN.md.
"""
from __future__ import annotations

import asyncio
import time
from collections import Counter
from contextlib import asynccontextmanager
from typing import AsyncIterator

from .deadline import Deadline


class Overloaded(Exception):
    """Admission refused: capacity and queue are full, or the queue wait would break the deadline."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class ThreadBusy(Exception):
    """Another request for the same thread_id held the lock longer than the bounded wait."""


class Metrics:
    def __init__(self) -> None:
        self.counters: Counter[str] = Counter()
        self.peak_active = 0
        self.peak_waiting = 0
        self.started = time.time()

    def inc(self, name: str, n: int = 1) -> None:
        self.counters[name] += n


class AdmissionController:
    """At most ``max_active`` threads are processed concurrently; at most ``max_waiting`` wait.

    Waiting is bounded by ``queue_wait_s`` and by the request deadline (minus what processing needs),
    so the queue can never hold a request past the point where it could still complete safely.
    """

    def __init__(self, max_active: int, max_waiting: int, queue_wait_s: float, metrics: Metrics) -> None:
        self._sem = asyncio.Semaphore(max_active)
        self.max_active, self.max_waiting, self.queue_wait_s = max_active, max_waiting, queue_wait_s
        self.active = 0
        self.waiting = 0
        self._m = metrics

    @asynccontextmanager
    async def admit(self, deadline: Deadline, min_processing_s: float) -> AsyncIterator[float]:
        t0 = time.perf_counter()
        if self._sem.locked():
            if self.waiting >= self.max_waiting:
                self._m.inc("rejected_queue_full")
                raise Overloaded("queue_full")
            budget = min(self.queue_wait_s, deadline.remaining() - min_processing_s)
            if budget <= 0:
                self._m.inc("rejected_no_time")
                raise Overloaded("no_time_to_wait")
            self.waiting += 1
            self._m.peak_waiting = max(self._m.peak_waiting, self.waiting)
            try:
                await asyncio.wait_for(self._sem.acquire(), timeout=budget)
            except (asyncio.TimeoutError, TimeoutError):
                self._m.inc("rejected_queue_timeout")
                raise Overloaded("queue_wait_timeout")
            finally:
                self.waiting -= 1
        else:
            await self._sem.acquire()
        waited = time.perf_counter() - t0
        self.active += 1
        self._m.peak_active = max(self._m.peak_active, self.active)
        self._m.inc("admitted")
        try:
            yield waited
        finally:
            self.active -= 1
            self._sem.release()


class KeyedLocks:
    """Serialises concurrent requests for the same thread_id inside this process, with a bounded
    wait. Cross-process duplicate protection comes from the tool server's idempotency key."""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}
        self._users: Counter[str] = Counter()

    @asynccontextmanager
    async def hold(self, key: str, timeout_s: float) -> AsyncIterator[None]:
        lock = self._locks.setdefault(key, asyncio.Lock())
        self._users[key] += 1
        try:
            try:
                await asyncio.wait_for(lock.acquire(), timeout=max(0.0, timeout_s))
            except (asyncio.TimeoutError, TimeoutError):
                raise ThreadBusy(key)
            try:
                yield
            finally:
                lock.release()
        finally:
            self._users[key] -= 1
            if self._users[key] <= 0:
                self._users.pop(key, None)
                if not lock.locked():
                    self._locks.pop(key, None)
