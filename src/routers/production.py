"""
Production record endpoints.

Includes a ``/summary`` sub-resource that returns aggregated statistics
(average output, average capacity factor, total energy in MWh) for a given
date range — a common pattern in energy market reporting.

Note: ``/summary`` is declared **before** the ``/{record_id}`` route so that
FastAPI does not misinterpret "summary" as an integer path parameter.
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.models import Generator, ProductionRecord
from src.schemas import (
    PaginatedResponse,
    ProductionRecordCreate,
    ProductionRecordRead,
    ProductionSummary,
)

router = APIRouter(prefix="/generators", tags=["production"])

DbDep = Annotated[AsyncSession, Depends(get_db)]


async def _require_generator(db: AsyncSession, generator_id: int) -> Generator:
    result = await db.execute(select(Generator).where(Generator.id == generator_id))
    generator = result.scalar_one_or_none()
    if generator is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Generator with id={generator_id} not found.",
        )
    return generator


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/{generator_id}/production/summary",
    response_model=ProductionSummary,
    summary="Aggregated production statistics",
)
async def get_production_summary(
    generator_id: int,
    db: DbDep,
    start: datetime | None = Query(None, description="Start of period (inclusive, UTC)"),
    end: datetime | None = Query(None, description="End of period (inclusive, UTC)"),
) -> ProductionSummary:
    await _require_generator(db, generator_id)

    query = select(
        func.count(ProductionRecord.id).label("record_count"),
        func.avg(ProductionRecord.output_mw).label("avg_output_mw"),
        func.avg(ProductionRecord.capacity_factor).label("avg_capacity_factor"),
        # Total energy: sum of MW readings × 1 hour per record (assumes hourly data)
        func.sum(ProductionRecord.output_mw).label("total_energy_mwh"),
        func.min(ProductionRecord.timestamp).label("period_start"),
        func.max(ProductionRecord.timestamp).label("period_end"),
    ).where(ProductionRecord.generator_id == generator_id)

    if start is not None:
        query = query.where(ProductionRecord.timestamp >= start)
    if end is not None:
        query = query.where(ProductionRecord.timestamp <= end)

    row = (await db.execute(query)).one()

    return ProductionSummary(
        generator_id=generator_id,
        record_count=row.record_count or 0,
        avg_output_mw=row.avg_output_mw,
        avg_capacity_factor=row.avg_capacity_factor,
        total_energy_mwh=row.total_energy_mwh,
        period_start=row.period_start,
        period_end=row.period_end,
    )


@router.get(
    "/{generator_id}/production",
    response_model=PaginatedResponse[ProductionRecordRead],
    summary="List production records",
)
async def list_production_records(
    generator_id: int,
    db: DbDep,
    start: datetime | None = Query(None, description="Start of period (inclusive, UTC)"),
    end: datetime | None = Query(None, description="End of period (inclusive, UTC)"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> PaginatedResponse[ProductionRecordRead]:
    await _require_generator(db, generator_id)

    base_query = select(ProductionRecord).where(
        ProductionRecord.generator_id == generator_id
    )
    if start is not None:
        base_query = base_query.where(ProductionRecord.timestamp >= start)
    if end is not None:
        base_query = base_query.where(ProductionRecord.timestamp <= end)

    count_result = await db.execute(
        select(func.count()).select_from(base_query.subquery())
    )
    total: int = count_result.scalar_one()

    page_result = await db.execute(
        base_query.order_by(ProductionRecord.timestamp).limit(limit).offset(offset)
    )
    records = page_result.scalars().all()

    return PaginatedResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[ProductionRecordRead.model_validate(r) for r in records],
    )


@router.post(
    "/{generator_id}/production",
    response_model=ProductionRecordRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a production record",
)
async def create_production_record(
    generator_id: int,
    payload: ProductionRecordCreate,
    db: DbDep,
) -> ProductionRecordRead:
    generator = await _require_generator(db, generator_id)

    if payload.output_mw > generator.capacity_mw:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"output_mw ({payload.output_mw}) exceeds generator capacity "
                f"({generator.capacity_mw} MW)."
            ),
        )

    record = ProductionRecord(generator_id=generator_id, **payload.model_dump())
    db.add(record)
    await db.flush()
    await db.refresh(record)
    return ProductionRecordRead.model_validate(record)
