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


def test_corrupt_partition_aborts_before_cleanup(_cache_dir: Path):
    day = datetime(2024, 1, 5)
    path = history_cache._partition_path("equity_ohlcv", "TEST", 2024, 1)
    damaged = b"recoverable evidence"
    path.write_bytes(damaged)
    with database.SessionLocal() as db:
        history_cache.write_equity_ohlcv_hot(db, "TEST", [_candle(day)])
        with pytest.raises(history_cache.pa.ArrowInvalid):
            history_cache.compact_equity_ohlcv(db, cutoff=day + timedelta(days=1))
        assert db.query(PriceHistory).count() == 1
    assert path.read_bytes() == damaged


def test_bad_staged_output_does_not_replace_original(_cache_dir: Path, monkeypatch):
    day = datetime(2024, 1, 5)
    path = history_cache._partition_path("equity_ohlcv", "TEST", 2024, 1)
    frame = pd.DataFrame([dict(_candle(day), ticker="TEST", timeframe="1d")])
    history_cache._write_partition(path, frame)
    original = path.read_bytes()
    write = history_cache.pq.write_table

    # A readable file with the wrong data must also fail verification.
    monkeypatch.setattr(history_cache.pq, "write_table",
                        lambda table, where, **kw: write(table.slice(0, 0), where, **kw))
    with pytest.raises(ValueError, match="verification"):
        history_cache._write_partition(path, frame)
    assert path.read_bytes() == original


def test_compaction_retries_after_publication_without_duplicate_rows(_cache_dir, monkeypatch):
    day = datetime(2024, 1, 5)
    cutoff = day + timedelta(days=1)
    publish = history_cache._publish_partition

    def interrupted(path, frame):
        publish(path, frame)
        raise RuntimeError("power interrupted after publication")

    with database.SessionLocal() as db:
        history_cache.write_equity_ohlcv_hot(db, "TEST", [_candle(day)])
        with monkeypatch.context() as m:
            m.setattr(history_cache, "_publish_partition", interrupted)
            with pytest.raises(RuntimeError, match="interrupted"):
                history_cache.compact_equity_ohlcv(db, cutoff=cutoff)
    with database.SessionLocal() as db:
        before = history_cache.read_equity_ohlcv(db, "TEST", day, cutoff)
        assert (before.rows_hot, before.rows_cold, len(before.df)) == (1, 1, 1)
        assert history_cache.compact_equity_ohlcv(db, cutoff=cutoff).rows_moved == 1
        after = history_cache.read_equity_ohlcv(db, "TEST", day, cutoff)
        assert (after.rows_hot, after.rows_cold, len(after.df)) == (0, 1, 1)


def test_compaction_leaves_changed_and_new_rows_hot(_cache_dir, monkeypatch):
    day = datetime(2024, 1, 5)
    tomorrow = day + timedelta(days=1)
    cutoff = tomorrow + timedelta(days=1)
    publish = history_cache._publish_partition

    def writer_race(path, frame):
        publish(path, frame)
        with database.SessionLocal() as writer:
            writer.query(PriceHistory).one().close = 100.5
            history_cache.write_equity_ohlcv_hot(writer, "TEST", [_candle(tomorrow)])

    with database.SessionLocal() as db:
        history_cache.write_equity_ohlcv_hot(db, "TEST", [_candle(day)])
        with monkeypatch.context() as m:
            m.setattr(history_cache, "_publish_partition", writer_race)
            assert history_cache.compact_equity_ohlcv(db, cutoff=cutoff).rows_moved == 0
        after_race = history_cache.read_equity_ohlcv(db, "TEST", day, cutoff)
        assert (after_race.rows_hot, after_race.rows_cold) == (2, 1)
        assert list(after_race.df.close) == [100.5, 100.0]
        assert history_cache.compact_equity_ohlcv(db, cutoff=cutoff).rows_moved == 2
        final = history_cache.read_equity_ohlcv(db, "TEST", day, cutoff)
        assert list(final.df.close) == [100.5, 100.0]


def test_conflicting_partition_writers_preserve_both_batches(_cache_dir):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    path = history_cache._partition_path("equity_ohlcv", "TEST", 2024, 1)
    simultaneous = Barrier(2)

    def append(day):
        frame = pd.DataFrame([dict(_candle(datetime(2024, 1, day)), timeframe="1d")])
        simultaneous.wait(timeout=10)
        history_cache._write_partition(path, frame)

    with ThreadPoolExecutor(2) as workers:
        list(workers.map(append, [3, 4]))
    archived = history_cache.pq.read_table(path)
    assert sorted(ts.day for ts in archived["timestamp"].to_pylist()) == [3, 4]
