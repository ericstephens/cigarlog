"""Guardrail: every per-user table must enforce row-level security.

A table is "per-user" if it is app_user itself or has a foreign key to
app_user. Each must have ENABLE + FORCE ROW LEVEL SECURITY and at least one
policy. This fails the build when a new per-user table forgets RLS.
"""
import pathlib

import pytest
from sqlalchemy import text

_db_dir = pathlib.Path(__file__).resolve().parent.parent
_ALEMBIC_INI = _db_dir / "alembic.ini"

pytestmark = pytest.mark.integration

_PER_USER_TABLES = text(
    """
    SELECT 'app_user'::text AS tbl
    UNION
    SELECT DISTINCT c.conrelid::regclass::text
      FROM pg_constraint c
     WHERE c.contype = 'f'
       AND c.confrelid = 'public.app_user'::regclass
    """
)

_RLS_STATE = text(
    """
    SELECT c.relrowsecurity, c.relforcerowsecurity,
           (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid)
      FROM pg_class c
     WHERE c.oid = CAST(:tbl AS regclass)
    """
)


@pytest.fixture(scope="module")
def migrated_engine(db_engine):
    from alembic import command
    from alembic.config import Config

    from conftest import TEST_DB_URL

    cfg = Config(str(_ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", TEST_DB_URL.replace("%", "%%"))  # configparser escapes
    command.upgrade(cfg, "head")
    return db_engine


def test_every_per_user_table_has_forced_rls(migrated_engine):
    problems = []
    with migrated_engine.connect() as conn:
        tables = [r[0] for r in conn.execute(_PER_USER_TABLES)]
        assert "app_user" in tables
        for tbl in tables:
            enabled, forced, policies = conn.execute(_RLS_STATE, {"tbl": tbl}).one()
            if not enabled:
                problems.append(f"{tbl}: RLS not enabled")
            if not forced:
                problems.append(f"{tbl}: RLS not forced")
            if policies == 0:
                problems.append(f"{tbl}: no policies")
    assert not problems, "Per-user tables missing RLS (see .claude/skills/add-entity/references/per-user-rls.md):\n" + "\n".join(problems)
