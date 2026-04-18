"""DataCache: SQLite hot + Parquet cold round-trip."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from app import database
from app.data import history_cache
from app.models.db import PriceHistory


@pytest.fixture
def _cache_dir(monkeypatch, tmp_path):
    """Point HISTORY_DATA_DIR at a tmp_path so tests don't touch ~/.ttrader."""
    monkeypatch.setenv("HISTORY_DATA_DIR", str(tmp_path / "history"))
    from app import config as cfg

    cfg.get_settings.cache_clear()
    return tmp_path / "history"


def _candle(day: datetime, price: float = 100.0) -> dict:
    return {
        "timestamp": day,
        "open": price,
        "high": price + 1,
        "low": price - 1,
        "close": price,
        "volume": 1_000_000,
    }


def test_write_and_read_equity_hot(_cache_dir) -> None:
    candles = [_candle(datetime(2026, 4, 1) + timedelta(days=i)) for i in range(5)]
    with database.SessionLocal() as db:
        inserted = history_cache.write_equity_ohlcv_hot(db, "AAPL", candles)
    assert inserted == 5

    with database.SessionLocal() as db:
        result = history_cache.read_equity_ohlcv(
            db, "AAPL", datetime(2026, 4, 1), datetime(2026, 4, 5)
        )
    assert result.rows_hot == 5
    assert result.rows_cold == 0
    assert len(result.df) == 5
    assert list(result.df["close"]) == [100.0] * 5


def test_write_dupes_are_silently_skipped(_cache_dir) -> None:
    candles = [_candle(datetime(2026, 4, 1))]
    with database.SessionLocal() as db:
        first = history_cache.write_equity_ohlcv_hot(db, "AAPL", candles)
        second = history_cache.write_equity_ohlcv_hot(db, "AAPL", candles)
    assert first == 1
    assert second == 0


def test_compaction_moves_old_rows_to_parquet(_cache_dir: Path) -> None:
    now = datetime(2026, 4, 17)
    # Old (>30d back) + recent (within 30d)
    old = [_candle(now - timedelta(days=d)) for d in (60, 45)]
    recent = [_candle(now - timedelta(days=d)) for d in (5, 1)]
    with database.SessionLocal() as db:
        history_cache.write_equity_ohlcv_hot(db, "AAPL", old + recent)

    with database.SessionLocal() as db:
        result = history_cache.compact_equity_ohlcv(db, cutoff=now - timedelta(days=30))

    assert result.rows_moved == 2
    assert result.partitions_written >= 1

    # Hot now only has 2 rows
    with database.SessionLocal() as db:
        after_hot = db.query(PriceHistory).count()
    assert after_hot == 2

    # Parquet partitions exist under the tmp cache dir
    aapl_dir = _cache_dir / "equity_ohlcv" / "AAPL"
    assert aapl_dir.exists()
    partitions = list(aapl_dir.glob("*.parquet"))
    assert len(partitions) >= 1


def test_read_combines_hot_and_cold(_cache_dir: Path) -> None:
    now = datetime(2026, 4, 17)
    with database.SessionLocal() as db:
        history_cache.write_equity_ohlcv_hot(
            db,
            "MSFT",
            [_candle(now - timedelta(days=d)) for d in (60, 45, 5)],
        )
        history_cache.compact_equity_ohlcv(db, cutoff=now - timedelta(days=30))

    # After compaction: 1 row hot, 2 rows cold
    with database.SessionLocal() as db:
        result = history_cache.read_equity_ohlcv(
            db, "MSFT", now - timedelta(days=90), now
        )
    assert result.rows_hot == 1
    assert result.rows_cold == 2
    assert len(result.df) == 3  # deduped / ordered


def test_hot_row_counts(_cache_dir) -> None:
    with database.SessionLocal() as db:
        counts = history_cache.hot_row_counts(db)
    assert set(counts.keys()) == {"equity_ohlcv", "options_chain"}
