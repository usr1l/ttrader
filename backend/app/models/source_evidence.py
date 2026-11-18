"""Revision-addressable observations collected from external research sources."""
from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class SourceScope(Base):
    __tablename__ = "source_scope_links"
    ticker: Mapped[str] = mapped_column(String(16), primary_key=True)
    scope: Mapped[str] = mapped_column(String(180), primary_key=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)


class SourceEvidence(Base):
    __tablename__ = "source_evidence_versions"
    __table_args__ = (
        UniqueConstraint("dataset", "scope", "key", "revision", name="uq_source_evidence_revision"),
        Index("ix_source_evidence_date", "dataset", "scope", "day", "available_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    dataset: Mapped[str] = mapped_column(String(48))
    scope: Mapped[str] = mapped_column(String(180))
    key: Mapped[str] = mapped_column(String(512))
    revision: Mapped[int]
    day: Mapped[date] = mapped_column(Date)
    values: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    unit: Mapped[str] = mapped_column(String(100))
    source_version: Mapped[str] = mapped_column(String(150))
    source_url: Mapped[str] = mapped_column(String(2048))
    sha256: Mapped[str] = mapped_column(String(64))
    payload_digest: Mapped[str] = mapped_column(String(64))
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    publication_day: Mapped[date | None] = mapped_column(Date)
    timezone: Mapped[str | None] = mapped_column(String(60))
    available_at: Mapped[datetime] = mapped_column(DateTime)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime)
