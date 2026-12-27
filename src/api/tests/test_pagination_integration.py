"""Integration: list endpoints page through real rows as cigarlog_app.

The router unit tests mock the session, so they never run the cursor SQL.
Skipped when Postgres is unreachable or the test DB isn't migrated (run
./manage.sh test:db first).
"""
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

APP_TEST_DB_URL = os.environ.get(
    "APP_TEST_DB_URL",
    "postgresql+asyncpg://cigarlog_app:CHANGE_ME@127.0.0.1:5433/cigarlog_test_db",
)


@pytest.fixture()
async def client(app):
    from app.deps import get_db

    engine = create_async_engine(APP_TEST_DB_URL)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 'app_login_upsert'::regproc"))
    except Exception as exc:  # unreachable, or migrations not applied
        await engine.dispose()
        msg = f"test DB not available as cigarlog_app: {exc}"
        if os.environ.get("REQUIRE_DB"):  # CI: a skipped integration test is a failure
            pytest.fail(msg)
        pytest.skip(msg)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    await engine.dispose()


@pytest.mark.integration
async def test_paging_returns_every_row_once(client, mock_user):
    mock_user.role = "admin"
    # Vitola names aren't unique, so equal names exercise the id tie-break.
    tag = uuid.uuid4().hex
    created = []
    for name in (f"{tag}-a", f"{tag}-b", f"{tag}-b", f"{tag}-b", f"{tag}-c"):
        response = await client.post("/v1/vitolas", json={"name": name})
        assert response.status_code == 201, response.text
        created.append(response.json()["id"])

    try:
        seen, cursor = [], None
        while True:
            params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
            response = await client.get("/v1/vitolas", params=params)
            assert response.status_code == 200, response.text
            body = response.json()
            assert len(body["items"]) <= 2
            seen += [v["id"] for v in body["items"] if v["name"].startswith(tag)]
            cursor = body["next_cursor"]
            if cursor is None:
                break
        assert sorted(seen) == sorted(created)
    finally:
        for vitola_id in created:
            await client.delete(f"/v1/vitolas/{vitola_id}")


@pytest.mark.integration
@pytest.mark.parametrize("cursor", ["zzz", "e30=", "WyJhIl0=", "WyJhIiwiYiJd"])
async def test_invalid_cursor_is_a_client_error(client, cursor):
    response = await client.get("/v1/vitolas", params={"cursor": cursor})
    assert response.status_code == 400
