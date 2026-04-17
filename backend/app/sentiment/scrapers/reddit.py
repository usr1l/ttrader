"""Reddit submission scraper.

Pulls newest submissions across configured subreddits, fans out to one
`RawMentionInput` per (submission, cashtag) pair. Timestamp-based cursor:
`last_seen_id` = max `created_utc` (unix seconds, as a string) observed in
the last successful run. Initial run: pulls `reddit_initial_lookback`
submissions per subreddit.

No comments, no public read API, no watchlist filter.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.common.logging import get_logger
from app.sentiment.scrapers.base import FetchBatch, RawMentionInput, Scraper
from app.sentiment.ticker_ner import extract_cashtags

log = get_logger("sentiment.scrapers.reddit")


# Keys we actually want from a PRAW submission when building raw_json.
# Drop huge/noisy fields (upvote_ratio_history, flair_richtext, etc.).
_RAW_KEEP_KEYS = (
    "id",
    "subreddit",
    "created_utc",
    "score",
    "num_comments",
    "upvote_ratio",
    "permalink",
    "over_18",
    "spoiler",
    "stickied",
    "locked",
    "is_self",
)


def _author_name(submission: Any) -> str:
    """PRAW returns submission.author as a Redditor or None (deleted). Normalize."""
    try:
        author = submission.author
    except Exception:
        return ""
    if author is None:
        return "[deleted]"
    try:
        return str(author.name) if hasattr(author, "name") else str(author)
    except Exception:
        return "[deleted]"


def _trim_text(value: str | None, limit: int = 4000) -> str:
    if not value:
        return ""
    return value if len(value) <= limit else value[: limit - 3] + "..."


def _make_raw_json(submission: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in _RAW_KEEP_KEYS:
        try:
            value = getattr(submission, key, None)
        except Exception:
            value = None
        if value is None:
            continue
        # PRAW's `subreddit` attribute is a Subreddit object; coerce to name
        if key == "subreddit":
            try:
                out[key] = str(value.display_name)  # type: ignore[attr-defined]
            except Exception:
                out[key] = str(value)
        else:
            try:
                # Basic JSON-safety: only keep primitives + strings
                if isinstance(value, (str, int, float, bool)):
                    out[key] = value
                else:
                    out[key] = str(value)
            except Exception:
                continue
    return out


@dataclass
class RedditScraper(Scraper):
    """Reddit submission ingestion via PRAW.

    Construction requires an already-authenticated `reddit` client so tests
    can inject fakes without wiring network calls.
    """

    reddit: Any  # praw.Reddit instance (typed Any to keep PRAW dep optional at import time)
    subreddits: list[str]
    fetch_limit: int = 100
    initial_lookback: int = 25
    source: str = "reddit"

    def fetch_since(self, cursor: str | None) -> FetchBatch:
        since_ts = _parse_cursor(cursor)
        limit = self.fetch_limit if since_ts is not None else self.initial_lookback

        mentions: list[RawMentionInput] = []
        max_ts_seen: float | None = None
        fetched_count = 0
        mention_post_count = 0

        for subreddit_name in self.subreddits:
            log.debug("reddit.scrape.subreddit.begin", subreddit=subreddit_name, limit=limit)
            try:
                stream = self.reddit.subreddit(subreddit_name).new(limit=limit)
            except Exception:
                # Propagate so the service layer records a failure + holds cursor.
                raise

            for submission in stream:
                fetched_count += 1
                created_utc = float(getattr(submission, "created_utc", 0) or 0)
                if since_ts is not None and created_utc <= since_ts:
                    # We've reached stuff we already ingested — stop this sub.
                    break
                if max_ts_seen is None or created_utc > max_ts_seen:
                    max_ts_seen = created_utc

                title = _trim_text(getattr(submission, "title", ""), limit=500)
                selftext = _trim_text(getattr(submission, "selftext", ""), limit=4000)
                combined = f"{title}\n\n{selftext}".strip() if selftext else title
                tickers = extract_cashtags(combined)
                if not tickers:
                    continue

                mention_post_count += 1
                ext_id = str(getattr(submission, "id", ""))
                permalink = getattr(submission, "permalink", "") or ""
                url = f"https://www.reddit.com{permalink}" if permalink.startswith("/") else str(permalink or "")
                created_at_dt = datetime.fromtimestamp(created_utc, tz=timezone.utc).replace(tzinfo=None)
                author = _author_name(submission)
                raw_json = _make_raw_json(submission)

                for ticker in tickers:
                    mentions.append(
                        RawMentionInput(
                            source=self.source,
                            external_id=ext_id,
                            ticker=ticker,
                            author=author,
                            title=title,
                            text=combined,
                            url=url,
                            created_at=created_at_dt,
                            raw_json=raw_json,
                        )
                    )

        new_cursor = None if max_ts_seen is None else f"{max_ts_seen:.0f}"
        return FetchBatch(
            mentions=mentions,
            new_cursor=new_cursor,
            fetched_count=fetched_count,
            mention_post_count=mention_post_count,
        )


def _parse_cursor(cursor: str | None) -> float | None:
    if not cursor:
        return None
    try:
        return float(cursor)
    except (TypeError, ValueError):
        return None
