from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AppUser, Lounge
from app.deps import get_current_user, get_db
from app.schemas.lounge import LoungeCreate, LoungeResponse, LoungeUpdate
from app.auth.rbac import require_curator_or_admin
from app.utils.pagination import (
    PaginatedResponse,
    apply_cursor_pagination,
    get_next_cursor,
)

router = APIRouter(prefix="/v1/lounges", tags=["lounges"])

DEFAULT_LIMIT = 50
MAX_LIMIT = 100


@router.get("", response_model=PaginatedResponse[LoungeResponse])
async def list_lounges(
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
) -> PaginatedResponse[LoungeResponse]:
    stmt = select(Lounge).where(Lounge.deleted_at.is_(None)).order_by(Lounge.name)
    stmt = apply_cursor_pagination(stmt, cursor, limit, (Lounge.name, Lounge.id))
    result = await db.execute(stmt)
    items = result.scalars().all()
    next_cursor = get_next_cursor(items, limit, (Lounge.name, Lounge.id))
    return PaginatedResponse(
        items=[LoungeResponse.model_validate(r) for r in items[:limit]],
        next_cursor=next_cursor,
    )


@router.post("", response_model=LoungeResponse, status_code=status.HTTP_201_CREATED)
async def create_lounge(
    body: LoungeCreate,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LoungeResponse:
    require_curator_or_admin(current_user)
    lounge = Lounge(**body.model_dump())
    db.add(lounge)
    await db.commit()
    await db.refresh(lounge)
    return LoungeResponse.model_validate(lounge)


@router.patch("/{lounge_id}", response_model=LoungeResponse)
async def update_lounge(
    lounge_id: UUID,
    body: LoungeUpdate,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LoungeResponse:
    require_curator_or_admin(current_user)
    result = await db.execute(
        select(Lounge).where(Lounge.id == lounge_id, Lounge.deleted_at.is_(None))
    )
    lounge = result.scalars().first()
    if lounge is None:
        raise HTTPException(status_code=404, detail="Lounge not found")

    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(lounge, field, value)
    lounge.updated_at = datetime.now(timezone.utc)
    db.add(lounge)
    await db.commit()
    await db.refresh(lounge)
    return LoungeResponse.model_validate(lounge)


@router.delete("/{lounge_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lounge(
    lounge_id: UUID,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    require_curator_or_admin(current_user)
    result = await db.execute(
        select(Lounge).where(Lounge.id == lounge_id, Lounge.deleted_at.is_(None))
    )
    lounge = result.scalars().first()
    if lounge is None:
        raise HTTPException(status_code=404, detail="Lounge not found")

    lounge.deleted_at = datetime.now(timezone.utc)
    db.add(lounge)
    await db.commit()
