"""Local research listings, immutable observed bars, and versioned journal notes."""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Index, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class JournalListing(Base):
    __tablename__ = "journal_listings"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(16))
    stream_key: Mapped[str] = mapped_column(String(128), unique=True)
    security_key: Mapped[str | None] = mapped_column(String(128))
    exchange: Mapped[str | None] = mapped_column(String(64))
    share_class: Mapped[str | None] = mapped_column(String(128))
    tracked: Mapped[bool] = mapped_column(Boolean, default=False)
    series_retrieved: Mapped[dict] = mapped_column(JSON, default=dict)
    enrolled_at: Mapped[datetime | None] = mapped_column(DateTime)


class ListingAlias(Base):
    __tablename__ = "journal_listing_aliases"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("journal_listings.id"))
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    recorded_at: Mapped[datetime] = mapped_column(DateTime)
    source_url: Mapped[str] = mapped_column(String(2048))


class JournalBar(Base):
    __tablename__ = "journal_bar_versions"
    __table_args__ = (
        UniqueConstraint("listing_id", "interval", "session_mode", "timestamp", "revision",
                         name="uq_journal_bar_revision"),
        Index("ix_journal_bar_available", "listing_id", "interval", "session_mode", "first_seen_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("journal_listings.id"))
    interval: Mapped[str] = mapped_column(String(4))
    session_mode: Mapped[str] = mapped_column(String(8))
    timestamp: Mapped[str] = mapped_column(String(32))  # normalized UTC ISO
    revision: Mapped[int] = mapped_column(Integer)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime)
    last_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    source: Mapped[str] = mapped_column(String(64))
    basis: Mapped[str] = mapped_column(String(180))
    observation: Mapped[dict] = mapped_column(JSON)
    factors: Mapped[dict] = mapped_column(JSON)
    factor_method: Mapped[str] = mapped_column(String(120))
    previous_digest: Mapped[str] = mapped_column(String(64))
    digest: Mapped[str] = mapped_column(String(64), index=True)


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    __table_args__ = (Index("uq_journal_entries_request_id", "request_id", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("journal_listings.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    request_id: Mapped[str | None] = mapped_column(String(36))
    request_digest: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime)


class JournalRevision(Base):
    __tablename__ = "journal_note_revisions"

    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    bar_version_id: Mapped[int | None] = mapped_column(ForeignKey("journal_bar_versions.id"))
    edited_at: Mapped[datetime] = mapped_column(DateTime)
    details: Mapped[dict] = mapped_column(JSON)
    attachments: Mapped[list] = mapped_column(JSON)


class JournalBlob(Base):
    __tablename__ = "journal_blobs"

    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary)
