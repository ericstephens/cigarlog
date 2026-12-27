"""Integration: the RLS identity must survive commits within a request.

Runs the real get_current_user against the test database as cigarlog_app
(the API's role), then commits and keeps querying — exactly what handlers do
(commit, then refresh()). Skipped when Postgres is unreachable or the test DB
isn't migrated (run ./manage.sh test:db first).
"""
import os
import uuid
from unittest.mock import patch

import pytest
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from helpers import make_request

pytestmark = pytest.mark.integration

APP_TEST_DB_URL = os.environ.get(
    "APP_TEST_DB_URL",
    "postgresql+asyncpg://cigarlog_app:CHANGE_ME@127.0.0.1:5433/cigarlog_test_db",
)


@pytest.fixture()
async def session_factory():
    from app.db.session import RLSSession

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

    yield async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        sync_session_class=RLSSession,
        expire_on_commit=False,
        autoflush=False,
    )
    await engine.dispose()


async def _current_identity(db) -> str:
    return (
        await db.execute(text("SELECT current_setting('app.current_user_id', true)"))
    ).scalar()


async def test_identity_survives_commit(session_factory):
    from app.deps import get_current_user

    tag = uuid.uuid4().hex[:10]
    claims = {"sub": f"it-{tag}", "email": f"it-{tag}@example.com"}
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="t")

    async with session_factory() as db:
        with patch("app.deps.verify_token", return_value=claims):
            user = await get_current_user(make_request(), creds, db)

        assert await _current_identity(db) == str(user.id)

        # Handler commits, then keeps using the session.
        await db.commit()
        assert await _current_identity(db) == str(user.id)

        # RLS still lets the user see (only) their own row after the commit.
        rows = (await db.execute(text("SELECT id FROM app_user"))).scalars().all()
        assert rows == [user.id]

        await db.rollback()
        assert await _current_identity(db) == str(user.id)


async def test_fresh_session_has_no_identity(session_factory):
    async with session_factory() as db:
        assert (await _current_identity(db)) in (None, "")
        assert (await db.execute(text("SELECT count(*) FROM app_user"))).scalar() == 0
