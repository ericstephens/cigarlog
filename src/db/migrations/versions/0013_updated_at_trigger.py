"""Add updated_at trigger for all tables with updated_at column

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-22

Ensures updated_at is automatically maintained by the database, not just the app.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0013"
down_revision: Union[str, None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create the trigger function
    op.execute(
        """
        CREATE OR REPLACE FUNCTION update_updated_at_column()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END;
        $$
        """
    )

    # Apply only to tables that exist in the current schema
    tables_with_updated_at = [
        "app_user",
        "brand",
        "factory",
        "vitola",
        "cigar",
        "lounge",
        "change_request",
        "import_batch",
    ]

    for table in tables_with_updated_at:
        op.execute(
            f"""
            DROP TRIGGER IF EXISTS update_{table}_updated_at ON {table};
            CREATE TRIGGER update_{table}_updated_at
            BEFORE UPDATE ON {table}
            FOR EACH ROW
            EXECUTE FUNCTION update_updated_at_column();
            """
        )


def downgrade() -> None:
    tables_with_updated_at = [
        "app_user",
        "brand",
        "factory",
        "vitola",
        "cigar",
        "lounge",
        "change_request",
        "import_batch",
    ]

    for table in tables_with_updated_at:
        op.execute(f"DROP TRIGGER IF EXISTS update_{table}_updated_at ON {table};")

    op.execute("DROP FUNCTION IF EXISTS update_updated_at_column()")