"""In-memory sliding-window rate limiter. Swap this for Redis when billing lands."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass


@dataclass
class RateDecision:
    allowed: bool
    limit: int
    remaining: int
    retry_after: float


class SlidingWindowLimiter:
    def __init__(self, default_limit: int, window_seconds: float = 60.0) -> None:
        self.default_limit = max(1, default_limit)
        self.window_seconds = window_seconds
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str, limit: int | None = None) -> RateDecision:
        cap = self.default_limit if limit is None else max(1, limit)
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            hits = [stamp for stamp in self._hits.get(key, []) if stamp > cutoff]
            if len(hits) >= cap:
                retry_after = max(0.0, self.window_seconds - (now - hits[0]))
                self._hits[key] = hits
                return RateDecision(False, cap, 0, retry_after)
            hits.append(now)
            self._hits[key] = hits
            remaining = cap - len(hits)
            return RateDecision(True, cap, remaining, 0.0)
