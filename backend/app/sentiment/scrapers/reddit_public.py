"""Reddit submission scraper — public JSON path (no OAuth).

Hits `https://www.reddit.com/r/{sub}/new.json` directly. No app, no policy
gate, no client credentials. Reddit allows ~60 requests/minute per IP for
unauthenticated clients; our default schedule (*/5 min × ~5 subreddits)
stays well under that.

Per-subreddit error boundary: one subreddit's failure doesn't abort the
others — we log and move on. 429 responses widen the next-attempt back-off
via `tenacity`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from app.common.logging import get_logger
from app.common.retry import retry_http
from app.sentiment.scrapers.base import FetchBatch, RawMentionInput, Scraper
from app.sentiment.scrapers.reddit_common import (
    parse_cursor,
    submission_dict_to_mentions,
)

log = get_logger("sentiment.scrapers.reddit_public")

_DEFAULT_BASE_URL = "https://www.reddit.com"
_DEFAULT_TIMEOUT = httpx.Timeout(connect=5.0, read=20.0, write=5.0, pool=5.0)


@dataclass
class RedditPublicScraper(Scraper):
    """No-auth Reddit ingestion via the public `.json` listing endpoints.

    `http_client` is injectable for tests; production callers pass None and
    get a default httpx.Client configured with a sensible User-Agent.
    """

    subreddits: list[str]
    user_agent: str
    fetch_limit: int = 100
    initial_lookback: int = 25
    base_url: str = _DEFAULT_BASE_URL
    http_client: httpx.Client | None = None
    source: str = "reddit"

    def _get_client(self) -> httpx.Client:
        if self.http_client is not None:
            return self.http_client
        return httpx.Client(
            base_url=self.base_url,
            timeout=_DEFAULT_TIMEOUT,
            headers={"User-Agent": self.user_agent, "Accept": "application/json"},
            follow_redirects=True,
        )

    def fetch_since(self, cursor: str | None) -> FetchBatch:
        since_ts = parse_cursor(cursor)
        limit = self.fetch_limit if since_ts is not None else self.initial_lookback

        mentions: list[RawMentionInput] = []
        max_ts_seen: float | None = None
        fetched_count = 0
        mention_post_count = 0
        failed_subreddits = 0

        client = self._get_client()
        owns_client = self.http_client is None
        try:
            for subreddit_name in self.subreddits:
                try:
                    listing = self._fetch_listing(client, subreddit_name, limit)
                except Exception as exc:
                    # Per-subreddit error boundary — log and move on
                    log.warning(
                        "reddit_public.subreddit.failed",
                        subreddit=subreddit_name,
                        error=type(exc).__name__,
                        message=str(exc)[:200],
                    )
                    failed_subreddits += 1
                    continue

                for child in listing:
                    data = child.get("data") if isinstance(child, dict) else None
                    if not isinstance(data, dict):
                        continue
                    fetched_count += 1
                    submission_mentions, created_utc = submission_dict_to_mentions(
                        data, source=self.source, since_ts=since_ts
                    )
                    if created_utc is None:
                        # Post older than cursor → stop paging this sub (listing is
                        # newest-first, so nothing newer comes after an "old" hit).
                        break
                    if max_ts_seen is None or created_utc > max_ts_seen:
                        max_ts_seen = created_utc
                    if submission_mentions:
                        mention_post_count += 1
                        mentions.extend(submission_mentions)
        finally:
            if owns_client:
                client.close()

        new_cursor = None if max_ts_seen is None else f"{max_ts_seen:.0f}"
        return FetchBatch(
            mentions=mentions,
            new_cursor=new_cursor,
            fetched_count=fetched_count,
            mention_post_count=mention_post_count,
            cursor_is_complete=failed_subreddits == 0,
        )

    @retry_http(max_attempts=3)
    def _fetch_listing(
        self, client: httpx.Client, subreddit: str, limit: int
    ) -> list[dict[str, Any]]:
        """Fetch one subreddit's `new.json` and return the list of children dicts.

        The retry decorator covers 429s + transient network errors; on final
        failure the exception is re-raised so `fetch_since` can record it in
        its per-subreddit error boundary.
        """
        url = f"/r/{subreddit}/new.json"
        resp = client.get(url, params={"limit": limit, "raw_json": 1})
        resp.raise_for_status()
        body = resp.json()
        if not isinstance(body, dict):
            return []
        data = body.get("data")
        if not isinstance(data, dict):
            return []
        children = data.get("children")
        return children if isinstance(children, list) else []
