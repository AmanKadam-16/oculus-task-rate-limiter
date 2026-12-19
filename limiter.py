"""Starter token-bucket rate limiter for the Oculus Async Systems interview task."""

from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class RateLimitResult:
    allowed: bool
    remaining: int
    retry_after: float | None = None


@dataclass
class _Bucket:
    tokens: float
    last_refill: float


class TokenBucketRateLimiter:
    """Naive in-memory token-bucket rate limiter.

    NOTE: Baseline implementation passes single-request happy-path checks,
    but lacks an injectable monotonic clock, concurrency safety, proper
    Retry-After rounding, and stale-bucket cleanup.
    """

    def __init__(self, refill_rate: float = 2.0, burst_capacity: int = 5) -> None:
        self.refill_rate = refill_rate
        self.burst_capacity = burst_capacity
        self._buckets: dict[str, _Bucket] = {}

    async def allow(self, client_id: str) -> RateLimitResult:
        now = time.time()
        bucket = self._buckets.get(client_id)
        if bucket is None:
            bucket = _Bucket(tokens=float(self.burst_capacity), last_refill=now)
            self._buckets[client_id] = bucket

        elapsed = now - bucket.last_refill
        if elapsed > 0:
            bucket.tokens = min(
                float(self.burst_capacity),
                bucket.tokens + elapsed * self.refill_rate,
            )
            bucket.last_refill = now

        if bucket.tokens >= 1.0:
            bucket.tokens -= 1.0
            return RateLimitResult(allowed=True, remaining=int(bucket.tokens))

        needed = 1.0 - bucket.tokens
        retry_after = needed / self.refill_rate if self.refill_rate > 0 else 1.0
        return RateLimitResult(allowed=False, remaining=0, retry_after=retry_after)
