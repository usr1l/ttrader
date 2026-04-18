"""Reddit submission scraper — OAuth/PRAW path.

Pulls newest submissions across configured subreddits using a PRAW client,
fans out to one `RawMentionInput` per (submission, cashtag) pair.

Use the public-JSON path (`RedditPublicScraper`) by default; this path is
only used when `REDDIT_AUTH_MODE=oauth` and valid client credentials are set.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.common.logging import get_logger
from app.sentiment.scrapers.base import FetchBatch, RawMentionInput, Scraper
from app.sentiment.scrapers.reddit_common import (
    RAW_KEEP_KEYS,
    normalize_author,
    parse_cursor,
    submission_dict_to_mentions,
)

log = get_logger("sentiment.scrapers.reddit")


def _praw_submission_to_dict(submission: Any) -> dict[str, Any]:
    """Convert a PRAW `Submission` into a plain dict that matches Reddit's JSON
    shape closely enough that `submission_dict_to_mentions` works on either
    source. Falls back to empty values on any attribute access failure.
    """
    data: dict[str, Any] = {
        "title": getattr(submission, "title", "") or "",
        "selftext": getattr(submission, "selftext", "") or "",
        "created_utc": float(getattr(submission, "created_utc", 0) or 0),
        "author": normalize_author(getattr(submission, "author", None)),
    }
    # `permalink` is relative in both PRAW and JSON APIs, starting with "/"
    data["permalink"] = getattr(submission, "permalink", "") or ""
    # Copy scalar fields we keep for raw_json
    for key in RAW_KEEP_KEYS:
        if key in data:
            continue
        try:
            value = getattr(submission, key, None)
        except Exception:
            value = None
        if value is None:
            continue
        if key == "subreddit":
            try:
                data[key] = str(value.display_name)  # type: ignore[attr-defined]
            except Exception:
                data[key] = str(value)
        elif isinstance(value, (str, int, float, bool)):
            data[key] = value
        else:
            data[key] = str(value)
    return data


@dataclass
class RedditScraper(Scraper):
    """OAuth-authenticated Reddit ingestion via PRAW.

    Construction requires an already-authenticated `reddit` client so tests
    can inject fakes without wiring network calls.
    """

    reddit: Any  # praw.Reddit instance
    subreddits: list[str]
    fetch_limit: int = 100
    initial_lookback: int = 25
    source: str = "reddit"

    def fetch_since(self, cursor: str | None) -> FetchBatch:
        since_ts = parse_cursor(cursor)
        limit = self.fetch_limit if since_ts is not None else self.initial_lookback

        mentions: list[RawMentionInput] = []
        max_ts_seen: float | None = None
        fetched_count = 0
        mention_post_count = 0

        for subreddit_name in self.subreddits:
            log.debug("reddit.scrape.subreddit.begin", subreddit=subreddit_name, limit=limit)
            stream = self.reddit.subreddit(subreddit_name).new(limit=limit)

            for submission in stream:
                fetched_count += 1
                data = _praw_submission_to_dict(submission)
                submission_mentions, created_utc = submission_dict_to_mentions(
                    data, source=self.source, since_ts=since_ts
                )
                if created_utc is None:
                    # post is older than cursor → stop paging this sub
                    break
                if max_ts_seen is None or created_utc > max_ts_seen:
                    max_ts_seen = created_utc
                if submission_mentions:
                    mention_post_count += 1
                    mentions.extend(submission_mentions)

        new_cursor = None if max_ts_seen is None else f"{max_ts_seen:.0f}"
        return FetchBatch(
            mentions=mentions,
            new_cursor=new_cursor,
            fetched_count=fetched_count,
            mention_post_count=mention_post_count,
        )
