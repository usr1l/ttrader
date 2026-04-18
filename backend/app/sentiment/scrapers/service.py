"""Reddit ingestion orchestration.

Pulls from the active scraper, persists rows idempotently (unique constraint
on `(source, external_id, ticker)` makes re-runs zero-dup), and advances the
per-source cursor on success. On failure, records `last_error_at` and bumps
`consecutive_failures` — no circuit breaker logic in Phase 3, just the state
for Phase 11 to consume.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.common.logging import get_logger
from app.common.time import utc_now
from app.config import get_settings
from app.models.db import RawMention, ScraperCursor
from app.sentiment.scrapers.base import FetchBatch, RawMentionInput, Scraper
from app.sentiment.scrapers.reddit import RedditScraper
from app.sentiment.scrapers.reddit_public import RedditPublicScraper

log = get_logger("sentiment.scrapers.service")


@dataclass
class RedditScrapeResult:
    fetched: int
    mention_posts: int
    rows_attempted: int
    inserted: int
    skipped_duplicate: int
    cursor_before: str | None
    cursor_after: str | None
    ok: bool
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_reddit_scraper() -> Scraper | None:
    """Construct the active Reddit scraper from settings.

    Dispatches on `REDDIT_AUTH_MODE`:
      - "public" (default): no-auth `RedditPublicScraper` against reddit.com/*/new.json
      - "oauth": PRAW-based `RedditScraper` — requires client_id + client_secret

    Returns None only when OAuth mode is selected but credentials are missing
    (so the service layer can degrade gracefully). The public path is always
    constructible since it needs no credentials.
    """
    s = get_settings()
    mode = (s.reddit_auth_mode or "public").lower()

    if mode == "oauth":
        if not s.reddit_client_id or not s.reddit_client_secret:
            return None
        import praw  # imported here so tests/environments without the dep still load

        reddit = praw.Reddit(
            client_id=s.reddit_client_id,
            client_secret=s.reddit_client_secret,
            user_agent=s.reddit_user_agent,
            ratelimit_seconds=10,
            check_for_updates=False,
        )
        reddit.read_only = True
        return RedditScraper(
            reddit=reddit,
            subreddits=s.reddit_subreddit_list,
            fetch_limit=s.reddit_fetch_limit,
            initial_lookback=s.reddit_initial_lookback,
        )

    # Default: public, no-auth path
    return RedditPublicScraper(
        subreddits=s.reddit_subreddit_list,
        user_agent=s.reddit_user_agent,
        fetch_limit=s.reddit_fetch_limit,
        initial_lookback=s.reddit_initial_lookback,
    )


def _load_cursor(db: Session, source: str) -> ScraperCursor:
    cur = db.query(ScraperCursor).filter(ScraperCursor.source == source).one_or_none()
    if cur is None:
        cur = ScraperCursor(source=source)
        db.add(cur)
        db.flush()
    return cur


def _insert_batch(db: Session, mentions: list[RawMentionInput]) -> tuple[int, int]:
    """Insert RawMentionInput rows idempotently.

    Returns (inserted, skipped_duplicate). Each row uses a nested transaction
    so one duplicate does not roll back earlier successful inserts in the same
    batch.
    """
    inserted = 0
    skipped = 0
    for m in mentions:
        try:
            with db.begin_nested():
                row = RawMention(
                    source=m.source,
                    external_id=m.external_id,
                    ticker=m.ticker,
                    author=m.author,
                    title=m.title,
                    text=m.text,
                    url=m.url,
                    created_at=m.created_at,
                    raw_json=m.raw_json,
                )
                db.add(row)
                db.flush()
            inserted += 1
        except IntegrityError:
            skipped += 1
    return inserted, skipped


def run_reddit_scrape(
    db: Session,
    scraper: Scraper | None = None,
) -> RedditScrapeResult:
    """Execute one ingestion pass and persist results.

    `scraper` is injectable for tests; production callers pass None and get
    one constructed from settings (or a friendly no-op if creds are absent).
    """
    source = "reddit"

    if scraper is None:
        scraper = build_reddit_scraper()
    if scraper is None:
        log.info("reddit.scrape.skipped", reason="missing_credentials")
        return RedditScrapeResult(
            fetched=0,
            mention_posts=0,
            rows_attempted=0,
            inserted=0,
            skipped_duplicate=0,
            cursor_before=None,
            cursor_after=None,
            ok=False,
            error="missing_credentials",
        )

    cursor = _load_cursor(db, source)
    cursor_before = cursor.last_seen_id
    cursor.last_run_at = utc_now()

    try:
        batch: FetchBatch = scraper.fetch_since(cursor_before)
    except Exception as exc:  # fetch failure — hold cursor, record error
        cursor.last_error_at = utc_now()
        cursor.last_error_message = f"{type(exc).__name__}: {str(exc)[:500]}"
        cursor.consecutive_failures = int(cursor.consecutive_failures or 0) + 1
        db.add(cursor)
        db.commit()
        log.warning(
            "reddit.scrape.fetch_failed",
            error=type(exc).__name__,
            consecutive_failures=cursor.consecutive_failures,
        )
        return RedditScrapeResult(
            fetched=0,
            mention_posts=0,
            rows_attempted=0,
            inserted=0,
            skipped_duplicate=0,
            cursor_before=cursor_before,
            cursor_after=cursor_before,
            ok=False,
            error=f"{type(exc).__name__}: {exc}",
        )

    inserted, skipped = _insert_batch(db, batch.mentions)

    if not batch.cursor_is_complete:
        log.warning(
            "reddit.scrape.cursor_held",
            reason="partial_fetch",
            fetched=batch.fetched_count,
            inserted=inserted,
            skipped=skipped,
        )
    if batch.cursor_is_complete and batch.new_cursor is not None and inserted + skipped > 0:
        # Only advance cursor if we actually processed rows (inserted or dedup'd).
        # Avoids cursor skipping ahead on a pure-fetch with no ticker hits.
        cursor.last_seen_id = batch.new_cursor
    cursor.last_success_at = utc_now()
    cursor.consecutive_failures = 0
    cursor.last_error_at = None
    cursor.last_error_message = None
    db.add(cursor)
    db.commit()

    log.info(
        "reddit.scrape.ok",
        fetched=batch.fetched_count,
        mention_posts=batch.mention_post_count,
        inserted=inserted,
        skipped=skipped,
        cursor_after=cursor.last_seen_id,
    )

    return RedditScrapeResult(
        fetched=batch.fetched_count,
        mention_posts=batch.mention_post_count,
        rows_attempted=len(batch.mentions),
        inserted=inserted,
        skipped_duplicate=skipped,
        cursor_before=cursor_before,
        cursor_after=cursor.last_seen_id,
        ok=True,
    )
