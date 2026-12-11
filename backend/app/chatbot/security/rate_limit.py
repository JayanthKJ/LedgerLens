"""Thread-safe in-memory sliding-window rate limiter for chatbot endpoints."""

from __future__ import annotations

from collections import deque
from threading import Lock
import time


class ChatRateLimitError(Exception):
    """Raised with HTTP 429 when caller exceeds allowed request rate."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("Too many requests. Please slow down and try again shortly.")
        self.code = "RATE_LIMITED"
        self.message = "Too many requests. Please slow down and try again shortly."
        self.status_code = 429
        self.retry_after_seconds = max(1, retry_after_seconds)


class SlidingWindowRateLimiter:
    """Per-principal sliding window rate limiter safe across FastAPI worker threads."""

    def __init__(self, *, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max(1, max_requests)
        self.window_seconds = max(1, window_seconds)
        self._buckets: dict[str, deque[float]] = {}
        self._lock = Lock()

    def check_and_record(self, key: str, *, now: float | None = None) -> None:
        ts = now if now is not None else time.monotonic()
        cutoff = ts - self.window_seconds
        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = int(max(1.0, bucket[0] + self.window_seconds - ts))
                raise ChatRateLimitError(retry_after)
            bucket.append(ts)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
