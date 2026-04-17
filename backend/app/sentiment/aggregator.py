"""Per-ticker, per-window rollup aggregator.

Produces one `sentiment_rollups` row per (ticker, window, as_of) tuple.
`as_of` is floored to the window's cadence so snapshots land on a clean grid
and the UNIQUE constraint plays nice with the "did we already run this tick?"
idempotency check.

Touched-only scope:
- active tickers are any ticker with a `mention_scores.created_at` inside the
  window, PLUS any ticker whose last rollup snapshot for this window is
  recent enough that it still deserves a final decay (zero-activity) row
  before the UI drops it from the chart.

Velocity = `avg_polarity(current) - avg_polarity(previous snapshot)` for the
same ticker+window. First snapshot's velocity is 0.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

from sqlalchemy import and_, case, desc, func
from sqlalchemy.orm import Session

from app.common.logging import get_logger
from app.common.time import utc_now
from app.models.db import MentionScore, RawMention, SentimentRollup

log = get_logger("sentiment.aggregator")

# Window → (lookback, cadence_floor) pairs
WINDOW_LOOKBACK: dict[str, timedelta] = {
    "5m": timedelta(minutes=5),
    "1h": timedelta(hours=1),
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
}
# Cadence at which a window's snapshots are produced — used to floor `as_of`
# and to decide how far back to look for "still-decaying" tickers.
WINDOW_CADENCE: dict[str, timedelta] = {
    "5m": timedelta(minutes=1),
    "1h": timedelta(minutes=1),
    "24h": timedelta(minutes=5),
    "7d": timedelta(hours=1),
}


@dataclass
class RollupRunResult:
    tickers_rolled: int = 0
    windows_processed: list[str] = None  # type: ignore[assignment]
    inserted: int = 0
    updated: int = 0

    def __post_init__(self) -> None:
        if self.windows_processed is None:
            self.windows_processed = []

    def to_dict(self) -> dict:
        return {
            "tickers_rolled": self.tickers_rolled,
            "windows_processed": self.windows_processed,
            "inserted": self.inserted,
            "updated": self.updated,
        }


def floor_as_of(now: datetime, window: str) -> datetime:
    """Floor `now` to the cadence of `window`. Returns naive UTC."""
    cadence = WINDOW_CADENCE[window]
    if cadence == timedelta(minutes=1):
        return now.replace(second=0, microsecond=0)
    if cadence == timedelta(minutes=5):
        minute = (now.minute // 5) * 5
        return now.replace(minute=minute, second=0, microsecond=0)
    if cadence == timedelta(hours=1):
        return now.replace(minute=0, second=0, microsecond=0)
    # Fallback — should never hit
    return now.replace(second=0, microsecond=0)


def _active_tickers(db: Session, window: str, as_of: datetime) -> set[str]:
    """Tickers that should have a row emitted for this snapshot."""
    lookback = WINDOW_LOOKBACK[window]
    cadence = WINDOW_CADENCE[window]
    window_start = as_of - lookback

    # 1. Any ticker with a scored mention in the current window
    touched = {
        row[0]
        for row in db.query(MentionScore.ticker)
        .filter(MentionScore.created_at > window_start)
        .filter(MentionScore.created_at <= as_of)
        .distinct()
        .all()
    }

    # 2. Any ticker with a recent rollup snapshot — gives us one more
    #    snapshot of decay before the UI drops them.
    decay_cutoff = as_of - (lookback + cadence)
    recent = {
        row[0]
        for row in db.query(SentimentRollup.ticker)
        .filter(SentimentRollup.window == window)
        .filter(SentimentRollup.as_of >= decay_cutoff)
        .distinct()
        .all()
    }
    return touched | recent


def _previous_snapshot(
    db: Session, ticker: str, window: str, as_of: datetime
) -> SentimentRollup | None:
    return (
        db.query(SentimentRollup)
        .filter(
            and_(
                SentimentRollup.ticker == ticker,
                SentimentRollup.window == window,
                SentimentRollup.as_of < as_of,
            )
        )
        .order_by(desc(SentimentRollup.as_of))
        .first()
    )


def _compute_window_stats(
    db: Session, ticker: str, window: str, as_of: datetime
) -> tuple[dict, dict[str, int], dict[str, list[int]]]:
    """Return (stats, source_mix, top_posts) for one ticker+window."""
    lookback = WINDOW_LOOKBACK[window]
    window_start = as_of - lookback

    base_query = (
        db.query(MentionScore)
        .filter(MentionScore.ticker == ticker)
        .filter(MentionScore.created_at > window_start)
        .filter(MentionScore.created_at <= as_of)
    )

    count_row = (
        base_query.with_entities(
            func.count(MentionScore.id),
            func.sum(case((MentionScore.label == "positive", 1), else_=0)),
            func.sum(case((MentionScore.label == "negative", 1), else_=0)),
            func.sum(case((MentionScore.label == "neutral", 1), else_=0)),
            func.avg(MentionScore.polarity),
            func.sum(MentionScore.polarity),
        ).one()
    )
    count = int(count_row[0] or 0)
    pos = int(count_row[1] or 0)
    neg = int(count_row[2] or 0)
    neu = int(count_row[3] or 0)
    avg_polarity = float(count_row[4] or 0.0)
    net_polarity = float(count_row[5] or 0.0)

    if count > 0:
        pos_pct = pos / count
        neg_pct = neg / count
        neu_pct = neu / count
    else:
        pos_pct = neg_pct = neu_pct = 0.0

    # Source mix (joined to raw_mentions for source column)
    source_mix: dict[str, int] = {}
    if count > 0:
        mix_rows = (
            db.query(RawMention.source, func.count(MentionScore.id))
            .join(MentionScore, MentionScore.mention_id == RawMention.id)
            .filter(MentionScore.ticker == ticker)
            .filter(MentionScore.created_at > window_start)
            .filter(MentionScore.created_at <= as_of)
            .group_by(RawMention.source)
            .all()
        )
        source_mix = {src: int(c) for src, c in mix_rows}

    # Top posts: 3 most-positive + 3 most-negative raw_mention ids,
    # ordered by polarity extremity then newest first as a tiebreak.
    top_positive_ids: list[int] = []
    top_negative_ids: list[int] = []
    if count > 0:
        pos_rows = (
            base_query.with_entities(MentionScore.mention_id)
            .order_by(desc(MentionScore.polarity), desc(MentionScore.created_at))
            .limit(3)
            .all()
        )
        neg_rows = (
            base_query.with_entities(MentionScore.mention_id)
            .order_by(MentionScore.polarity.asc(), desc(MentionScore.created_at))
            .limit(3)
            .all()
        )
        top_positive_ids = [int(r[0]) for r in pos_rows]
        top_negative_ids = [int(r[0]) for r in neg_rows]

    stats = {
        "mention_count": count,
        "positive_pct": pos_pct,
        "negative_pct": neg_pct,
        "neutral_pct": neu_pct,
        "avg_polarity": avg_polarity,
        "net_polarity": net_polarity,
    }
    top_posts = {"positive": top_positive_ids, "negative": top_negative_ids}
    return stats, source_mix, top_posts


def _upsert_rollup(
    db: Session,
    *,
    ticker: str,
    window: str,
    as_of: datetime,
    stats: dict,
    source_mix: dict[str, int],
    top_posts: dict[str, list[int]],
    velocity: float,
) -> bool:
    """Insert or update the rollup row. Returns True if inserted, False if updated."""
    existing = (
        db.query(SentimentRollup)
        .filter(
            and_(
                SentimentRollup.ticker == ticker,
                SentimentRollup.window == window,
                SentimentRollup.as_of == as_of,
            )
        )
        .one_or_none()
    )
    if existing is None:
        row = SentimentRollup(
            ticker=ticker,
            window=window,
            as_of=as_of,
            mention_count=stats["mention_count"],
            positive_pct=stats["positive_pct"],
            negative_pct=stats["negative_pct"],
            neutral_pct=stats["neutral_pct"],
            avg_polarity=stats["avg_polarity"],
            net_polarity=stats["net_polarity"],
            velocity=velocity,
            source_mix_json=source_mix,
            top_posts_json=top_posts,
        )
        db.add(row)
        db.flush()
        return True

    existing.mention_count = stats["mention_count"]
    existing.positive_pct = stats["positive_pct"]
    existing.negative_pct = stats["negative_pct"]
    existing.neutral_pct = stats["neutral_pct"]
    existing.avg_polarity = stats["avg_polarity"]
    existing.net_polarity = stats["net_polarity"]
    existing.velocity = velocity
    existing.source_mix_json = source_mix
    existing.top_posts_json = top_posts
    db.flush()
    return False


def rollup_window(
    db: Session,
    window: str,
    as_of: datetime | None = None,
) -> RollupRunResult:
    """Compute all per-ticker snapshots for a single window at a flush time."""
    if window not in WINDOW_LOOKBACK:
        raise ValueError(f"unknown window: {window!r}")

    now = as_of or utc_now()
    floored = floor_as_of(now, window)

    tickers = sorted(_active_tickers(db, window, floored))
    result = RollupRunResult(windows_processed=[window])

    for ticker in tickers:
        stats, source_mix, top_posts = _compute_window_stats(db, ticker, window, floored)
        prev = _previous_snapshot(db, ticker, window, floored)
        velocity = stats["avg_polarity"] - (prev.avg_polarity if prev is not None else stats["avg_polarity"])
        inserted = _upsert_rollup(
            db,
            ticker=ticker,
            window=window,
            as_of=floored,
            stats=stats,
            source_mix=source_mix,
            top_posts=top_posts,
            velocity=velocity,
        )
        result.tickers_rolled += 1
        if inserted:
            result.inserted += 1
        else:
            result.updated += 1

    db.commit()
    log.info(
        "aggregator.window.done",
        window=window,
        as_of=floored.isoformat(),
        tickers=result.tickers_rolled,
        inserted=result.inserted,
        updated=result.updated,
    )
    return result


def rollup_all(
    db: Session,
    windows: Iterable[str],
    as_of: datetime | None = None,
) -> RollupRunResult:
    """Run rollups for multiple windows in one invocation (single commit per window)."""
    combined = RollupRunResult(windows_processed=[])
    for window in windows:
        sub = rollup_window(db, window, as_of=as_of)
        combined.tickers_rolled += sub.tickers_rolled
        combined.inserted += sub.inserted
        combined.updated += sub.updated
        combined.windows_processed.extend(sub.windows_processed)
    return combined
