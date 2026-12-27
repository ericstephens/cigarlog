"""Per-user request rate limits (spec NFR-X7).

Called from get_current_user, not from middleware: the user is only known once
the token has been verified, and behind the ALB every client shares the load
balancer's IP.

Counters live in process memory. That works for the single uvicorn worker and
single ECS task we run, with two limits: counts reset on restart, and old and
new tasks count separately while a deploy overlaps. Before scaling out, move to
shared storage (`limits` supports Redis); that also drops idle users' keys,
which MemoryStorage keeps until restart.
"""
import math
import time

from fastapi import HTTPException, Request
from limits import RateLimitItemPerMinute
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter

_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class UserRateLimiter:
    """Sliding one-minute window per user, with separate read and write budgets."""

    def __init__(self, reads_per_minute: int, writes_per_minute: int) -> None:
        self._reads = RateLimitItemPerMinute(reads_per_minute)
        self._writes = RateLimitItemPerMinute(writes_per_minute)
        self._limiter = MovingWindowRateLimiter(MemoryStorage())

    def check(self, method: str, sub: str) -> None:
        """Count one request. Raises HTTPException(429) if the user is over the limit."""
        if method in _READ_METHODS:
            kind, limit = "read", self._reads
        else:
            kind, limit = "write", self._writes

        if self._limiter.hit(limit, kind, sub):
            return

        reset_at = self._limiter.get_window_stats(limit, kind, sub).reset_time
        retry_after = max(1, math.ceil(reset_at - time.time()))
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded: {limit.amount} {kind}s per minute",
            headers={"Retry-After": str(retry_after)},
        )


def enforce_rate_limit(request: Request, sub: str) -> None:
    """Apply the app's limiter to this request. `sub` must come from a verified token."""
    request.app.state.rate_limiter.check(request.method, sub)
