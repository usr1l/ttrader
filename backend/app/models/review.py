"""Review decisions, immutable rule inputs, and pinned research comparisons."""

from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ReviewRuleVersion(Base):
    __tablename__ = "review_rule_versions"

    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    parameters: Mapped[dict] = mapped_column(JSON)


class ReviewCandidate(Base):
    __tablename__ = "review_candidates"
    __table_args__ = (
        UniqueConstraint("listing_id", "ticker", "event_date", "origin", name="uq_review_episode"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("journal_listings.id"))
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    event_date: Mapped[date] = mapped_column(Date, index=True)
    origin: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    annotation: Mapped[str] = mapped_column(String, default="")
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime)


class ReviewDecision(Base):
    __tablename__ = "review_decisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("review_candidates.id"), index=True)
    status: Mapped[str] = mapped_column(String(16))
    annotation: Mapped[str] = mapped_column(String)
    decided_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class ReviewTrigger(Base):
    __tablename__ = "review_triggers"
    __table_args__ = (
        UniqueConstraint("bar_version_id", "rule_version", "rule", name="uq_review_trigger_input"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("review_candidates.id"), index=True)
    bar_version_id: Mapped[int] = mapped_column(ForeignKey("journal_bar_versions.id"))
    rule_version: Mapped[int] = mapped_column(ForeignKey("review_rule_versions.version"))
    rule: Mapped[str] = mapped_column(String(40))
    value: Mapped[float]
    input_version_ids: Mapped[list] = mapped_column(JSON)


class Investigation(Base):
    __tablename__ = "research_investigations"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    definition: Mapped[dict] = mapped_column(JSON)


class ComparisonPin(Base):
    __tablename__ = "research_comparison_pins"

    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[int] = mapped_column(ForeignKey("research_investigations.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    summary: Mapped[dict] = mapped_column(JSON)
    snapshot: Mapped[dict] = mapped_column(JSON)
