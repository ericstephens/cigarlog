from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AppUser, Cigar
from app.deps import get_current_user, get_db
from app.schemas.cigar import CigarCreate, CigarResponse, CigarUpdate
from app.auth.rbac import require_curator_or_admin
from app.utils.pagination import (
    PaginatedResponse,
    apply_cursor_pagination,
    get_next_cursor,
)

router = APIRouter(prefix="/v1/cigars", tags=["cigars"])

DEFAULT_LIMIT = 50
MAX_LIMIT = 100


@router.get("", response_model=PaginatedResponse[CigarResponse])
async def list_cigars(
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
) -> PaginatedResponse[CigarResponse]:
    stmt = select(Cigar).where(Cigar.deleted_at.is_(None)).order_by(Cigar.name)
    stmt = apply_cursor_pagination(stmt, cursor, limit, (Cigar.name, Cigar.id))
    result = await db.execute(stmt)
    items = result.scalars().all()
    next_cursor = get_next_cursor(items, limit, (Cigar.name, Cigar.id))
    return PaginatedResponse(
        items=[CigarResponse.model_validate(r) for r in items[:limit]],
        next_cursor=next_cursor,
    )


@router.post("", response_model=CigarResponse, status_code=status.HTTP_201_CREATED)
async def create_cigar(
    body: CigarCreate,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CigarResponse:
    require_curator_or_admin(current_user)
    cigar = Cigar(**body.model_dump())
    db.add(cigar)
    await db.commit()
    await db.refresh(cigar)
    return CigarResponse.model_validate(cigar)


@router.patch("/{cigar_id}", response_model=CigarResponse)
async def update_cigar(
    cigar_id: UUID,
    body: CigarUpdate,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CigarResponse:
    require_curator_or_admin(current_user)
    result = await db.execute(
        select(Cigar).where(Cigar.id == cigar_id, Cigar.deleted_at.is_(None))
    )
    cigar = result.scalars().first()
    if cigar is None:
        raise HTTPException(status_code=404, detail="Cigar not found")

    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(cigar, field, value)
    cigar.updated_at = datetime.now(timezone.utc)
    db.add(cigar)
    await db.commit()
    await db.refresh(cigar)
    return CigarResponse.model_validate(cigar)


@router.delete("/{cigar_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_cigar(
    cigar_id: UUID,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    require_curator_or_admin(current_user)
    result = await db.execute(
        select(Cigar).where(Cigar.id == cigar_id, Cigar.deleted_at.is_(None))
    )
    cigar = result.scalars().first()
    if cigar is None:
        raise HTTPException(status_code=404, detail="Cigar not found")

    cigar.deleted_at = datetime.now(timezone.utc)
    db.add(cigar)
    await db.commit()
