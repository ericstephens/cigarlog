"""Cigar, vitola, brand, factory, line, and related tables

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-22

Creates the cigar table and related tables needed for audit logging:
- vocabulary tables (release_type, etc.)
- vitola (enhanced)
- brand (enhanced)
- factory (enhanced)
- line
- cigar
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import CITEXT, UUID, JSONB, SMALLINT, INTEGER, NUMERIC, TEXT, TIMESTAMP
from sqlalchemy import text

revision: str = "0011"
down_revision: Union[str, None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _standard_catalog_columns() -> list:
    """Return standard columns for catalog tables."""
    # catalog_status enum already created in migration 0001
    # Use TEXT for status to avoid enum creation issues
    return [
        sa.Column("status", sa.Text, nullable=False, server_default="pending"),
        sa.Column("created_by", sa.UUID(as_uuid=True), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_by", sa.UUID(as_uuid=True), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("archived_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    ]


def _standard_columns() -> list:
    """Standard columns for non-catalog tables."""
    return [
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    ]


def _create_vocabulary_tables() -> None:
    """Create vocabulary tables if they don't exist."""
    # release_type
    op.create_table(
        "release_type",
        sa.Column("id", sa.SmallInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("code", sa.Text, nullable=False, unique=True),
        sa.Column("label", sa.Text, nullable=False),
    )
    op.execute("""
        INSERT INTO release_type (code, label) VALUES 
        ('core', 'Core'), ('limited', 'Limited'), ('annual', 'Annual'), 
        ('regional', 'Regional'), ('retailer_exclusive', 'Retailer Exclusive')
        ON CONFLICT (code) DO NOTHING;
    """)

    # strength_level
    op.create_table(
        "strength_level",
        sa.Column("id", sa.SmallInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("code", sa.Text, nullable=False, unique=True),
        sa.Column("label", sa.Text, nullable=False),
        sa.Column("ordinal", sa.SmallInteger, nullable=False, unique=True),
    )
    op.execute("""
        INSERT INTO strength_level (code, label, ordinal) VALUES 
        ('mild', 'Mild', 1), ('mild-medium', 'Mild-Medium', 2), ('medium', 'Medium', 3),
        ('medium-full', 'Medium-Full', 4), ('full', 'Full', 5)
        ON CONFLICT (code) DO NOTHING;
    """)

    # component_role
    op.create_table(
        "component_role",
        sa.Column("id", SMALLINT, sa.Identity(always=True), primary_key=True),
        sa.Column("name", CITEXT, nullable=False, unique=True),
    )
    op.execute("""
        INSERT INTO component_role (name) VALUES ('wrapper'), ('binder'), ('filler')
        ON CONFLICT (name) DO NOTHING;
    """)

    # verification_level
    op.create_table(
        "verification_level",
        sa.Column("id", SMALLINT, sa.Identity(always=True), primary_key=True),
        sa.Column("name", CITEXT, nullable=False, unique=True),
    )
    op.execute("""
        INSERT INTO verification_level (name) VALUES ('verified'), ('reported'), ('unverified')
        ON CONFLICT (name) DO NOTHING;
    """)

    # source_type
    op.create_table(
        "source_type",
        sa.Column("id", SMALLINT, sa.Identity(always=True), primary_key=True),
        sa.Column("code", sa.Text, nullable=False, unique=True),
        sa.Column("label", sa.Text, nullable=False),
    )
    op.execute("""
        INSERT INTO source_type (code, label) VALUES 
        ('manufacturer', 'Manufacturer'), ('packaging', 'Packaging'), 
        ('retailer', 'Retailer'), ('review', 'Review'), ('community', 'Community'), ('other', 'Other')
        ON CONFLICT (code) DO NOTHING;
    """)

    # growing_method
    op.create_table(
        "growing_method",
        sa.Column("id", SMALLINT, sa.Identity(always=True), primary_key=True),
        sa.Column("name", CITEXT, nullable=False, unique=True),
    )
    op.execute("""
        INSERT INTO growing_method (name) VALUES ('sun_grown'), ('shade_grown'), ('unspecified')
        ON CONFLICT (name) DO NOTHING;
    """)

    # leaf_varietal
    op.create_table(
        "leaf_varietal",
        sa.Column("id", SMALLINT, sa.Identity(always=True), primary_key=True),
        sa.Column("name", CITEXT, nullable=False, unique=True),
    )

    # leaf_color
    op.create_table(
        "leaf_color",
        sa.Column("id", SMALLINT, sa.Identity(always=True), primary_key=True),
        sa.Column("name", CITEXT, nullable=False, unique=True),
        sa.Column("ordinal", SMALLINT, nullable=False, unique=True),
    )

    # leaf_priming
    op.create_table(
        "leaf_priming",
        sa.Column("id", SMALLINT, sa.Identity(always=True), primary_key=True),
        sa.Column("name", CITEXT, nullable=False, unique=True),
        sa.Column("ordinal", SMALLINT, nullable=False, unique=True),
    )

    # shape
    op.create_table(
        "shape",
        sa.Column("id", SMALLINT, sa.Identity(always=True), primary_key=True),
        sa.Column("name", CITEXT, nullable=False, unique=True),
    )

    # country
    op.create_table(
        "country",
        sa.Column("id", SMALLINT, sa.Identity(always=True), primary_key=True),
        sa.Column("iso2", sa.CHAR(2), nullable=False, unique=True),
        sa.Column("name", CITEXT, nullable=False, unique=True),
    )

    # growing_region
    op.create_table(
        "growing_region",
        sa.Column("id", SMALLINT, sa.Identity(always=True), primary_key=True),
        sa.Column("country_id", SMALLINT, sa.ForeignKey("country.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", CITEXT, nullable=False),
        sa.UniqueConstraint("country_id", "name", name="uq_growing_region_country_name"),
        sa.UniqueConstraint("country_id", "id", name="uq_growing_region_country_id"),
    )
    op.create_index("ix_growing_region_country_id", "growing_region", ["country_id"])

    # leaf_varietal (already created above)
    # leaf_color (already created above)
    # leaf_priming (already created above)
    # shape (already created above)
    # strength_level (already created above)
    # release_type (already created above)
    # component_role (already created above)
    # verification_level (already created above)
    # source_type (already created above)
    # growing_method (already created above)
    # leaf_varietal (already created above)
    # leaf_color (already created above)
    # leaf_priming (already created above)
    # shape (already created above)


def upgrade() -> None:
    # Create vocabulary tables first (needed for foreign keys)
    _create_vocabulary_tables()

    # vitola (enhanced)
    op.create_table(
        "vitola",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", CITEXT, nullable=False),
        sa.Column("length_inches", NUMERIC(4, 2), nullable=True),
        sa.Column("ring_gauge", INTEGER, nullable=True),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        sa.Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        sa.Column("deleted_at", TIMESTAMP(timezone=True), nullable=True),
    )

    # brand (enhanced)
    op.create_table(
        "brand",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
        sa.Column("name", CITEXT, nullable=False),
        sa.Column("country", TEXT, nullable=True),
        sa.Column("website", TEXT, nullable=True),
        sa.Column("notes", TEXT, nullable=True),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        sa.Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        sa.Column("deleted_at", TIMESTAMP(timezone=True), nullable=True),
        sa.UniqueConstraint("name", name="uq_brand_name"),
    )

    # factory (enhanced)
    op.create_table(
        "factory",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
        sa.Column("name", CITEXT, nullable=False),
        sa.Column("city", TEXT, nullable=True),
        sa.Column("country", TEXT, nullable=True),
        sa.Column("notes", TEXT, nullable=True),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        sa.Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        sa.Column("deleted_at", TIMESTAMP(timezone=True), nullable=True),
    )

    # line
    op.create_table(
        "line",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
        sa.Column("brand_id", UUID(as_uuid=True), sa.ForeignKey("brand.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", CITEXT, nullable=False),
        sa.Column("release_type_id", SMALLINT, sa.ForeignKey("release_type.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("introduced_year", SMALLINT, nullable=True),
        sa.Column("discontinued_year", SMALLINT, nullable=True),
        sa.Column("description", TEXT, nullable=True),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        sa.Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        sa.Column("deleted_at", TIMESTAMP(timezone=True), nullable=True),
        sa.UniqueConstraint("brand_id", "name", name="uq_line_brand_name"),
        sa.CheckConstraint("discontinued_year IS NULL OR introduced_year IS NULL OR discontinued_year >= introduced_year", name="ck_line_years"),
    )
    op.create_index("ix_line_brand_id", "line", ["brand_id"])
    op.create_index("ix_line_release_type_id", "line", ["release_type_id"])

    # cigar
    op.create_table(
        "cigar",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
        sa.Column("name", CITEXT, nullable=False),
        sa.Column("brand_id", UUID(as_uuid=True), sa.ForeignKey("brand.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("factory_id", UUID(as_uuid=True), sa.ForeignKey("factory.id", ondelete="SET NULL"), nullable=True),
        sa.Column("vitola_id", UUID(as_uuid=True), sa.ForeignKey("vitola.id", ondelete="SET NULL"), nullable=True),
        sa.Column("line_id", UUID(as_uuid=True), sa.ForeignKey("line.id", ondelete="SET NULL"), nullable=True),
        sa.Column("wrapper", TEXT, nullable=True),
        sa.Column("binder_origin", TEXT, nullable=True),
        sa.Column("filler_origin", TEXT, nullable=True),
        sa.Column("strength", TEXT, nullable=True),
        sa.Column("msrp", NUMERIC(10, 2), nullable=True),
        sa.Column("description", TEXT, nullable=True),
        sa.Column("created_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        sa.Column("updated_at", TIMESTAMP(timezone=True), nullable=False, server_default=text("now()")),
        sa.Column("deleted_at", TIMESTAMP(timezone=True), nullable=True),
    )
    op.create_index("ix_cigar_brand_id", "cigar", ["brand_id"])
    op.create_index("ix_cigar_factory_id", "cigar", ["factory_id"])
    op.create_index("ix_cigar_vitola_id", "cigar", ["vitola_id"])
    op.create_index("ix_cigar_line_id", "cigar", ["line_id"])




def downgrade() -> None:
    op.drop_index("ix_cigar_vitola_id", table_name="cigar")
    op.drop_index("ix_cigar_factory_id", table_name="cigar")
    op.drop_index("ix_cigar_brand_id", table_name="cigar")
    op.drop_index("ix_cigar_line_id", table_name="cigar")
    op.drop_table("cigar")
    op.drop_table("line")
    op.drop_table("factory")
    op.drop_table("brand")
    op.drop_table("vitola")
    op.drop_table("release_type")
    op.drop_table("strength_level")
    op.drop_table("component_role")
    op.drop_table("verification_level")
    op.drop_table("source_type")
    op.drop_table("growing_method")
    op.drop_table("leaf_varietal")
    op.drop_table("leaf_color")
    op.drop_table("leaf_priming")
    op.drop_table("shape")
    op.drop_table("growing_region")
    op.drop_table("country")