from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.types import WebsiteUrl


class LoungeResponse(BaseModel):
    id: UUID
    name: str
    city: str | None = None
    state: str | None = None
    country: str | None = None
    address: str | None = None
    postal_code: str | None = None
    website: str | None = None  # not validated: one bad stored row must not fail the list
    notes: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LoungeCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=50)
    country: str | None = Field(default="USA", max_length=100)
    address: str | None = Field(default=None, max_length=200)
    postal_code: str | None = Field(default=None, max_length=20)
    website: WebsiteUrl | None = None
    notes: str | None = Field(default=None, max_length=1000)


class LoungeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=50)
    country: str | None = Field(default=None, max_length=100)
    address: str | None = Field(default=None, max_length=200)
    postal_code: str | None = Field(default=None, max_length=20)
    website: WebsiteUrl | None = None
    notes: str | None = Field(default=None, max_length=1000)
