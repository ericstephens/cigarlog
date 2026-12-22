"""Cursor-based pagination utilities per spec §7.

All list endpoints accept:
- limit: max items to return (default 50, max 100)
- cursor: opaque string for next page (base64-encoded)

Response includes:
- items: list of items
- next_cursor: opaque string for next page (null if no more)
"""
import base64
import json
from typing import Generic, Sequence, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    next_cursor: str | None = None


def encode_cursor(values: dict) -> str:
    """Encode cursor dict as base64 JSON string."""
    return base64.urlsafe_b64encode(json.dumps(values, separators=(",", ":")).encode()).decode()


def decode_cursor(cursor: str) -> dict:
    """Decode base64 cursor string back to dict."""
    return json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())


def apply_cursor_pagination(
    stmt,
    cursor: str | None,
    limit: int,
    order_by_cols: Sequence,
) -> tuple:
    """Apply cursor-based pagination to a SQLAlchemy select statement.

    Args:
        stmt: SQLAlchemy select statement
        cursor: Opaque cursor string from previous page
        limit: Maximum number of items to return (+1 to detect if there's a next page)
        order_by_cols: Columns used for ordering (must match cursor fields)

    Returns:
        Tuple of (modified_stmt, next_cursor)
    """
    if cursor:
        cursor_data = decode_cursor(cursor)
        # Build WHERE clause for cursor
        # cursor contains the last item's ordering column values
        conditions = []
        for i, col in enumerate(order_by_cols):
            cursor_val = cursor_data.get(f"c{i}")
            if cursor_val is not None:
                conditions.append(col > cursor_val)
        if conditions:
            from sqlalchemy import and_
            stmt = stmt.where(and_(*conditions))

    # Fetch limit + 1 to detect if there's a next page
    stmt = stmt.limit(limit + 1)
    return stmt


def get_next_cursor(items: Sequence, limit: int, order_by_cols: Sequence) -> str | None:
    """Generate next cursor from last item if there are more results."""
    if len(items) <= limit:
        return None
    last_item = items[-1]
    cursor_data = {}
    for i, col in enumerate(order_by_cols):
        cursor_data[f"c{i}"] = getattr(last_item, col.key)
    return encode_cursor(cursor_data)