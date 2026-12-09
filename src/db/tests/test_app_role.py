"""Integration tests for the API's least-privilege role (migration 0008).

Every test connects as cigarlog_app, the role the API uses, inside a
transaction that is rolled back afterwards. They prove that:

  - the role cannot bypass RLS and cannot run DDL,
  - app_user is invisible until the RLS identity is set,
  - a user sees / updates only their own row,
  - app_login_upsert() creates, returns, and refuses email takeover.
"""
import pathlib
import sys
import uuid

import pytest
import sqlalchemy as sa
from sqlalchemy import text

_db_dir = pathlib.Path(__file__).resolve().parent.parent
if str(_db_dir) not in sys.path:
    sys.path.insert(0, str(_db_dir))

from conftest import APP_DB_URL, TEST_DB_URL  # noqa: E402

_ALEMBIC_INI = _db_dir / "alembic.ini"

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def app_engine(db_engine):
    """Engine connected as cigarlog_app (db_engine skips if Postgres is down)."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(_ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", TEST_DB_URL.replace("%", "%%"))  # configparser escapes
    command.upgrade(cfg, "head")

    engine = sa.create_engine(APP_DB_URL)
    yield engine
    engine.dispose()


@pytest.fixture()
def app_conn(app_engine):
    """A cigarlog_app connection in a transaction that is always rolled back."""
    with app_engine.connect() as conn:
        trans = conn.begin()
        yield conn
        trans.rollback()


def _login(conn, sub: str, email: str, name: str = "N"):
    return conn.execute(
        text("SELECT * FROM app_login_upsert(:s, :e, :n)"),
        {"s": sub, "e": email, "n": name},
    ).mappings().one()


def _as(conn, user_id: str, role: str = "member") -> None:
    conn.execute(
        text(
            "SELECT set_config('app.current_user_id', :u, true), "
            "set_config('app.current_role', :r, true)"
        ),
        {"u": user_id, "r": role},
    )


def _uniq(prefix: str) -> tuple[str, str]:
    tag = uuid.uuid4().hex[:10]
    return f"{prefix}-{tag}", f"{prefix}-{tag}@example.com"


# ---------------------------------------------------------------------------
# Role attributes and privileges
# ---------------------------------------------------------------------------

def test_role_is_not_superuser_and_cannot_bypass_rls(app_conn):
    row = app_conn.execute(
        text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
    ).one()
    assert row == (False, False)


def test_role_cannot_run_ddl(app_conn):
    with pytest.raises(sa.exc.ProgrammingError, match="permission denied"):
        app_conn.execute(text("CREATE TABLE should_not_exist (x int)"))


def test_role_cannot_read_alembic_version(app_conn):
    with pytest.raises(sa.exc.ProgrammingError, match="permission denied"):
        app_conn.execute(text("SELECT * FROM alembic_version"))


def test_role_can_read_catalog_tables(app_conn):
    app_conn.execute(text("SELECT count(*) FROM brand")).scalar()


# ---------------------------------------------------------------------------
# RLS on app_user
# ---------------------------------------------------------------------------

def test_no_identity_sees_no_users(app_conn):
    _login(app_conn, *_uniq("noid"))
    assert app_conn.execute(text("SELECT count(*) FROM app_user")).scalar() == 0


def test_user_sees_only_own_row(app_conn):
    a = _login(app_conn, *_uniq("a"))
    _login(app_conn, *_uniq("b"))

    _as(app_conn, str(a["id"]))
    ids = app_conn.execute(text("SELECT id FROM app_user")).scalars().all()
    assert ids == [a["id"]]


def test_user_cannot_update_other_row(app_conn):
    a = _login(app_conn, *_uniq("a"))
    b = _login(app_conn, *_uniq("b"))

    _as(app_conn, str(a["id"]))
    result = app_conn.execute(
        text("UPDATE app_user SET display_name = 'pwned' WHERE id = :id"),
        {"id": b["id"]},
    )
    assert result.rowcount == 0


def test_user_can_update_own_row(app_conn):
    a = _login(app_conn, *_uniq("a"))

    _as(app_conn, str(a["id"]))
    result = app_conn.execute(
        text("UPDATE app_user SET timezone = 'Europe/Berlin' WHERE id = :id"),
        {"id": a["id"]},
    )
    assert result.rowcount == 1


# ---------------------------------------------------------------------------
# app_login_upsert()
# ---------------------------------------------------------------------------

def test_login_creates_member(app_conn):
    sub, email = _uniq("new")
    user = _login(app_conn, sub, email, "New User")
    assert (user["idp_subject"], user["email"], user["role"]) == (sub, email, "member")
    assert user["display_name"] == "New User"


def test_login_returning_user_gets_same_row(app_conn):
    sub, email = _uniq("ret")
    first = _login(app_conn, sub, email)
    second = _login(app_conn, sub, email)
    assert first["id"] == second["id"]


def test_login_refuses_email_owned_by_other_subject(app_conn):
    sub, email = _uniq("victim")
    victim = _login(app_conn, sub, email)

    savepoint = app_conn.begin_nested()
    with pytest.raises(sa.exc.IntegrityError):
        _login(app_conn, "attacker-sub", email)
    savepoint.rollback()

    # Victim's row is untouched.
    _as(app_conn, str(victim["id"]))
    assert app_conn.execute(
        text("SELECT idp_subject FROM app_user WHERE id = :id"), {"id": victim["id"]}
    ).scalar() == sub


def test_login_fn_owner_needs_no_rls_bypass(app_conn):
    """The SECURITY DEFINER owner must not be a superuser or BYPASSRLS role:
    it reaches app_user through an explicit policy, which also works on RDS.
    (test_login_returning_user_gets_same_row proves it can see existing rows.)"""
    owner, superuser, bypass = app_conn.execute(
        text(
            "SELECT r.rolname, r.rolsuper, r.rolbypassrls "
            "FROM pg_proc p JOIN pg_roles r ON r.oid = p.proowner "
            "WHERE p.proname = 'app_login_upsert'"
        )
    ).one()
    assert owner == "cigarlog_login"
    assert (superuser, bypass) == (False, False)


def test_app_role_cannot_become_login_role(app_conn):
    with pytest.raises(sa.exc.ProgrammingError, match="permission denied"):
        app_conn.execute(text("SET ROLE cigarlog_login"))


@pytest.mark.parametrize("sub,email", [("", "x@example.com"), ("some-sub", "")])
def test_login_rejects_empty_sub_or_email(app_conn, sub, email):
    with pytest.raises(sa.exc.DBAPIError, match="sub and email are required"):
        _login(app_conn, sub, email)
