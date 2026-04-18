"""Reddit ingestion service integration tests (DB + scraper fake)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

import pytest

from app import database
from app.models.db import RawMention, ScraperCursor
from app.sentiment.scrapers import run_reddit_scrape
from app.sentiment.scrapers.base import FetchBatch, RawMentionInput, Scraper


@dataclass
class _FakeScraper(Scraper):
    """Test double that returns whatever FetchBatch we pre-program."""

    builder: Callable[[str | None], FetchBatch]
    source: str = "reddit"
    calls: list[str | None] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        self.calls = []

    def fetch_since(self, cursor: str | None) -> FetchBatch:
        self.calls.append(cursor)
        return self.builder(cursor)


def _mk_mention(id: str, ticker: str, ts: float) -> RawMentionInput:
    return RawMentionInput(
        source="reddit",
        external_id=id,
        ticker=ticker,
        author="alice",
        title=f"$${ticker}",
        text=f"post about ${ticker}",
        url=f"https://reddit.com/{id}",
        created_at=datetime.fromtimestamp(ts, tz=timezone.utc).replace(tzinfo=None),
        raw_json={"id": id, "score": 5},
    )


def test_fresh_insert_persists_rows_and_advances_cursor() -> None:
    def _build(cursor):
        return FetchBatch(
            mentions=[
                _mk_mention("p1", "NVDA", 1000.0),
                _mk_mention("p1", "AMD", 1000.0),
                _mk_mention("p2", "TSLA", 2000.0),
            ],
            new_cursor="2000",
            fetched_count=2,
            mention_post_count=2,
        )

    scraper = _FakeScraper(builder=_build)
    with database.SessionLocal() as db:
        result = run_reddit_scrape(db, scraper=scraper)

    assert result.ok is True
    assert result.inserted == 3
    assert result.skipped_duplicate == 0
    assert result.cursor_before is None
    assert result.cursor_after == "2000"

    with database.SessionLocal() as db:
        count = db.query(RawMention).count()
        cursor = db.query(ScraperCursor).filter_by(source="reddit").one()
    assert count == 3
    assert cursor.last_seen_id == "2000"
    assert cursor.consecutive_failures == 0
    assert cursor.last_error_at is None


def test_rerun_is_idempotent_zero_dupes() -> None:
    def _build(cursor):
        return FetchBatch(
            mentions=[_mk_mention("p1", "NVDA", 1000.0)],
            new_cursor="1000",
            fetched_count=1,
            mention_post_count=1,
        )

    scraper = _FakeScraper(builder=_build)
    with database.SessionLocal() as db:
        r1 = run_reddit_scrape(db, scraper=scraper)
    with database.SessionLocal() as db:
        r2 = run_reddit_scrape(db, scraper=scraper)

    assert r1.inserted == 1
    assert r2.inserted == 0
    assert r2.skipped_duplicate == 1

    with database.SessionLocal() as db:
        assert db.query(RawMention).count() == 1


def test_duplicate_does_not_rollback_earlier_insert_in_same_batch() -> None:
    with database.SessionLocal() as db:
        db.add(
            RawMention(
                source="reddit",
                external_id="p1",
                ticker="NVDA",
                author="alice",
                title="$NVDA",
                text="post about $NVDA",
                url="https://reddit.com/p1",
                created_at=datetime.fromtimestamp(1000.0, tz=timezone.utc).replace(tzinfo=None),
                raw_json={"id": "p1"},
            )
        )
        db.commit()

    def _build(cursor):
        return FetchBatch(
            mentions=[
                _mk_mention("p2", "AMD", 2000.0),
                _mk_mention("p1", "NVDA", 1000.0),
            ],
            new_cursor="2000",
            fetched_count=2,
            mention_post_count=2,
        )

    scraper = _FakeScraper(builder=_build)
    with database.SessionLocal() as db:
        result = run_reddit_scrape(db, scraper=scraper)

    assert result.inserted == 1
    assert result.skipped_duplicate == 1
    assert result.cursor_after == "2000"

    with database.SessionLocal() as db:
        rows = sorted((row.external_id, row.ticker) for row in db.query(RawMention).all())
    assert rows == [("p1", "NVDA"), ("p2", "AMD")]


def test_fetch_error_holds_cursor_and_increments_failures() -> None:
    # First call: successful, advances cursor
    first_call = {"done": False}

    def _build(cursor):
        if not first_call["done"]:
            first_call["done"] = True
            return FetchBatch(
                mentions=[_mk_mention("p1", "NVDA", 1000.0)],
                new_cursor="1000",
                fetched_count=1,
                mention_post_count=1,
            )
        raise RuntimeError("reddit is on fire")

    scraper = _FakeScraper(builder=_build)
    with database.SessionLocal() as db:
        r1 = run_reddit_scrape(db, scraper=scraper)
    assert r1.ok is True
    assert r1.cursor_after == "1000"

    # Second call: scraper raises — cursor must hold, failure count bumps
    with database.SessionLocal() as db:
        r2 = run_reddit_scrape(db, scraper=scraper)
    assert r2.ok is False
    assert r2.error is not None and "reddit is on fire" in r2.error
    assert r2.cursor_before == "1000"
    assert r2.cursor_after == "1000"

    with database.SessionLocal() as db:
        cursor = db.query(ScraperCursor).filter_by(source="reddit").one()
    assert cursor.last_seen_id == "1000"
    assert cursor.consecutive_failures == 1
    assert cursor.last_error_at is not None
    assert "RuntimeError" in (cursor.last_error_message or "")


def test_success_after_failure_resets_counters() -> None:
    calls = {"n": 0}

    def _build(cursor):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("first blow-up")
        return FetchBatch(
            mentions=[_mk_mention("p1", "NVDA", 1000.0)],
            new_cursor="1000",
            fetched_count=1,
            mention_post_count=1,
        )

    scraper = _FakeScraper(builder=_build)
    with database.SessionLocal() as db:
        r1 = run_reddit_scrape(db, scraper=scraper)
    assert r1.ok is False

    with database.SessionLocal() as db:
        cursor = db.query(ScraperCursor).filter_by(source="reddit").one()
    assert cursor.consecutive_failures == 1

    with database.SessionLocal() as db:
        r2 = run_reddit_scrape(db, scraper=scraper)
    assert r2.ok is True

    with database.SessionLocal() as db:
        cursor = db.query(ScraperCursor).filter_by(source="reddit").one()
    assert cursor.consecutive_failures == 0
    assert cursor.last_error_at is None
    assert cursor.last_error_message is None


def test_missing_creds_returns_friendly_result() -> None:
    # No scraper passed, no REDDIT_CLIENT_ID configured → build_reddit_scraper returns None
    with database.SessionLocal() as db:
        result = run_reddit_scrape(db)
    assert result.ok is False
    assert result.error == "missing_credentials"
    assert result.inserted == 0


def test_empty_batch_does_not_advance_cursor() -> None:
    def _build(cursor):
        return FetchBatch(mentions=[], new_cursor=None, fetched_count=0, mention_post_count=0)

    scraper = _FakeScraper(builder=_build)
    with database.SessionLocal() as db:
        result = run_reddit_scrape(db, scraper=scraper)

    assert result.inserted == 0
    assert result.cursor_after is None
    with database.SessionLocal() as db:
        cursor = db.query(ScraperCursor).filter_by(source="reddit").one_or_none()
    # Cursor row is created with last_run_at stamped, but last_seen_id stays null
    assert cursor is not None
    assert cursor.last_seen_id is None
    assert cursor.last_run_at is not None


def test_incomplete_batch_holds_cursor_even_with_inserts() -> None:
    def _build(cursor):
        return FetchBatch(
            mentions=[_mk_mention("p1", "NVDA", 1000.0)],
            new_cursor="1000",
            fetched_count=1,
            mention_post_count=1,
            cursor_is_complete=False,
        )

    scraper = _FakeScraper(builder=_build)
    with database.SessionLocal() as db:
        result = run_reddit_scrape(db, scraper=scraper)

    assert result.ok is True
    assert result.inserted == 1
    assert result.cursor_after is None

    with database.SessionLocal() as db:
        cursor = db.query(ScraperCursor).filter_by(source="reddit").one()
        rows = db.query(RawMention).count()
    assert rows == 1
    assert cursor.last_seen_id is None
