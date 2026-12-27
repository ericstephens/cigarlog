"""Request body size limit, with and without a Content-Length header."""
import pytest
from fastapi import Request
from httpx import ASGITransport, AsyncClient

LIMIT = 1000
IMPORT_LIMIT = 5000
CHUNK = 100


class ChunkedBody:
    """A body sent without Content-Length. Records how much of it was read."""

    def __init__(self, size: int) -> None:
        self.size = size
        self.sent = 0

    async def __aiter__(self):
        while self.sent < self.size:
            self.sent += CHUNK
            yield b"x" * CHUNK


@pytest.fixture
async def small_limit_client(monkeypatch):
    from app.config import settings
    from app.main import create_app

    monkeypatch.setattr(settings, "MAX_BODY_BYTES", LIMIT)
    monkeypatch.setattr(settings, "MAX_IMPORT_BODY_BYTES", IMPORT_LIMIT)
    app = create_app()

    @app.post("/echo-size")
    @app.post("/v1/imports/echo-size")
    async def echo_size(request: Request):
        return len(await request.body())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_chunked_body_over_limit_is_refused_without_reading_it_all(small_limit_client):
    """Anonymous request to a real route: the body is read before auth."""
    body = ChunkedBody(LIMIT * 100)
    response = await small_limit_client.post(
        "/v1/brands", content=body, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413
    assert response.json() == {"detail": f"Request body too large (max {LIMIT} bytes)"}
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert body.sent == LIMIT + CHUNK


async def test_declared_length_over_limit_is_refused(small_limit_client):
    response = await small_limit_client.post("/v1/brands", content=b"x" * (LIMIT + 1))
    assert response.status_code == 413


@pytest.mark.parametrize("content", [b"x" * LIMIT, ChunkedBody(LIMIT)], ids=["declared", "chunked"])
async def test_body_at_limit_is_accepted(small_limit_client, content):
    response = await small_limit_client.post("/echo-size", content=content)
    assert (response.status_code, response.json()) == (200, LIMIT)


async def test_imports_have_a_higher_limit(small_limit_client):
    path = "/v1/imports/echo-size"
    accepted = await small_limit_client.post(path, content=ChunkedBody(IMPORT_LIMIT))
    assert (accepted.status_code, accepted.json()) == (200, IMPORT_LIMIT)
    refused = await small_limit_client.post(path, content=ChunkedBody(IMPORT_LIMIT + CHUNK))
    assert refused.status_code == 413


def test_default_limits():
    from app.config import Settings

    defaults = Settings(_env_file=None)
    assert (defaults.MAX_BODY_BYTES, defaults.MAX_IMPORT_BODY_BYTES) == (262144, 10485760)
