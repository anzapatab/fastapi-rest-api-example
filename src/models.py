"""
SQLAlchemy 2.0 ORM models.

Uses the new ``mapped_column`` / ``Mapped`` typed annotation style throughout.
"""

import enum
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Technology(str, enum.Enum):
    solar = "solar"
    wind = "wind"
    thermal = "thermal"
    hydro = "hydro"
    bess = "bess"  # Battery Energy Storage System


class Generator(Base):
    """An energy generation asset with technical parameters."""

    __tablename__ = "generators"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    technology: Mapped[Technology] = mapped_column(
        Enum(Technology, native_enum=False), nullable=False, index=True
    )
    capacity_mw: Mapped[float] = mapped_column(Float, nullable=False)
    min_output_mw: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    ramp_rate_mw_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    commissioned_date: Mapped[date | None] = mapped_column(nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    production_records: Mapped[list["ProductionRecord"]] = relationship(
        "ProductionRecord", back_populates="generator", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Generator id={self.id} name={self.name!r} technology={self.technology}>"


class ProductionRecord(Base):
    """An hourly (or sub-hourly) power output measurement for a generator."""

    __tablename__ = "production_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    generator_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("generators.id", ondelete="CASCADE"), nullable=False, index=True
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    output_mw: Mapped[float] = mapped_column(Float, nullable=False)
    capacity_factor: Mapped[float | None] = mapped_column(Float, nullable=True)

    generator: Mapped["Generator"] = relationship("Generator", back_populates="production_records")

    def __repr__(self) -> str:
        return (
            f"<ProductionRecord id={self.id} generator_id={self.generator_id} "
            f"timestamp={self.timestamp} output_mw={self.output_mw}>"
        )
