"""
Helpers to set app.current_user_id and app.current_role as PostgreSQL
transaction-local settings for Row Level Security.
These are called from deps.py get_current_user, not as ASGI middleware, because
they must run inside the SQLAlchemy transaction context.
"""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def set_transaction_identity(
    session: AsyncSession, user_id: str, role: str
) -> None:
    """
    Set Postgres transaction-local variables for row-level security.

    Uses set_config(..., is_local => true), the function form of SET LOCAL.
    Unlike SET, it is an ordinary SELECT, so values are bound parameters
    (no string building) and asyncpg can prepare it.

    The settings last until the current transaction ends (commit/rollback).
    """
    await session.execute(
        text(
            "SELECT set_config('app.current_user_id', :user_id, true), "
            "set_config('app.current_role', :role, true)"
        ),
        {"user_id": user_id, "role": role},
    )
