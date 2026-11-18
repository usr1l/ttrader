"""Bounded collection work shared by the planner, workers and source adapters."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from app.common.time import utc_now

DATASETS = ("daily_prices", "minute_prices", "short_interest", "short_volume", "fails",
            "options", "flex", "filings", "fed", "macro")
PROVIDERS = {"daily_prices": "yahoo", "minute_prices": "yahoo", "options": "yahoo",
             "short_interest": "finra", "short_volume": "finra", "fails": "sec", "filings": "sec",
             "flex": "occ", "fed": "fed", "macro": "fred"}


@dataclass(frozen=True)
class Batch:
    dataset: str
    symbol: str | None
    start: date
    end: date
    interval: str = ""
    detail: str = ""
    lane: str = "current"

    def __post_init__(self):
        if self.dataset not in PROVIDERS or self.start > self.end or self.lane not in ("current", "backfill"):
            raise ValueError("Invalid collection batch")


@dataclass(frozen=True)
class Artifact:
    data: bytes
    source_url: str
    media_type: str = "application/octet-stream"
    retrieved_at: datetime = field(default_factory=utc_now)


@dataclass
class Outcome:
    status: str = "complete"
    detail: str = ""
    first: date | None = None
    last: date | None = None
    count: int = 0
    gaps: list[str] = field(default_factory=list)
    children: list[Batch] = field(default_factory=list)
    retry_after: int | None = None

    def __post_init__(self):
        if self.status not in ("complete", "gap", "pending", "retry", "setup"):
            raise ValueError("Invalid collection outcome")


class SourceFailure(Exception):
    """A source-provided refusal, release delay, unavailable range, or transient error."""

    def __init__(self, status: str, detail: str, retry_after: int | None = None):
        if status not in ("gap", "pending", "retry", "setup"):
            raise ValueError("Invalid source failure status")
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.retry_after = retry_after
