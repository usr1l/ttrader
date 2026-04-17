"""Rollup aggregator tests (DB, pure-python).

Seed mention_scores directly (bypassing the scoring pipeline) so we can
assert aggregator math in isolation.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app import database
from app.models.db import MentionScore, RawMention, SentimentRollup
from app.sentiment.aggregator import (
    WINDOW_LOOKBACK,
    floor_as_of,
    rollup_all,
    rollup_window,
)


def _seed_mention(
    *,
    ext_id: str,
    ticker: str,
    label: str,
    polarity: float,
    created_at: datetime,
    source: str = "reddit",
) -> int:
    with database.SessionLocal() as db:
        rm = RawMention(
            source=source,
            external_id=ext_id,
            ticker=ticker,
            author="alice",
            title=f"${ticker}",
            text=f"post about ${ticker}",
            url=f"https://reddit.com/{ext_id}",
            created_at=created_at,
            raw_json={"id": ext_id, "score": 1},
        )
        db.add(rm)
        db.flush()
        ms = MentionScore(
            mention_id=rm.id,
            ticker=ticker,
            source_kind="social",
            label=label,
            polarity=polarity,
            confidence=0.9,
            model="bert",
            probabilities_json={"positive": 0.5, "neutral": 0.3, "negative": 0.2},
            base_label=label,
            base_polarity=polarity,
            base_confidence=0.9,
            base_model="bert",
            base_probabilities_json={"positive": 0.5, "neutral": 0.3, "negative": 0.2},
            escalated=False,
            topic="other",
            keywords_json={"matches": []},
            created_at=created_at,
        )
        db.add(ms)
        db.commit()
        return rm.id


def _as_of(dt: datetime, window: str) -> datetime:
    return floor_as_of(dt, window)


# ---------- flooring ----------


def test_floor_5m_to_minute() -> None:
    dt = datetime(2026, 4, 17, 12, 37, 42)
    assert floor_as_of(dt, "5m") == datetime(2026, 4, 17, 12, 37, 0)


def test_floor_24h_to_5min() -> None:
    dt = datetime(2026, 4, 17, 12, 37, 42)
    assert floor_as_of(dt, "24h") == datetime(2026, 4, 17, 12, 35, 0)


def test_floor_7d_to_hour() -> None:
    dt = datetime(2026, 4, 17, 12, 37, 42)
    assert floor_as_of(dt, "7d") == datetime(2026, 4, 17, 12, 0, 0)


# ---------- rollup math ----------


@pytest.fixture
def _as_of_1h() -> datetime:
    return datetime(2026, 4, 17, 12, 0, 0)


def test_rollup_computes_pct_split_and_avg_polarity(_as_of_1h: datetime) -> None:
    # 3 positive, 1 negative, 1 neutral within 1h window
    base = _as_of_1h - timedelta(minutes=30)
    _seed_mention(ext_id="p1", ticker="NVDA", label="positive", polarity=0.8, created_at=base)
    _seed_mention(ext_id="p2", ticker="NVDA", label="positive", polarity=0.6, created_at=base)
    _seed_mention(ext_id="p3", ticker="NVDA", label="positive", polarity=0.4, created_at=base)
    _seed_mention(ext_id="p4", ticker="NVDA", label="negative", polarity=-0.6, created_at=base)
    _seed_mention(ext_id="p5", ticker="NVDA", label="neutral", polarity=0.0, created_at=base)

    with database.SessionLocal() as db:
        result = rollup_window(db, "1h", as_of=_as_of_1h)

    assert result.tickers_rolled == 1
    assert result.inserted == 1

    with database.SessionLocal() as db:
        row = db.query(SentimentRollup).filter_by(ticker="NVDA", window="1h").one()
    assert row.mention_count == 5
    assert row.positive_pct == pytest.approx(0.6)
    assert row.negative_pct == pytest.approx(0.2)
    assert row.neutral_pct == pytest.approx(0.2)
    assert row.avg_polarity == pytest.approx((0.8 + 0.6 + 0.4 - 0.6 + 0.0) / 5)


def test_mentions_outside_window_excluded(_as_of_1h: datetime) -> None:
    inside = _as_of_1h - timedelta(minutes=30)
    outside = _as_of_1h - timedelta(hours=2)
    _seed_mention(ext_id="p_in", ticker="TSLA", label="positive", polarity=0.9, created_at=inside)
    _seed_mention(ext_id="p_out", ticker="TSLA", label="negative", polarity=-0.9, created_at=outside)

    with database.SessionLocal() as db:
        rollup_window(db, "1h", as_of=_as_of_1h)
        row = db.query(SentimentRollup).filter_by(ticker="TSLA", window="1h").one()
    assert row.mention_count == 1
    assert row.positive_pct == pytest.approx(1.0)


def test_velocity_is_current_minus_previous(_as_of_1h: datetime) -> None:
    # Snapshot at T-1h with avg_polarity=0.2
    earlier = _as_of_1h - timedelta(hours=1)
    with database.SessionLocal() as db:
        db.add(
            SentimentRollup(
                ticker="AAPL",
                window="1h",
                as_of=earlier,
                mention_count=10,
                positive_pct=0.5,
                negative_pct=0.2,
                neutral_pct=0.3,
                avg_polarity=0.2,
                net_polarity=2.0,
                velocity=0.0,
                source_mix_json={"reddit": 10},
                top_posts_json={"positive": [], "negative": []},
            )
        )
        db.commit()

    # Seed new mentions that will average 0.5
    base = _as_of_1h - timedelta(minutes=10)
    _seed_mention(ext_id="a1", ticker="AAPL", label="positive", polarity=0.7, created_at=base)
    _seed_mention(ext_id="a2", ticker="AAPL", label="positive", polarity=0.3, created_at=base)

    with database.SessionLocal() as db:
        rollup_window(db, "1h", as_of=_as_of_1h)
        row = (
            db.query(SentimentRollup)
            .filter_by(ticker="AAPL", window="1h", as_of=_as_of_1h)
            .one()
        )
    assert row.avg_polarity == pytest.approx(0.5)
    assert row.velocity == pytest.approx(0.5 - 0.2)


def test_rerun_at_same_as_of_updates_in_place(_as_of_1h: datetime) -> None:
    base = _as_of_1h - timedelta(minutes=30)
    _seed_mention(ext_id="p1", ticker="NVDA", label="positive", polarity=0.5, created_at=base)

    with database.SessionLocal() as db:
        first = rollup_window(db, "1h", as_of=_as_of_1h)
    with database.SessionLocal() as db:
        second = rollup_window(db, "1h", as_of=_as_of_1h)

    assert first.inserted == 1
    assert second.inserted == 0
    assert second.updated == 1

    with database.SessionLocal() as db:
        rows = db.query(SentimentRollup).filter_by(ticker="NVDA", window="1h").all()
    assert len(rows) == 1


def test_top_posts_include_most_extreme_polarities(_as_of_1h: datetime) -> None:
    base = _as_of_1h - timedelta(minutes=30)
    expected_pos: list[int] = []
    expected_neg: list[int] = []
    for i, pol in enumerate([0.95, 0.90, 0.85, 0.50, 0.10, -0.1, -0.5, -0.9]):
        label = "positive" if pol > 0.1 else ("negative" if pol < -0.1 else "neutral")
        mid = _seed_mention(
            ext_id=f"p{i}", ticker="META", label=label, polarity=pol, created_at=base
        )
        if pol in (0.95, 0.90, 0.85):
            expected_pos.append(mid)
        if pol in (-0.9, -0.5, -0.1):
            expected_neg.append(mid)

    with database.SessionLocal() as db:
        rollup_window(db, "1h", as_of=_as_of_1h)
        row = db.query(SentimentRollup).filter_by(ticker="META", window="1h").one()
    assert sorted(row.top_posts_json["positive"]) == sorted(expected_pos)
    assert sorted(row.top_posts_json["negative"]) == sorted(expected_neg)


def test_decay_snapshot_for_ticker_falling_out_of_window() -> None:
    """A ticker whose last mention predates the current window should still
    get one decay (mention_count=0) snapshot before it drops off the chart."""
    t_now = datetime(2026, 4, 17, 13, 30, 0)
    # Prior snapshot at T-30m had some activity
    prior_as_of = floor_as_of(t_now - timedelta(minutes=30), "1h")
    with database.SessionLocal() as db:
        db.add(
            SentimentRollup(
                ticker="BA",
                window="1h",
                as_of=prior_as_of,
                mention_count=5,
                positive_pct=0.4,
                negative_pct=0.2,
                neutral_pct=0.4,
                avg_polarity=0.3,
                net_polarity=1.5,
                velocity=0.0,
                source_mix_json={"reddit": 5},
                top_posts_json={"positive": [], "negative": []},
            )
        )
        db.commit()

    # No new mentions for BA. Run the rollup at T=13:30 → 1h window is
    # (12:30, 13:30]. Prior mentions (outside) don't count, but we expect
    # a decay row at floor(13:30, "1h") = 13:30:00.
    with database.SessionLocal() as db:
        rollup_window(db, "1h", as_of=t_now)
        latest = (
            db.query(SentimentRollup)
            .filter_by(ticker="BA", window="1h")
            .order_by(SentimentRollup.as_of.desc())
            .first()
        )
    assert latest is not None
    assert latest.mention_count == 0
    assert latest.avg_polarity == pytest.approx(0.0)


def test_rollup_all_processes_multiple_windows() -> None:
    base_time = datetime(2026, 4, 17, 12, 0, 0)
    _seed_mention(
        ext_id="p1",
        ticker="SPY",
        label="positive",
        polarity=0.5,
        created_at=base_time - timedelta(minutes=30),
    )
    with database.SessionLocal() as db:
        result = rollup_all(db, ["5m", "1h", "24h"], as_of=base_time)

    assert set(result.windows_processed) == {"5m", "1h", "24h"}
    # "1h" window picks up the mention; others either have it or not.
    with database.SessionLocal() as db:
        count = db.query(SentimentRollup).filter_by(ticker="SPY").count()
    assert count >= 1


def test_source_mix_grouped_by_raw_mention_source(_as_of_1h: datetime) -> None:
    base = _as_of_1h - timedelta(minutes=20)
    _seed_mention(ext_id="r1", ticker="GOOG", label="positive", polarity=0.7, created_at=base, source="reddit")
    _seed_mention(ext_id="r2", ticker="GOOG", label="neutral", polarity=0.0, created_at=base, source="reddit")

    with database.SessionLocal() as db:
        rollup_window(db, "1h", as_of=_as_of_1h)
        row = db.query(SentimentRollup).filter_by(ticker="GOOG", window="1h").one()
    assert row.source_mix_json == {"reddit": 2}
