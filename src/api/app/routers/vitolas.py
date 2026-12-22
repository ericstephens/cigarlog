from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AppUser, Vitola
from app.deps import get_current_user, get_db
from app.schemas.vitola import VitolaCreate, VitolaResponse, VitolaUpdate
from app.auth.rbac import require_curator_or_admin
from app.utils.pagination import (
    PaginatedResponse,
    apply_cursor_pagination,
    get_next_cursor,
)

router = APIRouter(prefix="/v1/vitolas", tags=["vitolas"])

DEFAULT_LIMIT = 50
MAX_LIMIT = 100


@router.get("", response_model=PaginatedResponse[VitolaResponse])
async def list_vitolas(
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
) -> PaginatedResponse[VitolaResponse]:
    stmt = select(Vitola).order_by(Vitola.name)
    stmt = apply_cursor_pagination(stmt, cursor, limit, (Vitola.name, Vitola.id))
    result = await db.execute(stmt)
    items = result.scalars().all()
    next_cursor = get_next_cursor(items, limit, (Vitola.name, Vitola.id))
    return PaginatedResponse(
        items=[VitolaResponse.model_validate(r) for r in items[:limit]],
        next_cursor=next_cursor,
    )


@router.post("", response_model=VitolaResponse, status_code=status.HTTP_201_CREATED)
async def create_vitola(
    body: VitolaCreate,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> VitolaResponse:
    require_curator_or_admin(current_user)
    vitola = Vitola(**body.model_dump())
    db.add(vitola)
    await db.commit()
    await db.refresh(vitola)
    return VitolaResponse.model_validate(vitola)


@router.patch("/{vitola_id}", response_model=VitolaResponse)
async def update_vitola(
    vitola_id: UUID,
    body: VitolaUpdate,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> VitolaResponse:
    require_curator_or_admin(current_user)
    result = await db.execute(
        select(Vitola).where(Vitola.id == vitola_id)
    )
    vitola = result.scalars().first()
    if vitola is None:
        raise HTTPException(status_code=404, detail="Vitola not found")

    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(vitola, field, value)
    vitola.updated_at = datetime.now(timezone.utc)
    db.add(vitola)
    await db.commit()
    await db.refresh(vitola)
    return VitolaResponse.model_validate(vitola)


@router.delete("/{vitola_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vitola(
    vitola_id: UUID,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    require_curator_or_admin(current_user)
    result = await db.execute(
        select(Vitola).where(Vitola.id == vitola_id)
    )
    vitola = result.scalars().first()
    if vitola is None:
        raise HTTPException(status_code=404, detail="Vitola not found")

    await db.delete(vitola)
    await db.commit()
