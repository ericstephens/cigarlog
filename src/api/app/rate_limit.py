"""Request rate limits: per user (spec NFR-X7) and per client IP.

The user limit is called from get_current_user, not from middleware: the user is
only known once the token has been verified.

The IP limit is middleware and counts every request except /healthz, so it also
covers requests that never reach the user limit: bad tokens, malformed bodies
and /readyz. It is higher than one user's full budget because people can share
an IP.

Counters live in process memory. That works for the single uvicorn worker and
single ECS task we run, with two limits: counts reset on restart, and old and
new tasks count separately while a deploy overlaps. Before scaling out, move to
shared storage (`limits` supports Redis); that also drops idle users' keys,
which MemoryStorage keeps until restart.
"""
import ipaddress
import math
import time

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from limits import RateLimitItemPerMinute
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter, MovingWindowRateLimiter
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _retry_after(reset_at: float) -> dict[str, str]:
    return {"Retry-After": str(max(1, math.ceil(reset_at - time.time())))}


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
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded: {limit.amount} {kind}s per minute",
            headers=_retry_after(reset_at),
        )


def enforce_rate_limit(request: Request, sub: str) -> None:
    """Apply the app's limiter to this request. `sub` must come from a verified token."""
    request.app.state.rate_limiter.check(request.method, sub)


def client_ip(scope: Scope, trusted_proxies: int) -> str:
    """The client's address, as seen by the outermost proxy we run.

    Each proxy appends the address it received the request from, so only the last
    `trusted_proxies` entries of X-Forwarded-For are ours. Anything before them
    was sent by the client and can be forged.
    """
    peer = scope["client"][0] if scope.get("client") else "unknown"
    if trusted_proxies == 0:
        return peer
    forwarded = ",".join(Headers(scope=scope).getlist("x-forwarded-for")).split(",")
    if len(forwarded) < trusted_proxies:
        return peer
    address = forwarded[-trusted_proxies].strip()
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return peer
    if ip.version == 6:
        # One IPv6 customer gets at least a /64, so count it as one client.
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


class IPRateLimitMiddleware:
    """Fixed one-minute window per client IP.

    Fixed, not sliding: anyone can create keys here, and MemoryStorage deletes
    expired counters but keeps sliding-window keys forever.
    """

    def __init__(self, app: ASGIApp, requests_per_minute: int, trusted_proxies: int) -> None:
        self.app = app
        self._limit = RateLimitItemPerMinute(requests_per_minute)
        self._trusted_proxies = trusted_proxies
        self._limiter = FixedWindowRateLimiter(MemoryStorage())

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == "/healthz":
            await self.app(scope, receive, send)
            return

        ip = client_ip(scope, self._trusted_proxies)
        if self._limiter.hit(self._limit, ip):
            await self.app(scope, receive, send)
            return

        reset_at = self._limiter.get_window_stats(self._limit, ip).reset_time
        response = JSONResponse(
            {"detail": f"Rate limit exceeded: {self._limit.amount} requests per minute from one address"},
            status_code=429,
            headers=_retry_after(reset_at),
        )
        await response(scope, receive, send)
