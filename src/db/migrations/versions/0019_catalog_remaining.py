"""Layer 2: Remaining catalog tables

Revision ID: 0019
Revises: 0017
Create Date: 2026-12-22

Creates remaining catalog tables:
- size
- product
- retailer
- source
- source link tables (line_source, blend_source, product_source)
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import CITEXT, UUID

revision: str = "0019"
down_revision: Union[str, None] = "0017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _standard_catalog_columns() -> list:
    return [
        sa.Column("status", sa.Text, nullable=False, server_default="pending"),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_by", UUID(as_uuid=True), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("archived_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    ]


def upgrade() -> None:
    # size
    op.create_table(
        "size",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("length_in", sa.Numeric(6, 4), nullable=False),
        sa.Column("ring_gauge", sa.SmallInteger, nullable=False),
        sa.Column("shape_id", sa.SmallInteger, sa.ForeignKey("shape.id", ondelete="RESTRICT"), nullable=False),
        *_standard_catalog_columns(),
        sa.CheckConstraint("length_in > 0", name="ck_size_length_positive"),
        sa.CheckConstraint("ring_gauge BETWEEN 10 AND 100", name="ck_size_ring_gauge"),
        sa.UniqueConstraint("length_in", "ring_gauge", "shape_id", name="uq_size_dimensions"),
    )
    op.create_index("ix_size_shape_id", "size", ["shape_id"])

    # product
    op.create_table(
        "product",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("blend_id", UUID(as_uuid=True), sa.ForeignKey("blend.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("size_id", UUID(as_uuid=True), sa.ForeignKey("size.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("vitola_name", CITEXT, nullable=False),
        sa.Column("gtin", sa.Text, nullable=True),
        sa.Column("is_discontinued", sa.Boolean, nullable=False, server_default="false"),
        *_standard_catalog_columns(),
        sa.UniqueConstraint("blend_id", "vitola_name", name="uq_product_blend_vitola"),
    )
    op.create_index("ix_product_blend_id", "product", ["blend_id"])
    op.create_index("ix_product_size_id", "product", ["size_id"])

    # retailer
    op.create_table(
        "retailer",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", CITEXT, nullable=False, unique=True),
        sa.Column("kind", sa.Text, nullable=True),
        sa.Column("url", sa.Text, nullable=True),
        *_standard_catalog_columns(),
        sa.CheckConstraint("kind IN ('shop','online','event','gift','other')", name="ck_retailer_kind"),
    )

    # source
    op.create_table(
        "source",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("url", sa.Text, nullable=True),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("publisher", sa.Text, nullable=True),
        sa.Column("source_type", sa.Text, nullable=False),
        sa.Column("retrieved_on", sa.Date, nullable=True),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("url", name="uq_source_url"),
    )
    op.create_index("ix_source_created_by", "source", ["created_by"])
    op.create_index("ix_source_source_type", "source", ["source_type"])

    # line_source
    op.create_table(
        "line_source",
        sa.Column("line_id", UUID(as_uuid=True), sa.ForeignKey("line.id", ondelete="CASCADE"), nullable=False, primary_key=True),
        sa.Column("source_id", UUID(as_uuid=True), sa.ForeignKey("source.id", ondelete="CASCADE"), nullable=False, primary_key=True),
    )

    # blend_source
    op.create_table(
        "blend_source",
        sa.Column("blend_id", UUID(as_uuid=True), sa.ForeignKey("blend.id", ondelete="CASCADE"), nullable=False, primary_key=True),
        sa.Column("source_id", UUID(as_uuid=True), sa.ForeignKey("source.id", ondelete="CASCADE"), nullable=False, primary_key=True),
    )

    # product_source
    op.create_table(
        "product_source",
        sa.Column("product_id", UUID(as_uuid=True), sa.ForeignKey("product.id", ondelete="CASCADE"), nullable=False, primary_key=True),
        sa.Column("source_id", UUID(as_uuid=True), sa.ForeignKey("source.id", ondelete="CASCADE"), nullable=False, primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("product_source")
    op.drop_table("blend_source")
    op.drop_table("line_source")
    op.drop_table("source")
    op.drop_table("retailer")
    op.drop_table("product")
    op.drop_table("size")