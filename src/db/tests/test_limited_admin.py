"""Integration test: migrations run for an admin that is not a superuser.

The RDS master user may create roles and databases but is not a superuser, so
statements that pass with the local `postgres` user can fail on AWS.
"""
import os
import pathlib
import subprocess
import sys
import uuid

import pytest
import sqlalchemy as sa
from sqlalchemy import text

from conftest import APP_DB_URL, TEST_DB_URL

_DB_DIR = pathlib.Path(__file__).resolve().parent.parent
_ROLES = ("cigarlog_app", "cigarlog_login")

pytestmark = pytest.mark.integration


@pytest.fixture()
def limited_admin_url(db_engine):
    """An empty database owned by an RDS-like admin; both are dropped afterwards."""
    name = f"cigarlog_limited_{uuid.uuid4().hex[:8]}"
    password = uuid.uuid4().hex
    url = sa.engine.make_url(TEST_DB_URL)
    server = sa.create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as conn:
        conn.execute(text(f"CREATE ROLE {name} LOGIN CREATEDB CREATEROLE PASSWORD '{password}'"))
        try:
            # Roles are server-wide, so other tests may have created these already.
            # Give this admin the rights it would have had as their creator.
            for role in _ROLES:
                if conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}):
                    conn.execute(text(f"GRANT {role} TO {name} WITH ADMIN TRUE, INHERIT FALSE, SET FALSE"))
            conn.execute(text(f"CREATE DATABASE {name} OWNER {name}"))
            yield url.set(username=name, password=password, database=name)
        finally:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
            conn.execute(text(f"DROP ROLE {name}"))
    server.dispose()


def test_migrations_and_login_work_without_superuser(limited_admin_url):
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=_DB_DIR,
        env={**os.environ, "DATABASE_URL": limited_admin_url.render_as_string(hide_password=False)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr[-2000:]

    app = sa.create_engine(APP_DB_URL.set(database=limited_admin_url.database))
    with app.connect() as conn:
        login = text("SELECT id FROM app_login_upsert('sub-1', 'a@example.com', 'A')")
        first, second = conn.scalar(login), conn.scalar(login)
        assert first is not None and first == second
        # RLS still applies: no identity is set, so no row is visible.
        assert conn.scalar(text("SELECT count(*) FROM app_user")) == 0

        identity = text(
            "SELECT set_config('app.current_user_id', :id, true), "
            "set_config('app.current_role', 'admin', true)"
        )
        conn.execute(identity, {"id": str(first)})
        assert conn.scalar(text("SELECT count(*) FROM app_user")) == 1
        # An audited catalog write works and leaves an audit row...
        conn.execute(text("INSERT INTO brand (id, name) VALUES (gen_random_uuid(), 'B')"))
        audited = text("SELECT count(*) FROM audit_log WHERE entity_type = 'brand' AND actor_id = :id")
        assert conn.scalar(audited, {"id": first}) == 1
        # ...but the API role cannot forge one, directly or through the trigger function.
        with pytest.raises(sa.exc.ProgrammingError, match="row-level security"), conn.begin_nested():
            conn.execute(
                text(
                    "INSERT INTO audit_log (entity_type, entity_id, action) "
                    "VALUES ('brand', gen_random_uuid(), 'INSERT')"
                )
            )
        conn.execute(text("CREATE TEMP TABLE fake (id uuid)"))
        with pytest.raises(sa.exc.ProgrammingError, match="permission denied for function"), conn.begin_nested():
            conn.execute(
                text(
                    "CREATE TRIGGER t AFTER INSERT ON fake "
                    "FOR EACH ROW EXECUTE FUNCTION audit_trigger_fn()"
                )
            )

        # The CREATE right given to the function owner was temporary.
        for role in _ROLES:
            assert not conn.scalar(
                text("SELECT has_schema_privilege(:r, 'public', 'CREATE')"), {"r": role}
            )
        attributes = conn.execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = ANY(:r)"),
            {"r": list(_ROLES)},
        ).all()
        assert attributes == [(False, False), (False, False)]
    app.dispose()
