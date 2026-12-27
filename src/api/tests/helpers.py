"""Helpers shared by test modules."""
from fastapi import FastAPI, Request

from app.rate_limit import UserRateLimiter


def make_request(method: str = "GET") -> Request:
    """A bare request, for calling get_current_user directly."""
    app = FastAPI()
    app.state.rate_limiter = UserRateLimiter(reads_per_minute=600, writes_per_minute=60)
    return Request({"type": "http", "method": method, "path": "/", "headers": [], "app": app})
