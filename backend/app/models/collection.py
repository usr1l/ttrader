"""Durable research request identities, recipient checkpoints and download leases."""
from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class CollectionEnrollment(Base):
    __tablename__ = "collection_enrollments"
    ticker: Mapped[str] = mapped_column(String(16), primary_key=True)
    last_planned: Mapped[date | None] = mapped_column(Date)
    start_date: Mapped[date | None] = mapped_column(Date)
    listing_source: Mapped[str | None] = mapped_column(String(2048))
    last_capture_slot: Mapped[datetime | None] = mapped_column(DateTime)


class CollectionProvider(Base):
    __tablename__ = "collection_providers"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    available_at: Mapped[datetime | None] = mapped_column(DateTime)
    lease_token: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime)


class CollectionResource(Base):
    __tablename__ = "collection_resources"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    digest: Mapped[str | None] = mapped_column(String(64))
    source_url: Mapped[str | None] = mapped_column(Text)
    media_type: Mapped[str | None] = mapped_column(String(128))
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    lease_token: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime)


class CollectionJob(Base):
    __tablename__ = "collection_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    identity: Mapped[str] = mapped_column(String(64), unique=True)
    resource_key: Mapped[str] = mapped_column(ForeignKey("collection_resources.key"))
    provider: Mapped[str] = mapped_column(ForeignKey("collection_providers.name"))
    dataset: Mapped[str] = mapped_column(String(32))
    symbol: Mapped[str | None] = mapped_column(String(16))
    interval: Mapped[str] = mapped_column(String(16))
    detail: Mapped[str] = mapped_column(Text)
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    priority: Mapped[int] = mapped_column(Integer)
    lease_token: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime)
    __table_args__ = (Index("ix_collection_work", "priority", "lease_until", "end"),)


class CollectionTarget(Base):
    __tablename__ = "collection_targets"
    job_id: Mapped[int] = mapped_column(ForeignKey("collection_jobs.id"), primary_key=True)
    ticker: Mapped[str] = mapped_column(String(16), primary_key=True)
    consumers: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_at: Mapped[datetime | None] = mapped_column(DateTime)
    message: Mapped[str] = mapped_column(Text, default="")
    first: Mapped[date | None] = mapped_column(Date)
    last: Mapped[date | None] = mapped_column(Date)
    count: Mapped[int] = mapped_column(Integer, default=0)
    gaps: Mapped[list] = mapped_column(JSON, default=list)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_success: Mapped[datetime | None] = mapped_column(DateTime)
    __table_args__ = (Index("ix_collection_targets_due", "status", "next_at", "job_id"),
                      Index("ix_collection_targets_ticker", "ticker", "status"))
