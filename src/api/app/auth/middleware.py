"""
Row Level Security identity for the API's database sessions.

RLS policies read app.current_user_id / app.current_role. These are set with
set_config(..., is_local => true), the function form of SET LOCAL: an ordinary
SELECT, so values are bound parameters (no string building) and asyncpg can
prepare it.

Transaction-local settings vanish at commit/rollback, and handlers often commit
and keep querying (e.g. refresh() after commit). So the identity is stored on
the session (session.info) and re-applied by an `after_begin` listener at the
start of every transaction the session opens. See app.db.session.RLSSession.
"""
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncSession

IDENTITY_KEY = "rls_identity"

_IDENTITY_SQL = text(
    "SELECT set_config('app.current_user_id', :user_id, true), "
    "set_config('app.current_role', :role, true)"
)


def _params(identity: tuple[str, str]) -> dict[str, str]:
    user_id, role = identity
    return {"user_id": user_id, "role": role}


def apply_identity_on_begin(session: Any, transaction: Any, connection: Connection) -> None:
    """`after_begin` listener: re-apply the stored identity to each new transaction."""
    identity = session.info.get(IDENTITY_KEY)
    if identity is not None:
        connection.execute(_IDENTITY_SQL, _params(identity))


async def set_transaction_identity(
    session: AsyncSession, user_id: str, role: str
) -> None:
    """
    Bind an RLS identity to this session for the rest of the request.

    Stores it for the after_begin listener (future transactions) and applies it
    now. Errors propagate so the caller can fail closed.
    """
    identity = (user_id, role)
    session.info[IDENTITY_KEY] = identity
    if session.in_transaction():
        # Already inside a transaction: the listener won't fire again for it.
        await session.execute(_IDENTITY_SQL, _params(identity))
    else:
        # Opening the transaction fires after_begin, which applies the identity.
        await session.connection()
