"""Client-side sliding-window rate limiter.

Riot enforces limits per routing value (e.g. `na1` and `americas` are counted separately),
so the client keeps one limiter per host. Defaults match a development key; the server's
429 + Retry-After is still honoured as the source of truth.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable, Sequence

# (max requests, window in seconds)
DEV_KEY_LIMITS: tuple[tuple[int, float], ...] = ((20, 1.0), (100, 120.0))


class RateLimiter:
    def __init__(
        self,
        limits: Sequence[tuple[int, float]] = DEV_KEY_LIMITS,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        safety_margin: float = 0.05,
    ) -> None:
        self.limits = [(int(n), float(w)) for n, w in limits]
        self._clock = clock
        self._sleep = sleep
        self._margin = safety_margin
        self._history: deque[float] = deque()
        self._longest = max(w for _, w in self.limits)

    def _wait_needed(self, now: float) -> float:
        while self._history and now - self._history[0] >= self._longest:
            self._history.popleft()
        wait = 0.0
        for max_requests, window in self.limits:
            recent = [t for t in self._history if now - t < window]
            if len(recent) >= max_requests:
                oldest_in_window = recent[-max_requests]
                wait = max(wait, oldest_in_window + window - now + self._margin)
        return wait

    def acquire(self) -> None:
        """Block until a request may be sent, then record it."""
        while True:
            now = self._clock()
            wait = self._wait_needed(now)
            if wait <= 0:
                self._history.append(now)
                return
            self._sleep(wait)

    def pause(self, seconds: float) -> None:
        """Back off after the server answered 429."""
        self._sleep(max(0.0, seconds))
