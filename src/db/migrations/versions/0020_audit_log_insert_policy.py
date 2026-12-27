"""let the audit trigger write when its owner is not a superuser

Revision ID: 0020
Revises: 0018
Create Date: 2026-12-27 00:00:00.000000

audit_trigger_fn() (0012) is SECURITY DEFINER and owned by the migration role.
audit_log has FORCE ROW LEVEL SECURITY and no INSERT policy, so the trigger only
works when that owner is a superuser. The RDS master user is not one, so there
every audited write fails, and that includes the first login.

Admit the owner only. If the function ever gets another owner, the policy must
follow it.

Also stop cigarlog_app from forging audit rows. It could attach the function to
its own temp table and have the function write any row. Existing triggers do not
need EXECUTE; only CREATE TRIGGER checks it.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0020"
down_revision: Union[str, None] = "0018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "CREATE POLICY audit_log_trigger_insert ON audit_log "
        "FOR INSERT TO CURRENT_USER WITH CHECK (true)"
    )
    op.execute("REVOKE EXECUTE ON FUNCTION audit_trigger_fn() FROM PUBLIC, cigarlog_app")


def downgrade() -> None:
    op.execute("GRANT EXECUTE ON FUNCTION audit_trigger_fn() TO PUBLIC, cigarlog_app")
    op.execute("DROP POLICY IF EXISTS audit_log_trigger_insert ON audit_log")
