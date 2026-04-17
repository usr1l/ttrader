"""Phase 4 public + dev sentiment routes (httpx.AsyncClient + ASGITransport)."""
from __future__ import annotations

from datetime import datetime, timedelta

import httpx
import pytest

from app import database
from app.models.db import MentionScore, RawMention, SentimentRollup


def _app():
    from app.main import app

    return app


async def _get(path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.get(path)


async def _post(path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.post(path)


# ---------- helpers ----------


def _seed(ticker: str, window: str, as_of: datetime, *, avg_polarity: float = 0.5) -> None:
    with database.SessionLocal() as db:
        db.add(
            SentimentRollup(
                ticker=ticker,
                window=window,
                as_of=as_of,
                mention_count=10,
                positive_pct=0.6,
                negative_pct=0.2,
                neutral_pct=0.2,
                avg_polarity=avg_polarity,
                net_polarity=avg_polarity * 10,
                velocity=0.1,
                source_mix_json={"reddit": 10},
                top_posts_json={"positive": [1, 2, 3], "negative": [4, 5, 6]},
            )
        )
        db.commit()


def _seed_mention_with_score(ticker: str = "NVDA") -> int:
    with database.SessionLocal() as db:
        rm = RawMention(
            source="reddit",
            external_id="p_route",
            ticker=ticker,
            author="alice",
            title=f"${ticker}",
            text=f"post about ${ticker}",
            url="https://reddit.com/p_route",
            created_at=datetime(2026, 4, 17, 12, 0, 0),
            raw_json={"id": "p_route", "score": 1},
        )
        db.add(rm)
        db.flush()
        ms = MentionScore(
            mention_id=rm.id,
            ticker=ticker,
            source_kind="social",
            label="positive",
            polarity=0.8,
            confidence=0.9,
            model="bert",
            probabilities_json={"positive": 0.9, "neutral": 0.05, "negative": 0.05},
            base_label="positive",
            base_polarity=0.8,
            base_confidence=0.9,
            base_model="bert",
            base_probabilities_json={"positive": 0.9, "neutral": 0.05, "negative": 0.05},
            escalated=False,
            topic="other",
            keywords_json={"matches": []},
            created_at=rm.created_at,
        )
        db.add(ms)
        db.commit()
        return rm.id


# ---------- GET /api/sentiment/{ticker} ----------


@pytest.mark.asyncio
async def test_get_sentiment_returns_all_windows_with_nulls_for_missing() -> None:
    now = datetime(2026, 4, 17, 12, 0, 0)
    _seed("NVDA", "1h", now, avg_polarity=0.5)

    resp = await _get("/api/sentiment/NVDA")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ticker"] == "NVDA"
    assert set(body["windows"].keys()) == {"5m", "1h", "24h", "7d"}
    assert body["windows"]["1h"]["avg_polarity"] == pytest.approx(0.5)
    assert body["windows"]["5m"] is None
    assert body["windows"]["24h"] is None
    assert body["windows"]["7d"] is None
    assert body["last_updated"] is not None


@pytest.mark.asyncio
async def test_get_sentiment_returns_shape_even_when_no_data() -> None:
    resp = await _get("/api/sentiment/UNKNOWN")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ticker"] == "UNKNOWN"
    assert body["last_updated"] is None
    assert all(body["windows"][w] is None for w in ("5m", "1h", "24h", "7d"))


@pytest.mark.asyncio
async def test_get_sentiment_uppercases_ticker() -> None:
    now = datetime(2026, 4, 17, 12, 0, 0)
    _seed("TSLA", "1h", now)
    resp = await _get("/api/sentiment/tsla")
    assert resp.status_code == 200
    assert resp.json()["ticker"] == "TSLA"


# ---------- GET /api/sentiment/{ticker}/mentions ----------


@pytest.mark.asyncio
async def test_get_mentions_joins_raw_and_score() -> None:
    _seed_mention_with_score("NVDA")
    resp = await _get("/api/sentiment/NVDA/mentions?limit=10")
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body, list)
    assert len(body) == 1
    row = body[0]
    assert row["ticker"] == "NVDA"
    assert row["label"] == "positive"
    assert row["polarity"] == pytest.approx(0.8)
    assert row["escalated"] is False


@pytest.mark.asyncio
async def test_get_mentions_filter_by_source() -> None:
    _seed_mention_with_score("META")
    resp = await _get("/api/sentiment/META/mentions?source=reddit")
    assert resp.status_code == 200
    assert len(resp.json()) == 1
    resp2 = await _get("/api/sentiment/META/mentions?source=twitter")
    assert resp2.status_code == 200
    assert resp2.json() == []


# ---------- GET /api/sentiment/{ticker}/velocity ----------


@pytest.mark.asyncio
async def test_get_velocity_returns_time_series_oldest_first() -> None:
    now = datetime(2026, 4, 17, 12, 0, 0)
    _seed("AAPL", "1h", now - timedelta(hours=2), avg_polarity=0.1)
    _seed("AAPL", "1h", now - timedelta(hours=1), avg_polarity=0.3)
    _seed("AAPL", "1h", now, avg_polarity=0.5)

    resp = await _get("/api/sentiment/AAPL/velocity?window=1h&limit=10")
    assert resp.status_code == 200
    body = resp.json()
    assert [p["avg_polarity"] for p in body] == pytest.approx([0.1, 0.3, 0.5])


@pytest.mark.asyncio
async def test_get_velocity_bad_window_400() -> None:
    resp = await _get("/api/sentiment/AAPL/velocity?window=banana")
    assert resp.status_code == 400


# ---------- dev POST routes ----------


@pytest.mark.asyncio
async def test_dev_post_pipeline_run_200_in_debug() -> None:
    resp = await _post("/api/sentiment/pipeline/run")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {"scored", "escalated", "budget_blocked", "errors", "fetched"}


@pytest.mark.asyncio
async def test_dev_post_rollup_run_200_in_debug() -> None:
    resp = await _post("/api/sentiment/rollup/run?window=5m")
    assert resp.status_code == 200
    body = resp.json()
    assert body["windows_processed"] == ["5m"]


@pytest.mark.asyncio
async def test_dev_post_pipeline_run_404_in_prod(monkeypatch) -> None:
    monkeypatch.setenv("DEBUG", "false")
    from app import config as cfg

    cfg.get_settings.cache_clear()
    resp = await _post("/api/sentiment/pipeline/run")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_dev_post_rollup_run_404_in_prod(monkeypatch) -> None:
    monkeypatch.setenv("DEBUG", "false")
    from app import config as cfg

    cfg.get_settings.cache_clear()
    resp = await _post("/api/sentiment/rollup/run")
    assert resp.status_code == 404
