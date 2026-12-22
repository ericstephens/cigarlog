"""Layer 2: Leaf, blend, blend_component tables

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-22

Creates leaf, blend, blend_component tables and related triggers.
Uses existing enum types (created in migration 0015) via TEXT columns.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import CITEXT, UUID

revision: str = "0017"
down_revision: Union[str, None] = "0016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _standard_catalog_columns() -> list:
    """Return standard columns for catalog tables."""
    # catalog_status enum already created in migration 0001
    # Use TEXT for status to avoid enum creation issues
    return [
        sa.Column("status", sa.Text, nullable=False, server_default="pending"),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_by", UUID(as_uuid=True), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("archived_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    ]


def upgrade() -> None:
    # leaf
    op.create_table(
        "leaf",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("country_id", sa.SmallInteger, sa.ForeignKey("country.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("growing_region_id", sa.SmallInteger, nullable=True),
        sa.Column("varietal_id", sa.SmallInteger, sa.ForeignKey("leaf_varietal.id", ondelete="SET NULL"), nullable=True),
        sa.Column("color_id", sa.SmallInteger, sa.ForeignKey("leaf_color.id", ondelete="SET NULL"), nullable=True),
        # growing_method enum already exists in DB (created in 0015)
        sa.Column("growing_method", sa.Text, nullable=False, server_default="unspecified"),
        *_standard_catalog_columns(),
        sa.ForeignKeyConstraint(
            ["country_id", "growing_region_id"],
            ["growing_region.country_id", "growing_region.id"],
            name="fk_leaf_growing_region",
        ),
        sa.UniqueConstraint(
            "country_id", "growing_region_id", "varietal_id", "color_id", "growing_method",
            name="uq_leaf_composition",
        ),
    )
    op.create_index("ix_leaf_country_id", "leaf", ["country_id"])
    op.create_index("ix_leaf_growing_region_id", "leaf", ["growing_region_id"])
    op.create_index("ix_leaf_varietal_id", "leaf", ["varietal_id"])
    op.create_index("ix_leaf_color_id", "leaf", ["color_id"])

    # blend
    op.create_table(
        "blend",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("line_id", UUID(as_uuid=True), sa.ForeignKey("line.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", CITEXT, nullable=False, server_default="Standard"),
        sa.Column("strength_level_id", sa.SmallInteger, sa.ForeignKey("strength_level.id", ondelete="SET NULL"), nullable=True),
        sa.Column("valid_from_year", sa.SmallInteger, nullable=True),
        sa.Column("valid_to_year", sa.SmallInteger, nullable=True),
        *_standard_catalog_columns(),
        sa.CheckConstraint("valid_to_year IS NULL OR valid_from_year IS NULL OR valid_to_year >= valid_from_year", name="ck_blend_years"),
        sa.UniqueConstraint("line_id", "name", "valid_from_year", name="uq_blend_line_name_year"),
    )
    op.create_index("ix_blend_line_id", "blend", ["line_id"])
    op.create_index("ix_blend_strength_level_id", "blend", ["strength_level_id"])

    # blend_component
    op.create_table(
        "blend_component",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("blend_id", UUID(as_uuid=True), sa.ForeignKey("blend.id", ondelete="CASCADE"), nullable=False),
        # component_role enum already exists in DB (created in 0015)
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("leaf_id", UUID(as_uuid=True), sa.ForeignKey("leaf.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("priming_id", sa.SmallInteger, sa.ForeignKey("leaf_priming.id", ondelete="SET NULL"), nullable=True),
        sa.Column("sort_order", sa.SmallInteger, nullable=False, server_default="0"),
        # verification_level enum already exists in DB (created in 0015)
        sa.Column("verification", sa.Text, nullable=False, server_default="unverified"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_blend_component_blend_id", "blend_component", ["blend_id"])
    op.create_index("ix_blend_component_leaf_id", "blend_component", ["leaf_id"])
    op.create_index("ix_blend_component_priming_id", "blend_component", ["priming_id"])

    # Unique constraints for blend_component
    op.create_index(
        "uq_blend_component_wrapper_binder",
        "blend_component",
        ["blend_id", "role"],
        unique=True,
        postgresql_where=sa.text("role IN ('wrapper','binder')"),
    )
    op.create_index(
        "uq_blend_component_filler",
        "blend_component",
        ["blend_id", "leaf_id", "priming_id"],
        unique=True,
        postgresql_where=sa.text("role = 'filler'"),
    )

    # Blend completeness trigger function
    op.execute("""
    CREATE OR REPLACE FUNCTION assert_blend_complete()
    RETURNS trigger
    LANGUAGE plpgsql
    AS $$
    BEGIN
        IF NEW.status = 'approved' AND (
             (SELECT count(*) FROM blend_component WHERE blend_id = NEW.id AND role = 'wrapper') <> 1
          OR (SELECT count(*) FROM blend_component WHERE blend_id = NEW.id AND role = 'binder')  <> 1
          OR (SELECT count(*) FROM blend_component WHERE blend_id = NEW.id AND role = 'filler')  < 1) THEN
            RAISE EXCEPTION 'blend % needs one wrapper, one binder and at least one filler', NEW.id
              USING ERRCODE = 'check_violation';
        END IF;
        RETURN NULL;
    END $$;
    """)

    op.execute("""
    CREATE CONSTRAINT TRIGGER blend_complete_on_approval
    AFTER INSERT OR UPDATE OF status ON blend
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION assert_blend_complete();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS blend_complete_on_approval ON blend;")
    op.execute("DROP FUNCTION IF EXISTS assert_blend_complete();")
    op.drop_table("blend_component")
    op.drop_table("blend")
    op.drop_table("leaf")