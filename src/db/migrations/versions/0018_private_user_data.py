"""Layer 3: Private user data tables

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-22

Creates private user data tables:
- smoke_log
- user_product
- tag
- smoke_log_tag
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0018"
down_revision: Union[str, None] = "0019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # smoke_log
    op.create_table(
        "smoke_log",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", UUID(as_uuid=True), sa.ForeignKey("product.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("smoked_on", sa.Date, nullable=False),
        sa.Column("smoked_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("rating", sa.SmallInteger, nullable=True),
        sa.Column("perceived_strength_id", sa.SmallInteger, sa.ForeignKey("strength_level.id", ondelete="SET NULL"), nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("retailer_id", UUID(as_uuid=True), sa.ForeignKey("retailer.id", ondelete="SET NULL"), nullable=True),
        sa.Column("client_request_id", UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("user_id", "client_request_id", name="uq_smoke_log_user_client"),
    )
    op.create_index("ix_smoke_log_user_smoked_on", "smoke_log", ["user_id", "smoked_on"])
    op.create_index("ix_smoke_log_user_product", "smoke_log", ["user_id", "product_id"])
    op.create_index("ix_smoke_log_product", "smoke_log", ["product_id"])
    op.create_index("ix_smoke_log_smoked_on", "smoke_log", ["smoked_on"])
    op.create_index("ix_smoke_log_user_retailer", "smoke_log", ["user_id", "retailer_id"])

    # user_product
    op.create_table(
        "user_product",
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, primary_key=True),
        sa.Column("product_id", UUID(as_uuid=True), sa.ForeignKey("product.id", ondelete="RESTRICT"), nullable=False, primary_key=True),
        sa.Column("daily_driver", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("note_ref", sa.Text, nullable=True),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_user_product_product", "user_product", ["product_id"])

    # tag
    op.create_table(
        "tag",
        sa.Column("id", sa.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("user_id", "name", name="uq_tag_user_name"),
    )
    op.create_index("ix_tag_user_id", "tag", ["user_id"])

    # smoke_log_tag
    op.create_table(
        "smoke_log_tag",
        sa.Column("smoke_log_id", UUID(as_uuid=True), sa.ForeignKey("smoke_log.id", ondelete="CASCADE"), nullable=False, primary_key=True),
        sa.Column("tag_id", UUID(as_uuid=True), sa.ForeignKey("tag.id", ondelete="CASCADE"), nullable=False, primary_key=True),
    )

    # Enable RLS on per-user tables
    for tbl in ("smoke_log", "user_product", "tag", "smoke_log_tag"):
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY")

    # smoke_log policies
    op.execute(
        """
        CREATE POLICY smoke_log_select ON smoke_log FOR SELECT
          USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY smoke_log_insert ON smoke_log FOR INSERT
          WITH CHECK (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY smoke_log_update ON smoke_log FOR UPDATE
          USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
          WITH CHECK (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY smoke_log_delete ON smoke_log FOR DELETE
          USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )

    # user_product policies
    op.execute(
        """
        CREATE POLICY user_product_select ON user_product FOR SELECT
          USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY user_product_insert ON user_product FOR INSERT
          WITH CHECK (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY user_product_update ON user_product FOR UPDATE
          USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
          WITH CHECK (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY user_product_delete ON user_product FOR DELETE
          USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )

    # tag policies
    op.execute(
        """
        CREATE POLICY tag_select ON tag FOR SELECT
          USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY tag_insert ON tag FOR INSERT
          WITH CHECK (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY tag_update ON tag FOR UPDATE
          USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
          WITH CHECK (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE POLICY tag_delete ON tag FOR DELETE
          USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
        """
    )

    # smoke_log_tag policies (via smoke_log and tag)
    op.execute(
        """
        CREATE POLICY smoke_log_tag_select ON smoke_log_tag FOR SELECT
          USING (
            smoke_log_id IN (
              SELECT id FROM smoke_log
              WHERE user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
          )
        """
    )
    op.execute(
        """
        CREATE POLICY smoke_log_tag_insert ON smoke_log_tag FOR INSERT
          WITH CHECK (
            smoke_log_id IN (
              SELECT id FROM smoke_log
              WHERE user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
          )
        """
    )
    op.execute(
        """
        CREATE POLICY smoke_log_tag_update ON smoke_log_tag FOR UPDATE
          USING (
            smoke_log_id IN (
              SELECT id FROM smoke_log
              WHERE user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
          )
          WITH CHECK (
            smoke_log_id IN (
              SELECT id FROM smoke_log
              WHERE user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
          )
        """
    )
    op.execute(
        """
        CREATE POLICY smoke_log_tag_delete ON smoke_log_tag FOR DELETE
          USING (
            smoke_log_id IN (
              SELECT id FROM smoke_log
              WHERE user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
            )
          )
        """
    )


def downgrade() -> None:
    op.drop_table("smoke_log_tag")
    op.drop_table("tag")
    op.drop_table("user_product")
    op.drop_table("smoke_log")