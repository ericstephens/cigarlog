"""least-privilege app role + SECURITY DEFINER login upsert

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-08 00:00:00.000000

The API previously connected as the `postgres` superuser, which bypasses
Row Level Security. This migration creates `cigarlog_app` (LOGIN, NOSUPERUSER,
NOBYPASSRLS) with DML-only grants, so RLS policies apply to every API query.

Login needs to find/create a user row *before* the RLS identity is known, which
the app_user policies would block. `app_login_upsert()` is the single, narrow
path that does this: SECURITY DEFINER, so it runs as the function owner (the
migration role). NOTE: app_user has FORCE ROW LEVEL SECURITY, so the owner
must be a superuser or have BYPASSRLS for this function to see existing rows.

Password: taken from CIGARLOG_APP_DB_PASSWORD at migration time; defaults to a
local-dev value. Set the env var for any non-local database.
"""
import os
from typing import Sequence, Union

from alembic import op

revision: str = "0008"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

APP_ROLE = "cigarlog_app"


def _password_literal() -> str:
    pw = os.environ.get("CIGARLOG_APP_DB_PASSWORD")
    if not pw:
        # In production (non-dev), require the env var to be set.
        # For local dev, APP_ENV=dev allows a default.
        app_env = os.environ.get("APP_ENV", "prod")
        if app_env != "dev":
            raise RuntimeError(
                "CIGARLOG_APP_DB_PASSWORD must be set (APP_ENV=dev allows default)"
            )
        pw = "CHANGE_ME"
    return "'" + pw.replace("'", "''") + "'"


def upgrade() -> None:
    pw = _password_literal()

    # Roles are cluster-wide: create once, otherwise just (re)assert attributes.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                CREATE ROLE {APP_ROLE} LOGIN;
            END IF;
        END $$
        """
    )
    op.execute(
        f"ALTER ROLE {APP_ROLE} LOGIN NOCREATEDB "
        f"NOCREATEROLE NOINHERIT PASSWORD {pw}"
    )
    # Only a superuser may set these two, and the RDS master user is not one.
    # New roles have neither, so for other users it is enough to check.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) THEN
                ALTER ROLE {APP_ROLE} NOSUPERUSER NOBYPASSRLS;
            ELSIF EXISTS (
                SELECT 1 FROM pg_roles
                WHERE rolname = '{APP_ROLE}' AND (rolsuper OR rolbypassrls)
            ) THEN
                RAISE EXCEPTION '{APP_ROLE} must not be SUPERUSER or BYPASSRLS';
            END IF;
        END $$
        """
    )

    # DML only — no DDL, no ownership.
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    op.execute(
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}"
    )
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}")
    op.execute(f"REVOKE ALL ON alembic_version FROM {APP_ROLE}")

    # Tables created by later migrations (run as this same role) get the same grants.
    # Use FOR ROLE to ensure privileges apply to objects created by the migration role.
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE CURRENT_USER IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE CURRENT_USER IN SCHEMA public "
        f"GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}"
    )

    # Login upsert. An email already owned by another idp_subject raises
    # unique_violation, which the API maps to 409 (never rebinds the row).
    op.execute(
        """
        CREATE FUNCTION app_login_upsert(
            p_sub text, p_email text, p_display_name text
        ) RETURNS SETOF app_user
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        BEGIN
            IF coalesce(p_sub, '') = '' OR coalesce(p_email, '') = '' THEN
                RAISE EXCEPTION 'sub and email are required'
                    USING ERRCODE = 'invalid_parameter_value';
            END IF;

            RETURN QUERY
            INSERT INTO app_user
                (id, idp_subject, email, display_name, role, unit_system,
                 timezone, trusted, adult_attested_at, created_at, updated_at)
            VALUES
                (gen_random_uuid(), p_sub, p_email, p_display_name,
                 'member', 'imperial', 'UTC', false, now(), now(), now())
            ON CONFLICT (idp_subject) DO UPDATE SET
                email      = EXCLUDED.email,
                updated_at = EXCLUDED.updated_at
            RETURNING *;
        END
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION app_login_upsert(text, text, text) FROM PUBLIC")
    op.execute(
        f"GRANT EXECUTE ON FUNCTION app_login_upsert(text, text, text) TO {APP_ROLE}"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app_login_upsert(text, text, text)")
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE CURRENT_USER IN SCHEMA public "
        f"REVOKE USAGE, SELECT ON SEQUENCES FROM {APP_ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE CURRENT_USER IN SCHEMA public "
        f"REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM {APP_ROLE}"
    )
    op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {APP_ROLE}")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {APP_ROLE}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {APP_ROLE}")
    # The role itself is cluster-wide and may hold grants in other databases
    # (e.g. dev + test on one server), so it is intentionally not dropped here.
