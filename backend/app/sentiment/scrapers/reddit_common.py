"""Shared Reddit submission parsing, used by both the OAuth (PRAW) and public
JSON scrapers. Both paths eventually produce the same `RawMentionInput` rows,
so the "submission → mention(s)" conversion lives here once.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.sentiment.scrapers.base import RawMentionInput
from app.sentiment.ticker_ner import extract_cashtags

# Keys we keep from a submission when building raw_json. Everything else is
# noise (flair richtext, upvote histories, awarding metadata, etc.).
RAW_KEEP_KEYS: tuple[str, ...] = (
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


def parse_cursor(cursor: str | None) -> float | None:
    """Cursor format is a unix timestamp as string."""
    if not cursor:
        return None
    try:
        return float(cursor)
    except (TypeError, ValueError):
        return None


def trim_text(value: str | None, limit: int = 4000) -> str:
    if not value:
        return ""
    return value if len(value) <= limit else value[: limit - 3] + "..."


def normalize_author(author_field: Any) -> str:
    """Return a stable author string for both PRAW objects and JSON dicts."""
    if author_field is None:
        return "[deleted]"
    if isinstance(author_field, str):
        return author_field or "[deleted]"
    # PRAW Redditor
    try:
        name = getattr(author_field, "name", None)
        if name:
            return str(name)
    except Exception:
        pass
    return "[deleted]"


def build_raw_json(data: dict[str, Any]) -> dict[str, Any]:
    """Pick reprocessing-essential fields out of a submission dict."""
    out: dict[str, Any] = {}
    for key in RAW_KEEP_KEYS:
        value = data.get(key)
        if value is None:
            continue
        if isinstance(value, (str, int, float, bool)):
            out[key] = value
        else:
            try:
                out[key] = str(value)
            except Exception:
                continue
    return out


def submission_dict_to_mentions(
    data: dict[str, Any],
    *,
    source: str,
    since_ts: float | None,
) -> tuple[list[RawMentionInput], float | None]:
    """Return (mentions_for_this_post, created_utc_if_processed).

    mentions is empty if the post is already ingested (by cursor) or has no
    cashtag hits. created_utc is returned in either case so the caller can
    still advance the cursor — even a "no mentions" post contributes to the
    watermark.
    """
    created_utc = float(data.get("created_utc", 0) or 0)
    if since_ts is not None and created_utc <= since_ts:
        return [], None

    title = trim_text(data.get("title", ""), limit=500)
    selftext = trim_text(data.get("selftext", ""), limit=4000)
    combined = f"{title}\n\n{selftext}".strip() if selftext else title
    tickers = extract_cashtags(combined)
    if not tickers:
        return [], created_utc

    ext_id = str(data.get("id", ""))
    permalink = data.get("permalink", "") or ""
    if isinstance(permalink, str) and permalink.startswith("/"):
        url = f"https://www.reddit.com{permalink}"
    else:
        url = str(permalink or data.get("url", "") or "")
    created_at_dt = datetime.fromtimestamp(created_utc, tz=timezone.utc).replace(tzinfo=None)
    author = normalize_author(data.get("author"))
    raw_json = build_raw_json(data)

    return (
        [
            RawMentionInput(
                source=source,
                external_id=ext_id,
                ticker=ticker,
                author=author,
                title=title,
                text=combined,
                url=url,
                created_at=created_at_dt,
                raw_json=raw_json,
            )
            for ticker in tickers
        ],
        created_utc,
    )
