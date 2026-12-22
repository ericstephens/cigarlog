from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class FactoryResponse(BaseModel):
    id: UUID
    name: str
    city: str | None = None
    country: str | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FactoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    country: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=1000)


class FactoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    city: str | None = Field(default=None, max_length=100)
    country: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=1000)
