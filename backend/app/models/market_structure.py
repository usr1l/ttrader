"""Reported market structure data, with source versions kept for audit."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.common.time import utc_now
from app.database import Base


class ResearchImport(Base):
    __tablename__ = "research_imports"
    __table_args__ = (UniqueConstraint("ticker", "dataset", "source_url", "checksum", name="uq_research_import_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    dataset: Mapped[str] = mapped_column(String(32), index=True)
    source_url: Mapped[str] = mapped_column(String(512))
    checksum: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(16))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    coverage_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    coverage_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(512), nullable=True)
    archive_path: Mapped[str | None] = mapped_column(String(512), nullable=True)


class ShortInterest(Base):
    __tablename__ = "short_interest"
    __table_args__ = (UniqueConstraint("ticker", "settlement_date", name="uq_short_interest_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    settlement_date: Mapped[date] = mapped_column(Date, index=True)
    shares_short: Mapped[Decimal] = mapped_column(Numeric(24, 6))
    previous_shares_short: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    average_daily_volume: Mapped[Decimal | None] = mapped_column(Numeric(24, 6), nullable=True)
    days_to_cover: Mapped[float | None] = mapped_column(Float, nullable=True)
    revision: Mapped[bool] = mapped_column(default=False)
    import_id: Mapped[int] = mapped_column(ForeignKey("research_imports.id"))


class ShortSaleVolume(Base):
    __tablename__ = "short_sale_volume"
    __table_args__ = (UniqueConstraint("ticker", "trade_date", name="uq_short_sale_volume_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    short_volume: Mapped[Decimal] = mapped_column(Numeric(24, 6))
    short_exempt_volume: Mapped[Decimal] = mapped_column(Numeric(24, 6))
    total_volume: Mapped[Decimal] = mapped_column(Numeric(24, 6))
    markets: Mapped[str] = mapped_column(String(64))
    import_id: Mapped[int] = mapped_column(ForeignKey("research_imports.id"))


class FailBalance(Base):
    __tablename__ = "fail_balances"
    __table_args__ = (UniqueConstraint("ticker", "cusip", "settlement_date", name="uq_fail_balance_security_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    cusip: Mapped[str] = mapped_column(String(9), index=True)
    settlement_date: Mapped[date] = mapped_column(Date, index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(255))
    reference_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    import_id: Mapped[int] = mapped_column(ForeignKey("research_imports.id"))


class ResearchRelease(Base):
    """One source version as observed locally, including returns to earlier bytes."""
    __tablename__ = "research_releases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    import_id: Mapped[int] = mapped_column(ForeignKey("research_imports.id"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    status: Mapped[str] = mapped_column(String(16))
    error: Mapped[str | None] = mapped_column(String(512))
    # Existing sources supply no verified, revision-specific publication time.
    # Observation time (UTC) is the conservative availability bound.
    full_replacement: Mapped[bool] = mapped_column(default=False, server_default="0")
    verified_days: Mapped[list[str]] = mapped_column(JSON, default=list)


class ResearchRowVersion(Base):
    """A source's assertion or withdrawal for one date and security."""
    __tablename__ = "research_row_versions"
    __table_args__ = (UniqueConstraint("release_id", "measurement_date", "cusip",
                                       name="uq_research_row_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    release_id: Mapped[int] = mapped_column(ForeignKey("research_releases.id"), index=True)
    measurement_date: Mapped[date] = mapped_column(Date, index=True)
    cusip: Mapped[str] = mapped_column(String(9))
    # SQL NULL is a withdrawal, which never represents a measured zero.
    values: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
