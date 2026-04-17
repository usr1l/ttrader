"""Sentiment routes.

Public polling endpoints (GET) land here once Phase 4's pipeline + rollups
exist. Dev-only POSTs mirror the Phase 3 pattern — async handlers with
their own `SessionLocal()` scope to avoid the sync-dependency test deadlock.
"""
from __future__ import annotations

import asyncio
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import desc

from app.common.time import utc_now
from app.config import get_settings
from app import database
from app.models.db import MentionScore, RawMention, SentimentRollup
from app.models.schemas import (
    SentimentMentionRead,
    SentimentPipelineRunResponse,
    SentimentRollupRead,
    SentimentRollupRunResponse,
    SentimentTickerResponse,
    SentimentVelocityPoint,
    SentimentWindow,
)
from app.sentiment.scrapers import run_reddit_scrape

router = APIRouter()

_WINDOWS: tuple[str, ...] = ("5m", "1h", "24h", "7d")
_VELOCITY_DEFAULTS: dict[str, timedelta] = {
    "5m": timedelta(minutes=1),
    "1h": timedelta(minutes=1),
    "24h": timedelta(minutes=5),
    "7d": timedelta(hours=1),
}


def _require_debug() -> None:
    if not get_settings().debug:
        raise HTTPException(status_code=404)


@router.post("/scrape/reddit")
async def trigger_reddit_scrape() -> dict:
    """Run one Reddit ingestion pass and return a summary. Dev-only."""
    _require_debug()
    with database.SessionLocal() as db:
        result = run_reddit_scrape(db)
    return result.to_dict()


@router.post("/pipeline/run", response_model=SentimentPipelineRunResponse)
async def trigger_pipeline_run() -> SentimentPipelineRunResponse:
    """Score unscored raw_mentions. Dev-only."""
    _require_debug()
    from app.sentiment.pipeline import score_new_mentions

    with database.SessionLocal() as db:
        result = await score_new_mentions(db)
    return SentimentPipelineRunResponse(
        scored=result.scored,
        escalated=result.escalated,
        budget_blocked=result.budget_blocked,
        errors=result.errors,
        fetched=result.fetched,
    )


@router.post("/rollup/run", response_model=SentimentRollupRunResponse)
async def trigger_rollup_run(
    window: str = Query(default="all"),
) -> SentimentRollupRunResponse:
    """Rebuild rollups for one window or all. Dev-only."""
    _require_debug()
    from app.sentiment.aggregator import rollup_all

    if window == "all":
        windows = list(_WINDOWS)
    elif window in _WINDOWS:
        windows = [window]
    else:
        raise HTTPException(status_code=400, detail=f"unknown window: {window}")

    def _run() -> tuple[int, int, int, list[str]]:
        with database.SessionLocal() as db:
            result = rollup_all(db, windows)
        return (
            result.tickers_rolled,
            result.inserted,
            result.updated,
            result.windows_processed,
        )

    tickers, inserted, updated, processed = await asyncio.to_thread(_run)
    return SentimentRollupRunResponse(
        tickers_rolled=tickers,
        windows_processed=processed,  # type: ignore[arg-type]
        inserted=inserted,
        updated=updated,
    )


@router.get("/{ticker}", response_model=SentimentTickerResponse)
async def get_sentiment_by_ticker(ticker: str) -> SentimentTickerResponse:
    """Return the latest snapshot per window. Missing windows are null
    (never 404) so the UI gets a stable shape."""
    ticker_upper = ticker.upper()
    windows: dict[str, SentimentRollupRead | None] = {w: None for w in _WINDOWS}
    last_updated = None

    with database.SessionLocal() as db:
        for w in _WINDOWS:
            latest = (
                db.query(SentimentRollup)
                .filter(SentimentRollup.ticker == ticker_upper)
                .filter(SentimentRollup.window == w)
                .order_by(desc(SentimentRollup.as_of))
                .first()
            )
            if latest is None:
                continue
            windows[w] = SentimentRollupRead(
                window=w,  # type: ignore[arg-type]
                as_of=latest.as_of,
                mention_count=latest.mention_count,
                positive_pct=latest.positive_pct,
                negative_pct=latest.negative_pct,
                neutral_pct=latest.neutral_pct,
                avg_polarity=latest.avg_polarity,
                net_polarity=latest.net_polarity,
                velocity=latest.velocity,
                source_mix=dict(latest.source_mix_json or {}),
                top_posts=dict(latest.top_posts_json or {}),
            )
            if last_updated is None or latest.as_of > last_updated:
                last_updated = latest.as_of

    return SentimentTickerResponse(
        ticker=ticker_upper, last_updated=last_updated, windows=windows
    )


@router.get("/{ticker}/mentions", response_model=list[SentimentMentionRead])
async def get_ticker_mentions(
    ticker: str,
    limit: int = Query(default=50, ge=1, le=500),
    source: str | None = Query(default=None),
    label: str | None = Query(default=None),
) -> list[SentimentMentionRead]:
    """Recent mentions for a ticker, newest first, optionally filtered by
    source or (post-scoring) label."""
    ticker_upper = ticker.upper()
    out: list[SentimentMentionRead] = []

    with database.SessionLocal() as db:
        query = (
            db.query(RawMention, MentionScore)
            .outerjoin(MentionScore, MentionScore.mention_id == RawMention.id)
            .filter(RawMention.ticker == ticker_upper)
        )
        if source:
            query = query.filter(RawMention.source == source)
        if label:
            query = query.filter(MentionScore.label == label)
        rows = query.order_by(desc(RawMention.created_at)).limit(limit).all()

        for mention, score in rows:
            out.append(
                SentimentMentionRead(
                    id=mention.id,
                    source=mention.source,
                    external_id=mention.external_id,
                    ticker=mention.ticker,
                    author=mention.author,
                    title=mention.title,
                    text=mention.text,
                    url=mention.url,
                    created_at=mention.created_at,
                    label=score.label if score else None,
                    polarity=score.polarity if score else None,
                    confidence=score.confidence if score else None,
                    topic=score.topic if score else None,  # type: ignore[arg-type]
                    escalated=score.escalated if score else None,
                )
            )

    return out


@router.get("/{ticker}/velocity", response_model=list[SentimentVelocityPoint])
async def get_ticker_velocity(
    ticker: str,
    window: str = Query(default="24h"),
    limit: int = Query(default=96, ge=1, le=1000),
) -> list[SentimentVelocityPoint]:
    """Time series of rollup snapshots for a sparkline."""
    if window not in _WINDOWS:
        raise HTTPException(status_code=400, detail=f"unknown window: {window}")
    ticker_upper = ticker.upper()

    with database.SessionLocal() as db:
        rows = (
            db.query(SentimentRollup)
            .filter(SentimentRollup.ticker == ticker_upper)
            .filter(SentimentRollup.window == window)
            .order_by(desc(SentimentRollup.as_of))
            .limit(limit)
            .all()
        )

    # Return oldest → newest so the UI can plot left-to-right without reversing
    rows = list(reversed(rows))
    return [
        SentimentVelocityPoint(
            as_of=r.as_of,
            avg_polarity=r.avg_polarity,
            net_polarity=r.net_polarity,
            mention_count=r.mention_count,
            velocity=r.velocity,
        )
        for r in rows
    ]


# Keep unused import silenced until Phase 5+
_ = utc_now
_ = SentimentWindow
