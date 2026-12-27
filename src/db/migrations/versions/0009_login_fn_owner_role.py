"""login function owned by a policy-scoped role (no BYPASSRLS needed)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-08 00:00:00.000000

0008 left app_login_upsert() owned by the migration role. Because app_user has
FORCE ROW LEVEL SECURITY, that only works when the owner is a superuser or has
BYPASSRLS — true for local `postgres`, not for the RDS master user.

This migration moves ownership to `cigarlog_login`, a NOLOGIN role that is
admitted by an explicit RLS policy instead of bypassing RLS. Behaviour is the
same on plain Postgres and RDS. cigarlog_app is not a member of
cigarlog_login, so it cannot SET ROLE to it.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0009"
down_revision: Union[str, None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LOGIN_ROLE = "cigarlog_login"
FN = "app_login_upsert(text, text, text)"


def upgrade() -> None:
    # Roles are cluster-wide: create once, otherwise just (re)assert attributes.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{LOGIN_ROLE}') THEN
                CREATE ROLE {LOGIN_ROLE} NOLOGIN;
            END IF;
        END $$
        """
    )
    op.execute(
        f"ALTER ROLE {LOGIN_ROLE} NOLOGIN NOCREATEDB NOCREATEROLE"
    )
    # Only a superuser may set these two, and the RDS master user is not one.
    # New roles have neither, so for other users it is enough to check.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) THEN
                ALTER ROLE {LOGIN_ROLE} NOSUPERUSER NOBYPASSRLS;
            ELSIF EXISTS (
                SELECT 1 FROM pg_roles
                WHERE rolname = '{LOGIN_ROLE}' AND (rolsuper OR rolbypassrls)
            ) THEN
                RAISE EXCEPTION '{LOGIN_ROLE} must not be SUPERUSER or BYPASSRLS';
            END IF;
        END $$
        """
    )

    # ALTER ... OWNER TO requires the migration role to be able to SET ROLE to
    # the new owner. A superuser can anyway; on RDS (PG16+) the creator gets
    # only ADMIN on a new role, so grant membership explicitly.
    op.execute(f"GRANT {LOGIN_ROLE} TO CURRENT_USER")

    op.execute(f"GRANT USAGE ON SCHEMA public TO {LOGIN_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON app_user TO {LOGIN_ROLE}")
    op.execute(
        f"""
        CREATE POLICY app_user_login_fn ON app_user
            TO {LOGIN_ROLE}
            USING (true)
            WITH CHECK (true)
        """
    )
    # Unless a superuser runs this, the new owner needs CREATE on the schema.
    op.execute(f"GRANT CREATE ON SCHEMA public TO {LOGIN_ROLE}")
    op.execute(f"ALTER FUNCTION {FN} OWNER TO {LOGIN_ROLE}")
    op.execute(f"REVOKE CREATE ON SCHEMA public FROM {LOGIN_ROLE}")


def downgrade() -> None:
    op.execute(f"ALTER FUNCTION {FN} OWNER TO CURRENT_USER")
    op.execute("DROP POLICY IF EXISTS app_user_login_fn ON app_user")
    op.execute(f"REVOKE ALL ON app_user FROM {LOGIN_ROLE}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {LOGIN_ROLE}")
    op.execute(f"REVOKE {LOGIN_ROLE} FROM CURRENT_USER")
    # Role itself is cluster-wide; intentionally not dropped (see 0008).
