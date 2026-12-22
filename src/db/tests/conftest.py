"""pytest configuration and shared fixtures for src/db tests.

Integration tests (marked with @pytest.mark.integration) require a live
PostgreSQL instance. By default this is the compose Postgres on 127.0.0.1:5433;
override with TEST_DB_URL. The test database is created if missing. Tests are
skipped when the server is unreachable, so a plain ``pytest`` run is always
safe in environments without Postgres.
"""
import os

import pytest
import sqlalchemy as sa
from sqlalchemy import text

# ---------------------------------------------------------------------------
# Test database URL
# ---------------------------------------------------------------------------
# Require TEST_DB_URL to be set explicitly — no fallback with literal credentials.
# This prevents accidental use of dev credentials in CI or shared environments.
TEST_DB_URL = os.environ.get("TEST_DB_URL")
if not TEST_DB_URL:
    raise RuntimeError(
        "TEST_DB_URL must be set (e.g. postgresql+psycopg2://postgres:password@host:port/db)"
    )

# migrations/env.py lets DATABASE_URL override any configured URL. Pin it to
# the test database so migration tests (which downgrade to base) can never
# touch a dev database that happens to be in the caller's environment.
os.environ["DATABASE_URL"] = TEST_DB_URL

# The API's least-privilege role (created by migration 0008). Same server,
# same test database, different credentials.
APP_ROLE_PASSWORD = os.environ.get("CIGARLOG_APP_DB_PASSWORD")
if not APP_ROLE_PASSWORD:
    raise RuntimeError("CIGARLOG_APP_DB_PASSWORD must be set for integration tests")
APP_DB_URL = sa.engine.make_url(TEST_DB_URL).set(
    username="cigarlog_app", password=APP_ROLE_PASSWORD
)


def _ensure_test_database() -> None:
    """Drop and recreate the test database to ensure a clean state."""
    url = sa.engine.make_url(TEST_DB_URL)
    admin = sa.create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            # Terminate existing connections to the test database
            conn.execute(text(f"""
                SELECT pg_terminate_backend(pid)
                FROM pg_stat_activity
                WHERE datname = '{url.database}' AND pid <> pg_backend_pid()
            """))
            # Drop the database if it exists
            conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}"'))
            # Create fresh database
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    finally:
        admin.dispose()


def _db_reachable() -> bool:
    """Return True if we can connect to the test database."""
    try:
        _ensure_test_database()
        engine = sa.create_engine(TEST_DB_URL, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Session-scoped engine (created once per test session)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def db_engine():
    """SQLAlchemy Engine connected to the test database.

    Skips the entire session-dependent test if the DB is unreachable.
    """
    if not _db_reachable():
        if os.environ.get("REQUIRE_DB"):  # CI: a skipped integration test is a failure
            pytest.fail("Test database is unreachable and REQUIRE_DB is set")
        pytest.skip("Test database is unreachable — skipping integration tests")

    engine = sa.create_engine(TEST_DB_URL, pool_pre_ping=True)
    yield engine
    engine.dispose()


# ---------------------------------------------------------------------------
# Per-test transactional connection with automatic rollback
# ---------------------------------------------------------------------------

@pytest.fixture()
def db_connection(db_engine):
    """Yield a Connection wrapped in a savepoint that rolls back after each test.

    Uses ``begin_nested()`` (SAVEPOINT) so the outer transaction is never
    committed and all changes disappear when the test finishes.
    """
    with db_engine.connect() as conn:
        with conn.begin():
            with conn.begin_nested() as savepoint:
                yield conn
                savepoint.rollback()


# ---------------------------------------------------------------------------
# Custom pytest marker registration
# ---------------------------------------------------------------------------

def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "integration: marks tests that require a live PostgreSQL instance "
        "(skipped automatically when the DB is unreachable)",
    )
