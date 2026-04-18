"""Normalized scraper contract.

Every source emits `RawMentionInput` records; the service layer persists them
into the `raw_mentions` table and advances the per-source cursor.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class RawMentionInput:
    """Normalized scraper output, one per (submission, ticker) pair."""

    source: str
    external_id: str
    ticker: str
    author: str
    title: str
    text: str
    url: str
    created_at: datetime  # naive UTC (matches DB convention)
    raw_json: dict[str, Any] = field(default_factory=dict)


@dataclass
class FetchBatch:
    """Return value of Scraper.fetch_since.

    - `mentions`: the flattened one-row-per-(post, ticker) records
    - `new_cursor`: the cursor we should save if persistence succeeds
      (None when nothing was fetched; caller leaves the cursor alone)
    - `cursor_is_complete`: False when the scraper only saw a partial slice of
      the source and the caller must hold the cursor to avoid skipping unseen
      data on the next run
    """

    mentions: list[RawMentionInput]
    new_cursor: str | None
    # Raw count of upstream posts observed (pre-cashtag filter), for metrics
    fetched_count: int = 0
    # Number of unique posts that contributed at least one mention
    mention_post_count: int = 0
    cursor_is_complete: bool = True


class Scraper(ABC):
    """All scrapers conform to this shape."""

    source: str  # class attr — e.g. "reddit"

    @abstractmethod
    def fetch_since(self, cursor: str | None) -> FetchBatch:
        """Pull new content since `cursor` (None on first run).

        Implementations may block (many SDKs are sync); the service layer
        calls this from a thread via `asyncio.to_thread`.
        """
