"""
Pydantic v2 request/response schemas.

Strict separation between API surface and ORM layer — schemas never expose
internal database implementation details.
"""

from datetime import date, datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.models import Technology

T = TypeVar("T")


# ---------------------------------------------------------------------------
# Shared config
# ---------------------------------------------------------------------------


class _OrmBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Generator schemas
# ---------------------------------------------------------------------------


class GeneratorCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120, examples=["Atacama Solar PV 1"])
    technology: Technology
    capacity_mw: float = Field(..., gt=0, description="Nameplate capacity in MW")
    min_output_mw: float = Field(0.0, ge=0, description="Minimum stable output in MW")
    ramp_rate_mw_min: float | None = Field(None, gt=0, description="Ramp rate in MW/min")
    location: str | None = Field(None, max_length=200)
    commissioned_date: date | None = None

    @field_validator("min_output_mw")
    @classmethod
    def min_output_lte_capacity(cls, v: float, info: object) -> float:
        # info.data is populated with previously validated fields
        data = getattr(info, "data", {})
        capacity = data.get("capacity_mw")
        if capacity is not None and v > capacity:
            raise ValueError("min_output_mw must be <= capacity_mw")
        return v


class GeneratorRead(_OrmBase):
    id: int
    name: str
    technology: Technology
    capacity_mw: float
    min_output_mw: float
    ramp_rate_mw_min: float | None
    location: str | None
    commissioned_date: date | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class GeneratorUpdate(BaseModel):
    """All fields optional — used for PATCH (partial update)."""

    name: str | None = Field(None, min_length=2, max_length=120)
    technology: Technology | None = None
    capacity_mw: float | None = Field(None, gt=0)
    min_output_mw: float | None = Field(None, ge=0)
    ramp_rate_mw_min: float | None = Field(None, gt=0)
    location: str | None = Field(None, max_length=200)
    commissioned_date: date | None = None


# ---------------------------------------------------------------------------
# Production record schemas
# ---------------------------------------------------------------------------


class ProductionRecordCreate(BaseModel):
    timestamp: datetime = Field(..., description="UTC timestamp of the measurement")
    output_mw: float = Field(..., ge=0, description="Measured output in MW")
    capacity_factor: float | None = Field(None, ge=0.0, le=1.0)


class ProductionRecordRead(_OrmBase):
    id: int
    generator_id: int
    timestamp: datetime
    output_mw: float
    capacity_factor: float | None


class ProductionSummary(BaseModel):
    generator_id: int
    record_count: int
    avg_output_mw: float | None
    avg_capacity_factor: float | None
    total_energy_mwh: float | None
    period_start: datetime | None
    period_end: datetime | None


# ---------------------------------------------------------------------------
# Generic paginated wrapper
# ---------------------------------------------------------------------------


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic envelope for list endpoints."""

    total: int = Field(..., description="Total number of matching records")
    limit: int
    offset: int
    items: list[T]
