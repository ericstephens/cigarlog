"""Make adult_attested_at nullable until real collection

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-22

Per spec FR-A2, the 21+ attestation must be explicitly collected.
The current login function sets it to now() without user action.
Make it nullable until the real collection UI is implemented.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0014"
down_revision: Union[str, None] = "0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Make adult_attested_at nullable
    op.execute(
        """
        ALTER TABLE app_user
        ALTER COLUMN adult_attested_at DROP NOT NULL
        """
    )


def downgrade() -> None:
    # Set a default for existing NULLs then make NOT NULL
    op.execute(
        """
        UPDATE app_user SET adult_attested_at = created_at WHERE adult_attested_at IS NULL
        """
    )
    op.execute(
        """
        ALTER TABLE app_user
        ALTER COLUMN adult_attested_at SET NOT NULL
        """
    )