"""Per-user rate limits, through the real get_current_user dependency.

Only token verification and the database are stubbed, so these fail if the
limiter is configured but not wired into requests.
"""
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

READS = 5
WRITES = 2


def _as(user: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {user}"}


@pytest.fixture
def clock(monkeypatch):
    """A clock the test moves by hand; `limits` and app.rate_limit both read time.time."""

    class Clock:
        now = 1_800_000_000.0

    monkeypatch.setattr("time.time", lambda: Clock.now)
    return Clock


@pytest.fixture
def db():
    async def execute(statement, params=None):
        user = MagicMock(id=uuid.uuid4(), role="member")
        result = MagicMock()
        result.scalars.return_value.first.return_value = user
        return result

    session = AsyncMock()
    session.execute = AsyncMock(side_effect=execute)
    session.expunge = MagicMock()
    session.in_transaction = MagicMock(return_value=True)
    return session


@pytest.fixture
async def limited_client(monkeypatch, db, clock):
    from app.config import settings
    from app.deps import get_current_user, get_db
    from app.main import create_app

    async def verify_token(token):
        return {"sub": token, "email": f"{token}@example.com"}

    monkeypatch.setattr("app.deps.verify_token", verify_token)
    monkeypatch.setattr(settings, "RATE_LIMIT_READS_PER_MINUTE", READS)
    monkeypatch.setattr(settings, "RATE_LIMIT_WRITES_PER_MINUTE", WRITES)

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db

    # A cheap route behind the real auth dependency.
    @app.api_route("/probe", methods=["GET", "POST", "PATCH", "DELETE"])
    async def probe(user=Depends(get_current_user)):
        return {}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def _statuses(client, method, user, count, path="/probe"):
    return [(await client.request(method, path, headers=_as(user))).status_code for _ in range(count)]


async def test_reads_over_limit_return_429_with_retry_after(limited_client, clock):
    assert await _statuses(limited_client, "GET", "alice", READS) == [200] * READS

    clock.now += 20
    response = await limited_client.get("/probe", headers=_as("alice"))
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "40"
    assert response.json() == {"detail": f"Rate limit exceeded: {READS} reads per minute"}


async def test_write_methods_share_one_budget_separate_from_reads(limited_client):
    assert await _statuses(limited_client, "POST", "alice", 1) == [200]
    assert await _statuses(limited_client, "PATCH", "alice", 1) == [200]
    assert await _statuses(limited_client, "DELETE", "alice", 1) == [429]
    assert await _statuses(limited_client, "GET", "alice", 1) == [200]


async def test_limit_is_per_user(limited_client):
    assert (await _statuses(limited_client, "GET", "alice", READS + 1))[-1] == 429
    assert await _statuses(limited_client, "GET", "bob", 1) == [200]


async def test_window_slides(limited_client, clock):
    """Budget returns as each request ages out, not all at once on the minute."""
    await _statuses(limited_client, "GET", "alice", 1)
    clock.now += 30
    await _statuses(limited_client, "GET", "alice", READS - 1)
    clock.now += 31
    assert await _statuses(limited_client, "GET", "alice", 2) == [200, 429]


async def test_every_v1_route_is_limited(limited_client):
    """A route that skips get_current_user would also skip the limit."""
    app = limited_client._transport.app
    await _statuses(limited_client, "GET", "alice", READS)
    await _statuses(limited_client, "POST", "alice", WRITES)

    checked = 0
    for route in app.routes:
        if not route.path.startswith("/v1"):
            continue
        path = route.path.replace("{", "").replace("}", "")
        for method in route.methods:
            assert await _statuses(limited_client, method, "alice", 1, path) == [429], (method, path)
            checked += 1
    assert checked


async def test_throttled_request_does_not_query_the_database(limited_client, db):
    await _statuses(limited_client, "GET", "alice", READS)
    db.execute.reset_mock()
    assert await _statuses(limited_client, "GET", "alice", 1) == [429]
    db.execute.assert_not_awaited()


async def test_health_is_exempt(limited_client):
    for path in ("/healthz", "/readyz"):
        assert await _statuses(limited_client, "GET", "alice", READS + 5, path) == [200] * (READS + 5)


async def test_browser_can_read_retry_after(limited_client):
    await _statuses(limited_client, "GET", "alice", READS)
    response = await limited_client.get(
        "/probe", headers={**_as("alice"), "Origin": "http://localhost:5173"}
    )
    assert response.status_code == 429
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert response.headers["Access-Control-Expose-Headers"] == "Retry-After"


def test_limits_default_to_spec_and_read_env(monkeypatch):
    from app.config import Settings

    defaults = Settings(_env_file=None)
    assert (defaults.RATE_LIMIT_READS_PER_MINUTE, defaults.RATE_LIMIT_WRITES_PER_MINUTE) == (600, 60)

    monkeypatch.setenv("RATE_LIMIT_READS_PER_MINUTE", "10")
    monkeypatch.setenv("RATE_LIMIT_WRITES_PER_MINUTE", "3")
    custom = Settings(_env_file=None)
    assert (custom.RATE_LIMIT_READS_PER_MINUTE, custom.RATE_LIMIT_WRITES_PER_MINUTE) == (10, 3)

    monkeypatch.setenv("RATE_LIMIT_READS_PER_MINUTE", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
