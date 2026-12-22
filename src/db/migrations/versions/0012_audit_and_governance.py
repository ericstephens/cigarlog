"""Audit logging and governance tables

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-22

Implements spec Appendix A Layer 4 governance tables:
- merge_map
- audit_log
- change_request
- import_batch
- import_row

Plus trigger-based audit logging for key tables.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0012"
down_revision: Union[str, None] = "0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # -------------------------------------------------------------------------
    # Enum types
    # -------------------------------------------------------------------------
    op.execute(
        """
        DO $$ BEGIN
            CREATE TYPE review_status AS ENUM ('pending', 'approved', 'rejected');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$
        """
    )
    op.execute(
        """
        DO $$ BEGIN
            CREATE TYPE source_type AS ENUM ('manufacturer', 'packaging', 'retailer', 'review', 'community', 'other');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$
        """
    )
    op.execute(
        """
        DO $$ BEGIN
            CREATE TYPE growing_method AS ENUM ('sun_grown', 'shade_grown', 'unspecified');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$
        """
    )
    op.execute(
        """
        DO $$ BEGIN
            CREATE TYPE catalog_status AS ENUM ('draft', 'pending', 'approved', 'rejected', 'archived');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$
        """
    )

    # -------------------------------------------------------------------------
    # merge_map
    # -------------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE merge_map (
            entity_type text NOT NULL,
            old_id uuid NOT NULL,
            new_id uuid NOT NULL,
            merged_by uuid REFERENCES app_user(id),
            merged_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (entity_type, old_id)
        )
        """
    )
    op.execute("ALTER TABLE merge_map ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE merge_map FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY merge_map_read ON merge_map FOR SELECT
          USING (current_setting('app.current_role', true) IN ('curator', 'admin'))
        """
    )

    # -------------------------------------------------------------------------
    # audit_log
    # -------------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE audit_log (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            entity_type text NOT NULL,
            entity_id uuid,
            actor_id uuid REFERENCES app_user(id),
            action text NOT NULL,
            before jsonb,
            after jsonb,
            at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX audit_log_entity ON audit_log (entity_type, entity_id)")
    op.execute("CREATE INDEX audit_log_actor ON audit_log (actor_id)")
    op.execute("CREATE INDEX audit_log_at ON audit_log (at DESC)")

    op.execute("ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_log FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY audit_log_read ON audit_log FOR SELECT
          USING (current_setting('app.current_role', true) IN ('curator', 'admin'))
        """
    )

    # -------------------------------------------------------------------------
    # change_request
    # -------------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE change_request (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            entity_type text NOT NULL,
            entity_id uuid NOT NULL,
            proposed jsonb NOT NULL,
            reason text,
            status review_status NOT NULL DEFAULT 'pending',
            requested_by uuid NOT NULL REFERENCES app_user(id),
            reviewed_by uuid REFERENCES app_user(id),
            reviewed_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX change_request_entity ON change_request (entity_type, entity_id)")
    op.execute("CREATE INDEX change_request_status ON change_request (status)")
    op.execute("CREATE INDEX change_request_requested_by ON change_request (requested_by)")

    op.execute("ALTER TABLE change_request ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE change_request FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY change_request_read_own ON change_request FOR SELECT
          USING (requested_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY change_request_read_curator ON change_request FOR SELECT
          USING (current_setting('app.current_role', true) IN ('curator', 'admin'))
        """
    )
    op.execute(
        """
        CREATE POLICY change_request_insert ON change_request FOR INSERT
          WITH CHECK (requested_by = NULLIF(current_setting('app.current_user_id', true), '')::uuid
                      AND status = 'pending')
        """
    )
    op.execute(
        """
        CREATE POLICY change_request_update_curator ON change_request FOR UPDATE
          USING (current_setting('app.current_role', true) IN ('curator', 'admin'))
        """
    )

    # -------------------------------------------------------------------------
    # import_batch
    # -------------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE import_batch (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES app_user(id),
            kind text NOT NULL CHECK (kind IN ('personal', 'catalog')),
            format text NOT NULL CHECK (format IN ('yaml', 'csv', 'json')),
            filename text,
            file_sha256 text NOT NULL,
            status text NOT NULL DEFAULT 'uploaded'
                CHECK (status IN ('uploaded', 'validated', 'committed', 'failed')),
            created_at timestamptz NOT NULL DEFAULT now(),
            committed_at timestamptz,
            UNIQUE (user_id, kind, file_sha256)
        )
        """
    )
    op.execute("CREATE INDEX import_batch_user ON import_batch (user_id)")

    op.execute("ALTER TABLE import_batch ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE import_batch FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY import_batch_own ON import_batch
          USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
          WITH CHECK (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY import_batch_admin ON import_batch
          USING (current_setting('app.current_role', true) IN ('curator', 'admin'))
          WITH CHECK (current_setting('app.current_role', true) IN ('curator', 'admin'))
        """
    )

    # -------------------------------------------------------------------------
    # import_row
    # -------------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE import_row (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            batch_id uuid NOT NULL REFERENCES import_batch(id) ON DELETE CASCADE,
            row_number integer NOT NULL,
            payload jsonb NOT NULL,
            errors jsonb,
            status text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'matched', 'ambiguous', 'failed', 'committed')),
            resolved_cigar_id uuid REFERENCES cigar(id),
            UNIQUE (batch_id, row_number)
        )
        """
    )
    op.execute("CREATE INDEX import_row_batch ON import_row (batch_id)")

    op.execute("ALTER TABLE import_row ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE import_row FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY import_row_own ON import_row
          USING (batch_id IN (
              SELECT id FROM import_batch
              WHERE user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
          ))
        """
    )
    op.execute(
        """
        CREATE POLICY import_row_admin ON import_row
          USING (current_setting('app.current_role', true) IN ('curator', 'admin'))
        """
    )

    # -------------------------------------------------------------------------
    # Audit trigger function
    # -------------------------------------------------------------------------
    op.execute(
        """
        CREATE OR REPLACE FUNCTION audit_trigger_fn()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_actor_id uuid;
            v_before jsonb;
            v_after jsonb;
        BEGIN
            -- Get the current user ID from RLS GUC
            v_actor_id := NULLIF(current_setting('app.current_user_id', true), '')::uuid;

            -- Build before/after JSON
            IF TG_OP = 'INSERT' THEN
                v_before := NULL;
                v_after := to_jsonb(NEW) - 'created_at' - 'updated_at';
            ELSIF TG_OP = 'UPDATE' THEN
                v_before := to_jsonb(OLD) - 'created_at' - 'updated_at';
                v_after := to_jsonb(NEW) - 'created_at' - 'updated_at';
            ELSIF TG_OP = 'DELETE' THEN
                v_before := to_jsonb(OLD) - 'created_at' - 'updated_at';
                v_after := NULL;
            END IF;

            -- Insert audit record
            INSERT INTO audit_log (entity_type, entity_id, actor_id, action, before, after)
            VALUES (TG_TABLE_NAME,
                    COALESCE(NEW.id, OLD.id),
                    v_actor_id,
                    TG_OP,
                    v_before,
                    v_after);

            RETURN COALESCE(NEW, OLD);
        END
        $$
        """
    )

    # -------------------------------------------------------------------------
    # Attach audit triggers to existing tables
    # -------------------------------------------------------------------------
    # app_user: audit role changes, disable/delete
    op.execute(
        """
        CREATE TRIGGER audit_app_user
        AFTER INSERT OR UPDATE OR DELETE ON app_user
        FOR EACH ROW EXECUTE FUNCTION audit_trigger_fn()
        """
    )

    # Existing catalog tables (flat schema)
    for tbl in ("brand", "factory", "vitola", "cigar", "lounge"):
        op.execute(
            f"""
            CREATE TRIGGER audit_{tbl}
            AFTER INSERT OR UPDATE OR DELETE ON {tbl}
            FOR EACH ROW EXECUTE FUNCTION audit_trigger_fn()
            """
        )

    # Grant execute on trigger function to cigarlog_app
    op.execute("GRANT EXECUTE ON FUNCTION audit_trigger_fn() TO cigarlog_app")


def downgrade() -> None:
    # Drop triggers
    op.execute("DROP TRIGGER IF EXISTS audit_app_user ON app_user")
    for tbl in ("brand", "factory", "vitola", "cigar", "lounge"):
        op.execute(f"DROP TRIGGER IF EXISTS audit_{tbl} ON {tbl}")

    # Drop function
    op.execute("DROP FUNCTION IF EXISTS audit_trigger_fn()")

    # Drop tables (policies dropped automatically)
    op.execute("DROP TABLE IF EXISTS import_row")
    op.execute("DROP TABLE IF EXISTS import_batch")
    op.execute("DROP TABLE IF EXISTS change_request")
    op.execute("DROP TABLE IF EXISTS audit_log")
    op.execute("DROP TABLE IF EXISTS merge_map")

    # Drop enum types
    op.execute("DROP TYPE IF EXISTS review_status")
    op.execute("DROP TYPE IF EXISTS source_type")
    op.execute("DROP TYPE IF EXISTS growing_method")
    op.execute("DROP TYPE IF EXISTS catalog_status")