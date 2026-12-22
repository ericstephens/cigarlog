from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AppUser, Factory
from app.deps import get_current_user, get_db
from app.schemas.factory import FactoryCreate, FactoryResponse, FactoryUpdate
from app.auth.rbac import require_curator_or_admin
from app.utils.pagination import (
    PaginatedResponse,
    apply_cursor_pagination,
    get_next_cursor,
)

router = APIRouter(prefix="/v1/factories", tags=["factories"])

DEFAULT_LIMIT = 50
MAX_LIMIT = 100


@router.get("", response_model=PaginatedResponse[FactoryResponse])
async def list_factories(
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
) -> PaginatedResponse[FactoryResponse]:
    stmt = select(Factory).where(Factory.deleted_at.is_(None)).order_by(Factory.name)
    stmt = apply_cursor_pagination(stmt, cursor, limit, (Factory.name, Factory.id))
    result = await db.execute(stmt)
    items = result.scalars().all()
    next_cursor = get_next_cursor(items, limit, (Factory.name, Factory.id))
    return PaginatedResponse(
        items=[FactoryResponse.model_validate(r) for r in items[:limit]],
        next_cursor=next_cursor,
    )


@router.post("", response_model=FactoryResponse, status_code=status.HTTP_201_CREATED)
async def create_factory(
    body: FactoryCreate,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FactoryResponse:
    require_curator_or_admin(current_user)
    factory = Factory(**body.model_dump())
    db.add(factory)
    await db.commit()
    await db.refresh(factory)
    return FactoryResponse.model_validate(factory)


@router.patch("/{factory_id}", response_model=FactoryResponse)
async def update_factory(
    factory_id: UUID,
    body: FactoryUpdate,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FactoryResponse:
    require_curator_or_admin(current_user)
    result = await db.execute(
        select(Factory).where(Factory.id == factory_id, Factory.deleted_at.is_(None))
    )
    factory = result.scalars().first()
    if factory is None:
        raise HTTPException(status_code=404, detail="Factory not found")

    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(factory, field, value)
    factory.updated_at = datetime.now(timezone.utc)
    db.add(factory)
    await db.commit()
    await db.refresh(factory)
    return FactoryResponse.model_validate(factory)


@router.delete("/{factory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_factory(
    factory_id: UUID,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    require_curator_or_admin(current_user)
    result = await db.execute(
        select(Factory).where(Factory.id == factory_id, Factory.deleted_at.is_(None))
    )
    factory = result.scalars().first()
    if factory is None:
        raise HTTPException(status_code=404, detail="Factory not found")

    factory.deleted_at = datetime.now(timezone.utc)
    db.add(factory)
    await db.commit()
