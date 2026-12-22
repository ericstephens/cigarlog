from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class VitolaResponse(BaseModel):
    id: UUID
    name: str
    length_inches: Decimal | None = None
    ring_gauge: int | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class VitolaCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    length_inches: Decimal | None = Field(default=None, ge=0, max_digits=4, decimal_places=2)
    ring_gauge: int | None = Field(default=None, ge=10, le=100)


class VitolaUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    length_inches: Decimal | None = Field(default=None, ge=0, max_digits=4, decimal_places=2)
    ring_gauge: int | None = Field(default=None, ge=10, le=100)
