"""Reddit scraper unit tests.

We don't touch PRAW or the network — `FakeReddit` mimics the small PRAW
surface the scraper actually uses: `reddit.subreddit(name).new(limit=...)`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterable

import pytest

from app.sentiment.scrapers.reddit import RedditScraper


@dataclass
class _FakeAuthor:
    name: str


@dataclass
class _FakeSubredditRef:
    display_name: str


@dataclass
class _FakeSubmission:
    id: str
    title: str
    selftext: str
    created_utc: float
    subreddit: _FakeSubredditRef = field(default_factory=lambda: _FakeSubredditRef("wallstreetbets"))
    author: _FakeAuthor | None = None
    permalink: str = ""
    score: int = 1
    num_comments: int = 0
    upvote_ratio: float = 0.5
    over_18: bool = False
    spoiler: bool = False
    stickied: bool = False
    locked: bool = False
    is_self: bool = True


class _FakeSubredditClient:
    def __init__(self, submissions: Iterable[_FakeSubmission]):
        self._submissions = list(submissions)

    def new(self, limit: int):
        return list(self._submissions[:limit])


class _FakeReddit:
    def __init__(self, per_sub: dict[str, list[_FakeSubmission]]):
        self._per_sub = per_sub
        self.subreddit_calls: list[str] = []

    def subreddit(self, name: str) -> _FakeSubredditClient:
        self.subreddit_calls.append(name)
        return _FakeSubredditClient(self._per_sub.get(name, []))


# ---------- helpers ----------


def _now_ts() -> float:
    return datetime.now(timezone.utc).timestamp()


def _mk(id: str, title: str = "", selftext: str = "", offset: float = 0.0) -> _FakeSubmission:
    return _FakeSubmission(
        id=id,
        title=title,
        selftext=selftext,
        created_utc=_now_ts() + offset,  # negative offsets = older
        author=_FakeAuthor(name="alice"),
        permalink=f"/r/wallstreetbets/comments/{id}/",
    )


# ---------- tests ----------


def test_multi_ticker_fan_out_to_multiple_rows() -> None:
    reddit = _FakeReddit({"wallstreetbets": [_mk("post1", title="long $NVDA and $AMD today")]})
    scraper = RedditScraper(reddit=reddit, subreddits=["wallstreetbets"], fetch_limit=10, initial_lookback=10)
    batch = scraper.fetch_since(cursor=None)
    tickers = sorted(m.ticker for m in batch.mentions)
    assert tickers == ["AMD", "NVDA"]
    assert batch.mention_post_count == 1
    assert batch.fetched_count == 1


def test_post_without_cashtag_emits_nothing() -> None:
    reddit = _FakeReddit({"wallstreetbets": [_mk("post1", title="TSLA going up", selftext="no dollar signs")]})
    scraper = RedditScraper(reddit=reddit, subreddits=["wallstreetbets"], fetch_limit=10, initial_lookback=10)
    batch = scraper.fetch_since(None)
    assert batch.mentions == []
    assert batch.mention_post_count == 0
    assert batch.fetched_count == 1


def test_cashtags_normalize_to_uppercase_and_dedupe_within_post() -> None:
    reddit = _FakeReddit({"wallstreetbets": [_mk("post1", title="$tsla $TSLA $Tsla", selftext="")]})
    scraper = RedditScraper(reddit=reddit, subreddits=["wallstreetbets"], fetch_limit=10, initial_lookback=10)
    batch = scraper.fetch_since(None)
    assert [m.ticker for m in batch.mentions] == ["TSLA"]


def test_cursor_stops_at_older_posts() -> None:
    # posts at -60, -30, 0 (newest first order from PRAW's new feed)
    subs = [
        _mk("new3", title="$AAPL", offset=0),
        _mk("new2", title="$AAPL", offset=-30),
        _mk("old",  title="$AAPL", offset=-120),
    ]
    reddit = _FakeReddit({"wallstreetbets": subs})
    scraper = RedditScraper(reddit=reddit, subreddits=["wallstreetbets"], fetch_limit=10, initial_lookback=10)
    # Cursor at -60 means we should get new3 and new2, skip "old"
    cursor_ts = subs[1].created_utc - 1  # between new2 and old
    batch = scraper.fetch_since(cursor=f"{cursor_ts:.0f}")
    ids = [m.external_id for m in batch.mentions]
    assert "old" not in ids


def test_handles_deleted_author() -> None:
    sub = _mk("post1", title="$NVDA")
    sub.author = None  # deleted account
    reddit = _FakeReddit({"wallstreetbets": [sub]})
    scraper = RedditScraper(reddit=reddit, subreddits=["wallstreetbets"], fetch_limit=10, initial_lookback=10)
    batch = scraper.fetch_since(None)
    assert batch.mentions[0].author == "[deleted]"


def test_initial_lookback_used_when_no_cursor() -> None:
    # Generate 50 posts; initial_lookback=5 should cap the fetch
    subs = [_mk(f"p{i}", title="$MSFT", offset=-i) for i in range(50)]
    reddit = _FakeReddit({"wallstreetbets": subs})
    scraper = RedditScraper(reddit=reddit, subreddits=["wallstreetbets"], fetch_limit=100, initial_lookback=5)
    batch = scraper.fetch_since(cursor=None)
    assert batch.fetched_count == 5


def test_cursor_advances_to_newest_timestamp() -> None:
    subs = [
        _mk("p1", title="$NVDA", offset=-10),
        _mk("p2", title="$NVDA", offset=-5),
        _mk("p3", title="$NVDA", offset=0),
    ]
    reddit = _FakeReddit({"wallstreetbets": subs})
    scraper = RedditScraper(reddit=reddit, subreddits=["wallstreetbets"], fetch_limit=10, initial_lookback=10)
    batch = scraper.fetch_since(None)
    assert batch.new_cursor is not None
    assert float(batch.new_cursor) == pytest.approx(subs[2].created_utc, rel=0, abs=1.0)


def test_empty_subreddit_list_returns_empty() -> None:
    reddit = _FakeReddit({})
    scraper = RedditScraper(reddit=reddit, subreddits=[], fetch_limit=10, initial_lookback=10)
    batch = scraper.fetch_since(None)
    assert batch.mentions == []
    assert batch.new_cursor is None
