"""
Generator CRUD endpoints.

Pattern:
- Pagination is implemented at the query level (COUNT + SELECT) to avoid
  loading the full table into Python memory.
- PATCH uses ``model_dump(exclude_unset=True)`` so clients can send only the
  fields they wish to change.
- DELETE is a soft delete — sets ``is_active=False`` and returns 204.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_db
from src.models import Generator, Technology
from src.schemas import GeneratorCreate, GeneratorRead, GeneratorUpdate, PaginatedResponse

router = APIRouter(prefix="/generators", tags=["generators"])

DbDep = Annotated[AsyncSession, Depends(get_db)]


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------


async def _get_generator_or_404(db: AsyncSession, generator_id: int) -> Generator:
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
    "",
    response_model=PaginatedResponse[GeneratorRead],
    summary="List generators",
)
async def list_generators(
    db: DbDep,
    technology: Technology | None = Query(None, description="Filter by generation technology"),
    limit: int = Query(20, ge=1, le=100, description="Page size"),
    offset: int = Query(0, ge=0, description="Number of records to skip"),
    include_inactive: bool = Query(False, description="Include soft-deleted generators"),
) -> PaginatedResponse[GeneratorRead]:
    base_query = select(Generator)
    if not include_inactive:
        base_query = base_query.where(Generator.is_active.is_(True))
    if technology is not None:
        base_query = base_query.where(Generator.technology == technology)

    # Count total matching rows without fetching them
    count_result = await db.execute(select(func.count()).select_from(base_query.subquery()))
    total: int = count_result.scalar_one()

    # Fetch the requested page, ordered by id for stable pagination
    page_result = await db.execute(
        base_query.order_by(Generator.id).limit(limit).offset(offset)
    )
    generators = page_result.scalars().all()

    return PaginatedResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[GeneratorRead.model_validate(g) for g in generators],
    )


@router.get(
    "/{generator_id}",
    response_model=GeneratorRead,
    summary="Get a single generator",
)
async def get_generator(generator_id: int, db: DbDep) -> GeneratorRead:
    generator = await _get_generator_or_404(db, generator_id)
    return GeneratorRead.model_validate(generator)


@router.post(
    "",
    response_model=GeneratorRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a generator",
)
async def create_generator(payload: GeneratorCreate, db: DbDep) -> GeneratorRead:
    # Check for duplicate name
    existing = await db.execute(
        select(Generator).where(Generator.name == payload.name)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A generator named {payload.name!r} already exists.",
        )

    generator = Generator(**payload.model_dump())
    db.add(generator)
    await db.flush()   # Populate id before committing
    await db.refresh(generator)
    return GeneratorRead.model_validate(generator)


@router.patch(
    "/{generator_id}",
    response_model=GeneratorRead,
    summary="Partially update a generator",
)
async def update_generator(
    generator_id: int,
    payload: GeneratorUpdate,
    db: DbDep,
) -> GeneratorRead:
    generator = await _get_generator_or_404(db, generator_id)

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No fields provided for update.",
        )

    for field, value in updates.items():
        setattr(generator, field, value)

    await db.flush()
    await db.refresh(generator)
    return GeneratorRead.model_validate(generator)


@router.delete(
    "/{generator_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft-delete a generator",
)
async def delete_generator(generator_id: int, db: DbDep) -> None:
    generator = await _get_generator_or_404(db, generator_id)
    generator.is_active = False
    await db.flush()
