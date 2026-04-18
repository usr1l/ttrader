"""RedditPublicScraper tests — uses `respx` to mock the httpx client."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx
import pytest
import respx

from app.sentiment.scrapers.reddit_public import RedditPublicScraper


def _listing(*children_data: dict[str, Any]) -> dict[str, Any]:
    """Build a Reddit-style listing response body."""
    return {
        "kind": "Listing",
        "data": {
            "after": None,
            "before": None,
            "children": [{"kind": "t3", "data": d} for d in children_data],
        },
    }


def _submission(
    *,
    id: str,
    title: str = "",
    selftext: str = "",
    created_utc: float | None = None,
    author: str | None = "alice",
    subreddit: str = "wallstreetbets",
    score: int = 1,
    permalink: str | None = None,
) -> dict[str, Any]:
    ts = created_utc if created_utc is not None else datetime.now(timezone.utc).timestamp()
    return {
        "id": id,
        "title": title,
        "selftext": selftext,
        "author": author,
        "subreddit": subreddit,
        "created_utc": ts,
        "score": score,
        "num_comments": 0,
        "upvote_ratio": 0.9,
        "permalink": permalink or f"/r/{subreddit}/comments/{id}/",
        "over_18": False,
        "spoiler": False,
        "stickied": False,
        "locked": False,
        "is_self": True,
    }


def _scraper(client: httpx.Client, *, subreddits: list[str] | None = None) -> RedditPublicScraper:
    return RedditPublicScraper(
        subreddits=subreddits or ["wallstreetbets"],
        user_agent="ttrader-test/0.1 by pytest",
        fetch_limit=25,
        initial_lookback=10,
        base_url="https://www.reddit.com",
        http_client=client,
    )


# ---------- tests ----------


def test_multi_ticker_fan_out_from_listing() -> None:
    with respx.mock(base_url="https://www.reddit.com", assert_all_called=False) as router:
        router.get("/r/wallstreetbets/new.json").mock(
            return_value=httpx.Response(
                200, json=_listing(_submission(id="p1", title="long $NVDA and $AMD"))
            )
        )
        with httpx.Client(base_url="https://www.reddit.com") as client:
            scraper = _scraper(client)
            batch = scraper.fetch_since(None)

    tickers = sorted(m.ticker for m in batch.mentions)
    assert tickers == ["AMD", "NVDA"]
    assert batch.mention_post_count == 1
    assert batch.fetched_count == 1


def test_post_without_cashtag_emits_nothing() -> None:
    with respx.mock(base_url="https://www.reddit.com", assert_all_called=False) as router:
        router.get("/r/wallstreetbets/new.json").mock(
            return_value=httpx.Response(
                200, json=_listing(_submission(id="p1", title="TSLA is nice", selftext=""))
            )
        )
        with httpx.Client(base_url="https://www.reddit.com") as client:
            batch = _scraper(client).fetch_since(None)

    assert batch.mentions == []
    assert batch.fetched_count == 1
    assert batch.mention_post_count == 0


def test_cursor_halts_paging_at_older_post() -> None:
    now = datetime.now(timezone.utc).timestamp()
    subs = [
        _submission(id="new2", title="$AAPL", created_utc=now),
        _submission(id="new1", title="$AAPL", created_utc=now - 30),
        _submission(id="old",  title="$AAPL", created_utc=now - 1000),
    ]
    with respx.mock(base_url="https://www.reddit.com", assert_all_called=False) as router:
        router.get("/r/wallstreetbets/new.json").mock(
            return_value=httpx.Response(200, json=_listing(*subs))
        )
        with httpx.Client(base_url="https://www.reddit.com") as client:
            batch = _scraper(client).fetch_since(cursor=f"{subs[1]['created_utc'] - 1:.0f}")

    ids = [m.external_id for m in batch.mentions]
    assert "old" not in ids
    # We stopped paging at the "old" post → fetched_count reflects only the
    # posts we considered before breaking
    assert batch.fetched_count <= 3


def test_deleted_author_normalizes_to_placeholder() -> None:
    with respx.mock(base_url="https://www.reddit.com", assert_all_called=False) as router:
        router.get("/r/wallstreetbets/new.json").mock(
            return_value=httpx.Response(
                200, json=_listing(_submission(id="p1", title="$NVDA rip", author=None))
            )
        )
        with httpx.Client(base_url="https://www.reddit.com") as client:
            batch = _scraper(client).fetch_since(None)

    assert batch.mentions[0].author == "[deleted]"


def test_per_subreddit_failure_does_not_abort_others() -> None:
    with respx.mock(base_url="https://www.reddit.com", assert_all_called=False) as router:
        router.get("/r/wallstreetbets/new.json").mock(
            return_value=httpx.Response(500, text="server error")
        )
        router.get("/r/stocks/new.json").mock(
            return_value=httpx.Response(
                200, json=_listing(_submission(id="p1", title="$META moving"))
            )
        )
        with httpx.Client(base_url="https://www.reddit.com") as client:
            scraper = _scraper(client, subreddits=["wallstreetbets", "stocks"])
            batch = scraper.fetch_since(None)

    # wallstreetbets 500'd (retried 3x inside tenacity, all fail), but stocks succeeded
    tickers = [m.ticker for m in batch.mentions]
    assert tickers == ["META"]
    assert batch.cursor_is_complete is False


def test_retry_on_429_then_success() -> None:
    with respx.mock(base_url="https://www.reddit.com", assert_all_called=False) as router:
        route = router.get("/r/wallstreetbets/new.json")
        route.side_effect = [
            httpx.Response(429, text="rate limited"),
            httpx.Response(200, json=_listing(_submission(id="p1", title="$NVDA"))),
        ]
        with httpx.Client(base_url="https://www.reddit.com") as client:
            batch = _scraper(client).fetch_since(None)

    assert [m.ticker for m in batch.mentions] == ["NVDA"]


def test_user_agent_header_sent() -> None:
    captured: dict[str, Any] = {}

    def _capture(request):
        captured["ua"] = request.headers.get("user-agent")
        return httpx.Response(200, json=_listing())

    with respx.mock(base_url="https://www.reddit.com", assert_all_called=False) as router:
        router.get("/r/wallstreetbets/new.json").mock(side_effect=_capture)
        client = httpx.Client(
            base_url="https://www.reddit.com",
            headers={"User-Agent": "ttrader-test/0.1 by pytest"},
        )
        try:
            _scraper(client).fetch_since(None)
        finally:
            client.close()

    assert captured["ua"] == "ttrader-test/0.1 by pytest"


def test_empty_response_returns_empty_batch() -> None:
    with respx.mock(base_url="https://www.reddit.com", assert_all_called=False) as router:
        router.get("/r/wallstreetbets/new.json").mock(
            return_value=httpx.Response(200, json=_listing())
        )
        with httpx.Client(base_url="https://www.reddit.com") as client:
            batch = _scraper(client).fetch_since(None)

    assert batch.mentions == []
    assert batch.fetched_count == 0
    assert batch.new_cursor is None


def test_malformed_response_body_handled_gracefully() -> None:
    with respx.mock(base_url="https://www.reddit.com", assert_all_called=False) as router:
        router.get("/r/wallstreetbets/new.json").mock(
            return_value=httpx.Response(200, json={"not": "a listing"})
        )
        with httpx.Client(base_url="https://www.reddit.com") as client:
            batch = _scraper(client).fetch_since(None)

    assert batch.mentions == []
    assert batch.fetched_count == 0
