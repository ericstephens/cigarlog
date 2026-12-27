from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
import zoneinfo

from app.schemas.types import WebsiteUrl


class BrandResponse(BaseModel):
    id: UUID
    name: str
    country: str | None
    website: str | None = None  # not validated: one bad stored row must not fail the list
    notes: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BrandCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    country: str | None = Field(default=None, max_length=100)
    website: WebsiteUrl | None = None
    notes: str | None = Field(default=None, max_length=1000)


class BrandUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    country: str | None = Field(default=None, max_length=100)
    website: WebsiteUrl | None = None
    notes: str | None = Field(default=None, max_length=1000)
