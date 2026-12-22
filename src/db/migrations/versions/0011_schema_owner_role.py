"""Dedicated schema-owner role: cigarlog_owner

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-22

Creates `cigarlog_owner` (NOLOGIN) that owns the public schema and all objects.
The RDS master user is no longer used for routine migrations — only for
initial setup and emergency admin.

Migrations run as `cigarlog_owner` via `migrate_database_url` (which connects
as `cigarlog_owner` with its own password from Secrets Manager).
"""
import os
from typing import Sequence, Union

from alembic import op

revision: str = "0011"
down_revision: Union[str, None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OWNER_ROLE = "cigarlog_owner"


def _password_literal() -> str:
    # In production, this comes from CIGARLOG_OWNER_DB_PASSWORD env var
    # (stored in Secrets Manager, injected at migrate task startup).
    # For local dev, default to a random value that must be changed.
    pw = os.environ.get("CIGARLOG_OWNER_DB_PASSWORD", "CHANGE_ME_OWNER")
    return "'" + pw.replace("'", "''") + "'"


def upgrade() -> None:
    pw = _password_literal()

    # Create the schema-owner role (NOLOGIN, so it can't be used directly)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{OWNER_ROLE}') THEN
                CREATE ROLE {OWNER_ROLE} NOLOGIN;
            END IF;
        END $$
        """
    )
    op.execute(
        f"ALTER ROLE {OWNER_ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS "
        f"NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD {pw}"
    )

    # Grant ownership of schema and all current/future objects
    op.execute(f"GRANT ALL ON SCHEMA public TO {OWNER_ROLE}")
    op.execute(f"GRANT ALL ON ALL TABLES IN SCHEMA public TO {OWNER_ROLE}")
    op.execute(f"GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO {OWNER_ROLE}")
    op.execute(f"GRANT ALL ON ALL FUNCTIONS IN SCHEMA public TO {OWNER_ROLE}")

    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT ALL ON TABLES TO {OWNER_ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT ALL ON SEQUENCES TO {OWNER_ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT ALL ON FUNCTIONS TO {OWNER_ROLE}"
    )

    # Transfer ownership of existing objects to cigarlog_owner
    # (safe to run multiple times)
    op.execute(
        f"""
        DO $$
        DECLARE
            r record;
        BEGIN
            FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'public'
            LOOP
                EXECUTE format('ALTER TABLE %I OWNER TO {OWNER_ROLE}', r.tablename);
            END LOOP;
        END $$
        """
    )
    op.execute(
        f"""
        DO $$
        DECLARE
            r record;
        BEGIN
            FOR r IN SELECT relname FROM pg_class
                WHERE relnamespace = 'public'::regnamespace
                AND relkind IN ('S', 'v', 'm', 'f')
            LOOP
                EXECUTE format('ALTER SEQUENCE %I OWNER TO {OWNER_ROLE}', r.relname)
                USING ERRCODE = 'undefined_object'; -- ignore non-sequences
            END LOOP;
        END $$
        """
    )
    op.execute(
        f"""
        DO $$
        DECLARE
            r record;
        BEGIN
            FOR r IN SELECT proname, oidvectortypes(proargtypes) as args
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = 'public'
                  AND p.proname <> 'app_login_upsert'  -- owned by cigarlog_login with its own RLS policy
            LOOP
                BEGIN
                    EXECUTE format('ALTER FUNCTION %I(%s) OWNER TO {OWNER_ROLE}', r.proname, r.args);
                EXCEPTION WHEN undefined_object THEN
                    -- Ignore non-functions
                END;
            END LOOP;
        END $$
        """
    )

    # Grant USAGE on schema to cigarlog_app (so it can see objects)
    op.execute(f"GRANT USAGE ON SCHEMA public TO cigarlog_app")


def downgrade() -> None:
    # Revoke default privileges
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"REVOKE ALL ON FUNCTIONS FROM {OWNER_ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"REVOKE ALL ON SEQUENCES FROM {OWNER_ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"REVOKE ALL ON TABLES FROM {OWNER_ROLE}"
    )

    # Revoke grants
    op.execute(f"REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM {OWNER_ROLE}")
    op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {OWNER_ROLE}")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {OWNER_ROLE}")
    op.execute(f"REVOKE ALL ON SCHEMA public FROM {OWNER_ROLE}")

    # Role is cluster-wide; intentionally not dropped (may be used by other DBs)