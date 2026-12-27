"""Per-IP rate limit on requests that never reach the per-user limit."""
import pytest
from httpx import ASGITransport, AsyncClient

from app.rate_limit import client_ip

LIMIT = 3


@pytest.fixture
def make_client(monkeypatch):
    from app.config import settings
    from app.main import create_app

    def make(trusted_proxies: int = 0) -> AsyncClient:
        monkeypatch.setattr(settings, "RATE_LIMIT_IP_REQUESTS_PER_MINUTE", LIMIT)
        monkeypatch.setattr(settings, "TRUSTED_PROXIES", trusted_proxies)
        return AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test")

    return make


async def _statuses(client, count, method="GET", path="/v1/brands", **kwargs):
    return [(await client.request(method, path, **kwargs)).status_code for _ in range(count)]


async def test_requests_without_a_token_are_limited(make_client):
    async with make_client() as client:
        assert await _statuses(client, LIMIT + 1) == [401] * LIMIT + [429]
        response = await client.get("/v1/brands", headers={"Origin": "http://localhost:5173"})
    assert 1 <= int(response.headers["Retry-After"]) <= 60
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


async def test_malformed_json_is_limited(make_client):
    async with make_client() as client:
        statuses = await _statuses(
            client, LIMIT + 1, "POST", content=b"{", headers={"Content-Type": "application/json"}
        )
    assert statuses == [422] * LIMIT + [429]


async def test_readyz_is_limited_and_healthz_is_not(make_client):
    async with make_client() as client:
        assert await _statuses(client, LIMIT + 5, path="/healthz") == [200] * (LIMIT + 5)
        assert (await _statuses(client, LIMIT + 1, path="/readyz"))[-1] == 429
        assert await _statuses(client, 1, path="/healthz") == [200]


async def test_clients_behind_the_proxy_have_separate_budgets(make_client):
    async with make_client(trusted_proxies=1) as client:
        first = await _statuses(client, LIMIT + 1, headers={"X-Forwarded-For": "203.0.113.1"})
        second = await _statuses(client, 1, headers={"X-Forwarded-For": "203.0.113.2"})
    assert (first[-1], second) == (429, [401])


async def test_forged_forwarded_for_does_not_reset_the_budget(make_client):
    async with make_client(trusted_proxies=1) as client:
        statuses = [
            (await client.get("/v1/brands", headers={"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.1"})).status_code
            for i in range(LIMIT + 1)
        ]
    assert statuses[-1] == 429


@pytest.mark.parametrize(
    ("proxies", "header", "expected"),
    [
        (0, "203.0.113.1", "10.0.0.9"),  # no proxy: ignore the header
        (1, None, "10.0.0.9"),
        (1, "203.0.113.1", "203.0.113.1"),
        (1, "1.1.1.1, 203.0.113.1", "203.0.113.1"),
        (2, "1.1.1.1, 203.0.113.1, 10.1.1.1", "203.0.113.1"),
        (2, "203.0.113.1", "10.0.0.9"),  # fewer entries than proxies
        (1, "junk", "10.0.0.9"),
        (1, "2001:db8:1:2:3::4", "2001:db8:1:2::/64"),
    ],
)
def test_client_ip(proxies, header, expected):
    headers = [(b"x-forwarded-for", header.encode())] if header else []
    assert client_ip({"type": "http", "client": ("10.0.0.9", 1), "headers": headers}, proxies) == expected
