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

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import literal, tuple_

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    next_cursor: str | None = None


def encode_cursor(values: Sequence) -> str:
    """Encode the last row's sort values as an opaque string."""
    payload = json.dumps([str(v) for v in values], separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode()).decode()


def decode_cursor(cursor: str, order_by_cols: Sequence) -> list:
    """Decode a cursor to typed sort values; 400 if it isn't one of ours."""
    try:
        values = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ValueError("not a list of strings")
        return [
            col.type.python_type(v) for col, v in zip(order_by_cols, values, strict=True)
        ]
    except ValueError as exc:  # includes base64, unicode and JSON decode errors
        raise HTTPException(status_code=400, detail="Invalid cursor") from exc


def apply_cursor_pagination(
    stmt,
    cursor: str | None,
    limit: int,
    order_by_cols: Sequence,
):
    """Order a select by order_by_cols and restrict it to the page after cursor.

    order_by_cols must be non-nullable and end in a unique column, so that rows
    with equal names still have a fixed order. Fetches limit + 1 rows, which
    lets get_next_cursor detect a next page.
    """
    if cursor:
        values = decode_cursor(cursor, order_by_cols)
        # Row comparison: (name, id) > (x, y), not name > x AND id > y.
        stmt = stmt.where(
            tuple_(*order_by_cols)
            > tuple_(*(literal(v, col.type) for col, v in zip(order_by_cols, values)))
        )
    return stmt.order_by(*order_by_cols).limit(limit + 1)


def get_next_cursor(items: Sequence, limit: int, order_by_cols: Sequence) -> str | None:
    """Cursor for the last row of this page, or None if there is no next page."""
    if len(items) <= limit:
        return None
    last_item = items[limit - 1]
    return encode_cursor([getattr(last_item, col.key) for col in order_by_cols])
