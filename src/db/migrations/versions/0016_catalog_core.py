"""Layer 2: Core catalog tables (company only)

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-22

Creates the company table. Other catalog tables (brand, factory, line, etc.)
are created in migration 0011.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import CITEXT, UUID

revision: str = "0016"
down_revision: Union[str, None] = "0014"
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
    # Ensure catalog_status enum exists (created in 0001, but ensure it exists for this migration)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE catalog_status AS ENUM ('draft', 'pending', 'approved', 'rejected', 'archived');
        EXCEPTION
            WHEN duplicate_object THEN NULL;
        END $$;
    """)

    # company
    op.create_table(
        "company",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", CITEXT, nullable=False),
        sa.Column("legal_name", sa.Text, nullable=True),
        sa.Column("country_id", sa.SmallInteger, sa.ForeignKey("country.id", ondelete="SET NULL"), nullable=True),
        sa.Column("parent_company_id", UUID(as_uuid=True), sa.ForeignKey("company.id", ondelete="SET NULL"), nullable=True),
        sa.Column("website", sa.Text, nullable=True),
        *_standard_catalog_columns(),
        sa.CheckConstraint("parent_company_id IS DISTINCT FROM id", name="ck_company_no_self_parent"),
        sa.UniqueConstraint("name", "country_id", name="uq_company_name_country"),
    )
    op.create_index("ix_company_country_id", "company", ["country_id"])
    op.create_index("ix_company_parent_company_id", "company", ["parent_company_id"])


def downgrade() -> None:
    op.drop_table("company")