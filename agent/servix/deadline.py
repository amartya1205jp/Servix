"""A shared absolute deadline for one request.

All network work for a thread receives a ``Deadline`` instead of its own independent timeout, so
the sum of retries can never exceed the request budget. ``reserve()`` carves out time for a later
step (create_ticket) that earlier steps are not allowed to consume.
"""
from __future__ import annotations

import time
from typing import Callable

Clock = Callable[[], float]


class Deadline:
    __slots__ = ("_end", "_clock")

    def __init__(self, end: float, clock: Clock = time.monotonic) -> None:
        self._end = end
        self._clock = clock

    @classmethod
    def after(cls, seconds: float, clock: Clock = time.monotonic) -> "Deadline":
        return cls(clock() + seconds, clock)

    @property
    def end(self) -> float:
        return self._end

    def remaining(self) -> float:
        return max(0.0, self._end - self._clock())

    def expired(self) -> bool:
        return self.remaining() <= 0.0

    def reserve(self, seconds: float) -> "Deadline":
        """A deadline that ends ``seconds`` before this one (never later than this one)."""
        return Deadline(self._end - max(0.0, seconds), self._clock)
