from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AppUser, Brand
from app.deps import get_current_user, get_db
from app.schemas.brand import BrandCreate, BrandResponse, BrandUpdate
from app.auth.rbac import require_admin, require_curator_or_admin
from app.utils.pagination import (
    PaginatedResponse,
    apply_cursor_pagination,
    get_next_cursor,
)

router = APIRouter(prefix="/v1/brands", tags=["brands"])

DEFAULT_LIMIT = 50
MAX_LIMIT = 100


@router.get("", response_model=PaginatedResponse[BrandResponse])
async def list_brands(
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query()] = None,
) -> PaginatedResponse[BrandResponse]:
    stmt = select(Brand).where(Brand.deleted_at.is_(None)).order_by(Brand.name)
    stmt = apply_cursor_pagination(stmt, cursor, limit, (Brand.name, Brand.id))
    result = await db.execute(stmt)
    items = result.scalars().all()
    next_cursor = get_next_cursor(items, limit, (Brand.name, Brand.id))
    return PaginatedResponse(
        items=[BrandResponse.model_validate(r) for r in items[:limit]],
        next_cursor=next_cursor,
    )


@router.post("", response_model=BrandResponse, status_code=status.HTTP_201_CREATED)
async def create_brand(
    body: BrandCreate,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BrandResponse:
    require_curator_or_admin(current_user)
    brand = Brand(**body.model_dump())
    db.add(brand)
    await db.commit()
    await db.refresh(brand)
    return BrandResponse.model_validate(brand)


@router.patch("/{brand_id}", response_model=BrandResponse)
async def update_brand(
    brand_id: UUID,
    body: BrandUpdate,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BrandResponse:
    require_curator_or_admin(current_user)
    result = await db.execute(
        select(Brand).where(Brand.id == brand_id, Brand.deleted_at.is_(None))
    )
    brand = result.scalars().first()
    if brand is None:
        raise HTTPException(status_code=404, detail="Brand not found")

    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(brand, field, value)
    brand.updated_at = datetime.now(timezone.utc)
    db.add(brand)
    await db.commit()
    await db.refresh(brand)
    return BrandResponse.model_validate(brand)


@router.delete("/{brand_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_brand(
    brand_id: UUID,
    current_user: Annotated[AppUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    require_curator_or_admin(current_user)
    result = await db.execute(
        select(Brand).where(Brand.id == brand_id, Brand.deleted_at.is_(None))
    )
    brand = result.scalars().first()
    if brand is None:
        raise HTTPException(status_code=404, detail="Brand not found")

    brand.deleted_at = datetime.now(timezone.utc)
    db.add(brand)
    await db.commit()
