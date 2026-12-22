"""Fix app_user RLS policy to prevent self-promotion; fix login to respect disabled/deleted

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-22

Two security fixes:
1. app_user UPDATE policy: prevent users from modifying role/trusted columns (self-promotion)
2. app_login_upsert: reject login if user is disabled or deleted
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0010"
down_revision: Union[str, None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Drop and recreate app_user_update policy with column restrictions
    op.execute("DROP POLICY IF EXISTS app_user_update ON app_user")
    op.execute(
        """
        CREATE POLICY app_user_update ON app_user FOR UPDATE
          USING (
            id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
          )
          WITH CHECK (
            id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            -- Prevent self-promotion: role and trusted can only be changed by admin/curator
            AND role IS NOT DISTINCT FROM (
              SELECT role FROM app_user WHERE id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
            AND trusted IS NOT DISTINCT FROM (
              SELECT trusted FROM app_user WHERE id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
          )
        """
    )

    # 2. Replace app_login_upsert to check disabled_at/deleted_at
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_login_upsert(
            p_sub text, p_email text, p_display_name text
        ) RETURNS SETOF app_user
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_user app_user%rowtype;
        BEGIN
            IF coalesce(p_sub, '') = '' OR coalesce(p_email, '') = '' THEN
                RAISE EXCEPTION 'sub and email are required'
                    USING ERRCODE = 'invalid_parameter_value';
            END IF;

            -- Check if user exists and is not disabled/deleted
            SELECT * INTO v_user
            FROM app_user
            WHERE idp_subject = p_sub;

            IF FOUND THEN
                IF v_user.disabled_at IS NOT NULL THEN
                    RAISE EXCEPTION 'Account disabled'
                        USING ERRCODE = 'insufficient_privilege';
                END IF;
                IF v_user.deleted_at IS NOT NULL THEN
                    RAISE EXCEPTION 'Account deleted'
                        USING ERRCODE = 'insufficient_privilege';
                END IF;

                -- Update email and timestamp only
                UPDATE app_user
                SET email = p_email, updated_at = now()
                WHERE idp_subject = p_sub
                RETURNING * INTO v_user;
                RETURN NEXT v_user;
                RETURN;
            END IF;

            -- New user: insert with defaults
            INSERT INTO app_user
                (id, idp_subject, email, display_name, role, unit_system,
                 timezone, trusted, adult_attested_at, created_at, updated_at)
            VALUES
                (gen_random_uuid(), p_sub, p_email, p_display_name,
                 'member', 'imperial', 'UTC', false, now(), now(), now())
            RETURNING * INTO v_user;
            RETURN NEXT v_user;
            RETURN;
        END
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION app_login_upsert(text, text, text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION app_login_upsert(text, text, text) TO cigarlog_app")


def downgrade() -> None:
    # Restore original app_user_update policy
    op.execute("DROP POLICY IF EXISTS app_user_update ON app_user")
    op.execute(
        """
        CREATE POLICY app_user_update ON app_user FOR UPDATE
          USING (
            id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
          )
          WITH CHECK (
            id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
          )
        """
    )

    # Restore original app_login_upsert
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_login_upsert(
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
    op.execute("GRANT EXECUTE ON FUNCTION app_login_upsert(text, text, text) TO cigarlog_app")