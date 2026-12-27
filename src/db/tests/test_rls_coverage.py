"""Guardrail: per-user data must be isolated by row-level security.

"Per-user" tables are app_user plus every table that references a per-user
table through a foreign key, transitively (tasting -> app_user, and
tasting_note -> tasting). For each one this suite requires:

  - ENABLE + FORCE ROW LEVEL SECURITY
  - a policy that applies to the API role and filters on the RLS identity GUCs
  - no permissive read policy that is just `true`

It also fails on the ways around RLS:

  - user-ish columns (user_id, owner_id, ...) without a foreign key, which
    would hide a table from the per-user discovery above
  - views over per-user tables without security_invoker (they run as the
    owner, a superuser, so RLS does not apply), and materialized views over
    them (no RLS at all)
  - SECURITY DEFINER functions that are not on the reviewed allowlist

See .claude/skills/add-entity/references/per-user-rls.md for the pattern.
"""
import pathlib

import pytest
from sqlalchemy import text

_db_dir = pathlib.Path(__file__).resolve().parent.parent
_ALEMBIC_INI = _db_dir / "alembic.ini"

pytestmark = pytest.mark.integration

APP_ROLE = "cigarlog_app"
IDENTITY_GUCS = ("app.current_user_id", "app.current_role")
USERISH_COLUMNS = ("user_id", "owner_id", "created_by", "author_id", "app_user_id")

# Tables that reference app_user but are intentionally not row-isolated.
# Every entry needs a reason; review before adding.
EXEMPT_TABLES: dict[str, str] = {
    # Catalog tables have created_by/reviewed_by for audit, but are shared reference data
    "country": "catalog reference data (vocabulary)",
    "growing_region": "catalog reference data (vocabulary)",
    "leaf_varietal": "catalog reference data (vocabulary)",
    "leaf_color": "catalog reference data (vocabulary)",
    "leaf_priming": "catalog reference data (vocabulary)",
    "shape": "catalog reference data (vocabulary)",
    "strength_level": "catalog reference data (vocabulary)",
    "release_type": "catalog reference data (vocabulary)",
    "component_role": "catalog reference data (vocabulary)",
    "verification_level": "catalog reference data (vocabulary)",
    "source_type": "catalog reference data (vocabulary)",
    "growing_method": "catalog reference data (vocabulary)",
    "leaf_varietal": "catalog reference data (vocabulary)",
    "leaf_color": "catalog reference data (vocabulary)",
    "leaf_priming": "catalog reference data (vocabulary)",
    "shape": "catalog reference data (vocabulary)",
    "country": "catalog reference data (vocabulary)",
    "growing_region": "catalog reference data (vocabulary)",
    "leaf": "catalog reference data (blend component)",
    "strength_level": "catalog reference data (vocabulary)",
    "release_type": "catalog reference data (vocabulary)",
    "company": "catalog reference data (company hierarchy)",
    "brand": "catalog reference data (brand)",
    "factory": "catalog reference data (factory)",
    "line": "catalog reference data (line)",
    "line_factory": "catalog reference data (line-factory relationship)",
    "blend": "catalog reference data (blend)",
    "blend_component": "catalog reference data (blend composition)",
    "leaf": "catalog reference data (blend component)",
    "size": "catalog reference data (size)",
    "product": "catalog reference data (product)",
    "retailer": "catalog reference data (retailer)",
    "source": "catalog reference data (source citation)",
    "line_source": "catalog reference data (line-source citation)",
    "blend_source": "catalog reference data (blend-source citation)",
    "product_source": "catalog reference data (product-source citation)",
    "line_factory": "catalog reference data (line-factory relationship)",
}

# SECURITY DEFINER functions reviewed for RLS bypass. Add only after review.
REVIEWED_SECURITY_DEFINER = {
    "app_login_upsert",  # 0008/0009: login upsert, owned by NOLOGIN cigarlog_login
    "audit_trigger_fn",  # 0012: audit logging trigger, owned by the migration role; 0020 admits it to audit_log
}

_PER_USER_TABLES = text(
    """
    WITH RECURSIVE per_user(oid) AS (
        SELECT 'public.app_user'::regclass::oid
        UNION
        SELECT c.conrelid
          FROM pg_constraint c
          JOIN per_user p ON c.confrelid = p.oid
         WHERE c.contype = 'f'
    )
    SELECT oid, oid::regclass::text FROM per_user
    """
)

_RLS_STATE = text(
    "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = :oid"
)

# Policies on a table: which roles they apply to, command, and expressions.
_POLICIES = text(
    """
    SELECT p.polname,
           p.polcmd,
           p.polpermissive,
           (0 = ANY (p.polroles)
             OR (SELECT oid FROM pg_roles WHERE rolname = :app_role) = ANY (p.polroles))
             AS applies_to_app,
           coalesce(pg_get_expr(p.polqual, p.polrelid), '') AS qual,
           coalesce(pg_get_expr(p.polwithcheck, p.polrelid), '') AS with_check
      FROM pg_policy p
     WHERE p.polrelid = :oid
    """
)

_USERISH_WITHOUT_FK = text(
    """
    SELECT a.attrelid::regclass::text, a.attname
      FROM pg_attribute a
      JOIN pg_class c ON c.oid = a.attrelid
      JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'public'
       AND c.relkind IN ('r', 'p')
       AND a.attnum > 0 AND NOT a.attisdropped
       AND a.attname = ANY (:cols)
       AND NOT EXISTS (
             SELECT 1 FROM pg_constraint k
              WHERE k.conrelid = a.attrelid
                AND k.contype = 'f'
                AND a.attnum = ANY (k.conkey))
    """
)

# (view oid, view name, relkind, reloptions, referenced relation oid)
_VIEW_DEPS = text(
    """
    SELECT DISTINCT v.oid, v.oid::regclass::text, v.relkind,
           coalesce(v.reloptions, '{}'), d.refobjid
      FROM pg_depend d
      JOIN pg_rewrite r ON r.oid = d.objid
      JOIN pg_class v ON v.oid = r.ev_class
      JOIN pg_namespace n ON n.oid = v.relnamespace
     WHERE n.nspname = 'public'
       AND v.relkind IN ('v', 'm')
       AND d.classid = 'pg_rewrite'::regclass
       AND d.refclassid = 'pg_class'::regclass
       AND d.refobjid <> v.oid
    """
)

_SECURITY_DEFINER = text(
    """
    SELECT p.proname
      FROM pg_proc p
      JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname = 'public' AND p.prosecdef
    """
)


@pytest.fixture(scope="module")
def conn(db_engine):
    from alembic import command
    from alembic.config import Config

    from conftest import TEST_DB_URL

    cfg = Config(str(_ALEMBIC_INI))
    cfg.set_main_option("sqlalchemy.url", TEST_DB_URL.replace("%", "%%"))  # configparser escapes
    command.upgrade(cfg, "head")
    with db_engine.connect() as c:
        yield c


def _per_user(conn) -> dict[int, str]:
    rows = {oid: name for oid, name in conn.execute(_PER_USER_TABLES)}
    return {oid: name for oid, name in rows.items() if name not in EXEMPT_TABLES}


def _fail(problems: list[str], what: str) -> None:
    assert not problems, (
        f"{what} (see .claude/skills/add-entity/references/per-user-rls.md):\n"
        + "\n".join(problems)
    )


def test_per_user_tables_force_rls(conn):
    tables = _per_user(conn)
    assert "app_user" in tables.values()
    problems = []
    for oid, name in tables.items():
        enabled, forced = conn.execute(_RLS_STATE, {"oid": oid}).one()
        if not enabled:
            problems.append(f"{name}: RLS not enabled")
        if not forced:
            problems.append(f"{name}: RLS not forced")
    _fail(problems, "Per-user tables missing RLS")


def test_per_user_tables_have_identity_policy(conn):
    problems = []
    for oid, name in _per_user(conn).items():
        policies = conn.execute(_POLICIES, {"oid": oid, "app_role": APP_ROLE}).all()
        filtering = [
            p for p in policies
            if p.applies_to_app and any(g in p.qual + p.with_check for g in IDENTITY_GUCS)
        ]
        if not filtering:
            problems.append(
                f"{name}: no policy for {APP_ROLE}/PUBLIC that references {' or '.join(IDENTITY_GUCS)}"
            )
        for p in policies:
            # polcmd: r=SELECT, *=ALL. A permissive `USING (true)` read policy
            # is OR-ed with the others and exposes every row.
            if p.applies_to_app and p.polpermissive and p.polcmd in ("r", "*") and p.qual.strip() == "true":
                problems.append(f"{name}: policy {p.polname} allows reading every row (USING true)")
    _fail(problems, "Per-user tables with ineffective policies")


def test_userish_columns_have_foreign_keys(conn):
    rows = conn.execute(_USERISH_WITHOUT_FK, {"cols": list(USERISH_COLUMNS)}).all()
    _fail(
        [f"{t}.{col}: no foreign key, so RLS coverage cannot see this table" for t, col in rows],
        "User-reference columns without a foreign key",
    )


def test_views_do_not_bypass_rls(conn):
    protected = set(_per_user(conn))
    deps = conn.execute(_VIEW_DEPS).all()
    # A view over a view over a per-user table is just as exposed: iterate.
    changed = True
    exposed: dict[int, tuple[str, str, list[str]]] = {}
    while changed:
        changed = False
        for v_oid, v_name, kind, opts, ref in deps:
            if ref in protected and v_oid not in exposed:
                exposed[v_oid] = (v_name, kind, list(opts))
                protected.add(v_oid)
                changed = True
    problems = []
    for v_name, kind, opts in exposed.values():
        if kind == "m":
            problems.append(f"{v_name}: materialized view over per-user data (no RLS)")
        elif "security_invoker=true" not in opts and "security_invoker=on" not in opts:
            problems.append(f"{v_name}: view over per-user data without security_invoker=true")
    _fail(problems, "Views that bypass RLS")


def test_security_definer_functions_are_reviewed(conn):
    found = {r[0] for r in conn.execute(_SECURITY_DEFINER)}
    _fail(
        [f"{f}: SECURITY DEFINER runs as its owner and can bypass RLS; review, then add to REVIEWED_SECURITY_DEFINER"
         for f in sorted(found - REVIEWED_SECURITY_DEFINER)],
        "Unreviewed SECURITY DEFINER functions",
    )
