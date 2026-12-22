from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CigarResponse(BaseModel):
    id: UUID
    name: str
    brand_id: UUID
    factory_id: UUID | None
    vitola_id: UUID | None
    wrapper: str | None = None
    binder_origin: str | None = None
    filler_origin: str | None = None
    strength: str | None = None
    msrp: Decimal | None = None
    description: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CigarCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    brand_id: UUID
    factory_id: UUID | None = None
    vitola_id: UUID | None = None
    wrapper: str | None = Field(default=None, max_length=100)
    binder_origin: str | None = Field(default=None, max_length=100)
    filler_origin: str | None = Field(default=None, max_length=100)
    strength: str | None = Field(default=None, max_length=50)
    msrp: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    description: str | None = Field(default=None, max_length=2000)


class CigarUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    brand_id: UUID | None = None
    factory_id: UUID | None = None
    vitola_id: UUID | None = None
    wrapper: str | None = Field(default=None, max_length=100)
    binder_origin: str | None = Field(default=None, max_length=100)
    filler_origin: str | None = Field(default=None, max_length=100)
    strength: str | None = Field(default=None, max_length=50)
    msrp: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    description: str | None = Field(default=None, max_length=2000)
