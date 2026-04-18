"""Two-tier historical data cache.

Hot layer:  SQLite (the app's primary DB), last `HISTORY_HOT_RETENTION_DAYS`.
Cold layer: Parquet files at `{HISTORY_DATA_DIR}/{kind}/{ticker}/{YYYY-MM}.parquet`.

Cache-aside reads: SQLite → Parquet → optionally provider fallthrough (callers
pass a loader). Writes go to SQLite; the nightly compaction job moves rows
older than the retention cutoff out to Parquet and drops them from SQLite.

`kind` distinguishes data types so they cohabit cleanly:
  - "equity_ohlcv" → PriceHistory rows
  - "options_chain" → OptionsHistory rows

Callers should NEVER read Parquet directly — the cache keeps the access
pattern consistent across layers.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy import and_, delete, func
from sqlalchemy.orm import Session

from app.common.logging import get_logger
from app.common.time import utc_now
from app.config import get_settings
from app.models.db import OptionsHistory, PriceHistory

log = get_logger("data.history_cache")

CacheKind = Literal["equity_ohlcv", "options_chain"]


def _cache_root() -> Path:
    settings = get_settings()
    root = Path(settings.history_data_path)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _partition_path(kind: CacheKind, ticker: str, year: int, month: int) -> Path:
    root = _cache_root() / kind / ticker.upper()
    root.mkdir(parents=True, exist_ok=True)
    return root / f"{year:04d}-{month:02d}.parquet"


def _partitions_for_range(
    kind: CacheKind, ticker: str, start: datetime, end: datetime
) -> list[Path]:
    paths: list[Path] = []
    cursor = datetime(start.year, start.month, 1)
    limit = datetime(end.year, end.month, 1)
    while cursor <= limit:
        p = _partition_path(kind, ticker, cursor.year, cursor.month)
        if p.exists():
            paths.append(p)
        if cursor.month == 12:
            cursor = cursor.replace(year=cursor.year + 1, month=1)
        else:
            cursor = cursor.replace(month=cursor.month + 1)
    return paths


@dataclass
class CacheReadResult:
    df: pd.DataFrame
    rows_hot: int
    rows_cold: int


def read_equity_ohlcv(
    db: Session,
    ticker: str,
    start: datetime,
    end: datetime,
    timeframe: str = "1d",
) -> CacheReadResult:
    """Read OHLCV candles across hot + cold layers, deduped, sorted oldest→newest."""
    ticker_u = ticker.upper()

    rows = (
        db.query(PriceHistory)
        .filter(
            and_(
                PriceHistory.ticker == ticker_u,
                PriceHistory.timeframe == timeframe,
                PriceHistory.timestamp >= start,
                PriceHistory.timestamp <= end,
            )
        )
        .order_by(PriceHistory.timestamp.asc())
        .all()
    )
    hot_df = pd.DataFrame(
        [
            {
                "timestamp": r.timestamp,
                "open": r.open,
                "high": r.high,
                "low": r.low,
                "close": r.close,
                "volume": r.volume,
                "timeframe": r.timeframe,
            }
            for r in rows
        ]
    )

    cold_frames: list[pd.DataFrame] = []
    for path in _partitions_for_range("equity_ohlcv", ticker_u, start, end):
        try:
            df = pq.read_table(path).to_pandas()
            if df.empty:
                continue
            df = df[df["timeframe"] == timeframe]
            df = df[(df["timestamp"] >= start) & (df["timestamp"] <= end)]
            if not df.empty:
                cold_frames.append(df)
        except Exception as exc:
            log.warning("cache.parquet_read_failed", path=str(path), error=str(exc))

    cold_df = pd.concat(cold_frames, ignore_index=True) if cold_frames else pd.DataFrame()

    frames = [f for f in (cold_df, hot_df) if not f.empty]
    combined = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if not combined.empty:
        combined = combined.drop_duplicates(subset=["timestamp", "timeframe"], keep="last")
        combined = combined.sort_values("timestamp").reset_index(drop=True)

    return CacheReadResult(
        df=combined,
        rows_hot=len(hot_df),
        rows_cold=len(cold_df) if not cold_df.empty else 0,
    )


def write_equity_ohlcv_hot(
    db: Session, ticker: str, candles: list[dict], timeframe: str = "1d"
) -> int:
    """Upsert OHLCV rows into SQLite. Dupes silently skipped via unique constraint."""
    from sqlalchemy.exc import IntegrityError

    ticker_u = ticker.upper()
    inserted = 0
    for c in candles:
        ts = c["timestamp"]
        if isinstance(ts, str):
            ts = datetime.fromisoformat(ts.replace("Z", "+00:00")).replace(tzinfo=None)
        elif hasattr(ts, "to_pydatetime"):
            ts = ts.to_pydatetime().replace(tzinfo=None)
        row = PriceHistory(
            ticker=ticker_u,
            timestamp=ts,
            open=float(c["open"]),
            high=float(c["high"]),
            low=float(c["low"]),
            close=float(c["close"]),
            volume=int(c["volume"]),
            timeframe=timeframe,
        )
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            inserted += 1
        except IntegrityError:
            continue
    db.commit()
    return inserted


def read_options_history(
    db: Session,
    ticker: str,
    start: datetime,
    end: datetime,
) -> CacheReadResult:
    """Read per-contract daily snapshots across hot + cold layers."""
    ticker_u = ticker.upper()

    rows = (
        db.query(OptionsHistory)
        .filter(
            and_(
                OptionsHistory.ticker == ticker_u,
                OptionsHistory.snapshot_date >= start,
                OptionsHistory.snapshot_date <= end,
            )
        )
        .order_by(OptionsHistory.snapshot_date.asc())
        .all()
    )
    hot_df = pd.DataFrame(
        [
            {
                "ticker": r.ticker,
                "snapshot_date": r.snapshot_date,
                "contract_symbol": r.contract_symbol,
                "expiration": r.expiration,
                "strike": r.strike,
                "side": r.side,
                "bid": r.bid,
                "ask": r.ask,
                "last_price": r.last_price,
                "volume": r.volume,
                "open_interest": r.open_interest,
                "iv": r.iv,
                "in_the_money": r.in_the_money,
                "spot_price": r.spot_price,
            }
            for r in rows
        ]
    )

    cold_frames: list[pd.DataFrame] = []
    for path in _partitions_for_range("options_chain", ticker_u, start, end):
        try:
            df = pq.read_table(path).to_pandas()
            if df.empty:
                continue
            df = df[(df["snapshot_date"] >= start) & (df["snapshot_date"] <= end)]
            if not df.empty:
                cold_frames.append(df)
        except Exception as exc:
            log.warning("cache.parquet_read_failed", path=str(path), error=str(exc))

    cold_df = pd.concat(cold_frames, ignore_index=True) if cold_frames else pd.DataFrame()

    frames = [f for f in (cold_df, hot_df) if not f.empty]
    combined = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if not combined.empty:
        combined = combined.drop_duplicates(
            subset=["snapshot_date", "contract_symbol"], keep="last"
        )
        combined = combined.sort_values(["snapshot_date", "contract_symbol"]).reset_index(drop=True)

    return CacheReadResult(
        df=combined,
        rows_hot=len(hot_df),
        rows_cold=len(cold_df) if not cold_df.empty else 0,
    )


@dataclass
class CompactionResult:
    kind: CacheKind
    partitions_written: int
    rows_moved: int


def _write_partition(path: Path, df: pd.DataFrame) -> None:
    """Append to an existing partition or create a new one, deduped."""
    if path.exists():
        try:
            existing = pq.read_table(path).to_pandas()
            df = pd.concat([existing, df], ignore_index=True)
        except Exception as exc:
            log.warning("cache.compaction.read_old_failed", path=str(path), error=str(exc))
    if "contract_symbol" in df.columns and "snapshot_date" in df.columns:
        df = df.drop_duplicates(subset=["snapshot_date", "contract_symbol"], keep="last")
    elif "timestamp" in df.columns and "timeframe" in df.columns:
        df = df.drop_duplicates(subset=["timestamp", "timeframe"], keep="last")
    table = pa.Table.from_pandas(df, preserve_index=False)
    tmp = path.with_suffix(".parquet.tmp")
    pq.write_table(table, tmp, compression="snappy")
    os.replace(tmp, path)


def compact_equity_ohlcv(db: Session, *, cutoff: datetime | None = None) -> CompactionResult:
    settings = get_settings()
    cutoff = cutoff or (utc_now() - timedelta(days=settings.history_hot_retention_days))

    rows = (
        db.query(PriceHistory)
        .filter(PriceHistory.timestamp < cutoff)
        .order_by(PriceHistory.ticker.asc(), PriceHistory.timestamp.asc())
        .all()
    )
    if not rows:
        return CompactionResult(kind="equity_ohlcv", partitions_written=0, rows_moved=0)

    by_partition: dict[tuple[str, int, int], list[PriceHistory]] = {}
    for r in rows:
        key = (r.ticker.upper(), r.timestamp.year, r.timestamp.month)
        by_partition.setdefault(key, []).append(r)

    partitions_written = 0
    rows_moved = 0
    for (ticker, year, month), group in by_partition.items():
        df = pd.DataFrame(
            [
                {
                    "ticker": r.ticker,
                    "timestamp": r.timestamp,
                    "open": r.open,
                    "high": r.high,
                    "low": r.low,
                    "close": r.close,
                    "volume": r.volume,
                    "timeframe": r.timeframe,
                }
                for r in group
            ]
        )
        _write_partition(_partition_path("equity_ohlcv", ticker, year, month), df)
        partitions_written += 1
        rows_moved += len(group)

    db.execute(delete(PriceHistory).where(PriceHistory.timestamp < cutoff))
    db.commit()

    log.info(
        "cache.compaction.equity.done",
        partitions_written=partitions_written,
        rows_moved=rows_moved,
        cutoff=cutoff.isoformat(),
    )
    return CompactionResult("equity_ohlcv", partitions_written, rows_moved)


def compact_options_history(db: Session, *, cutoff: datetime | None = None) -> CompactionResult:
    settings = get_settings()
    cutoff = cutoff or (utc_now() - timedelta(days=settings.history_hot_retention_days))

    rows = (
        db.query(OptionsHistory)
        .filter(OptionsHistory.snapshot_date < cutoff)
        .order_by(OptionsHistory.ticker.asc(), OptionsHistory.snapshot_date.asc())
        .all()
    )
    if not rows:
        return CompactionResult(kind="options_chain", partitions_written=0, rows_moved=0)

    by_partition: dict[tuple[str, int, int], list[OptionsHistory]] = {}
    for r in rows:
        key = (r.ticker.upper(), r.snapshot_date.year, r.snapshot_date.month)
        by_partition.setdefault(key, []).append(r)

    partitions_written = 0
    rows_moved = 0
    for (ticker, year, month), group in by_partition.items():
        df = pd.DataFrame(
            [
                {
                    "ticker": r.ticker,
                    "snapshot_date": r.snapshot_date,
                    "contract_symbol": r.contract_symbol,
                    "expiration": r.expiration,
                    "strike": r.strike,
                    "side": r.side,
                    "bid": r.bid,
                    "ask": r.ask,
                    "last_price": r.last_price,
                    "volume": r.volume,
                    "open_interest": r.open_interest,
                    "iv": r.iv,
                    "in_the_money": r.in_the_money,
                    "spot_price": r.spot_price,
                }
                for r in group
            ]
        )
        _write_partition(_partition_path("options_chain", ticker, year, month), df)
        partitions_written += 1
        rows_moved += len(group)

    db.execute(delete(OptionsHistory).where(OptionsHistory.snapshot_date < cutoff))
    db.commit()

    log.info(
        "cache.compaction.options.done",
        partitions_written=partitions_written,
        rows_moved=rows_moved,
        cutoff=cutoff.isoformat(),
    )
    return CompactionResult("options_chain", partitions_written, rows_moved)


def compact_all(db: Session, *, cutoff: datetime | None = None) -> list[CompactionResult]:
    return [
        compact_equity_ohlcv(db, cutoff=cutoff),
        compact_options_history(db, cutoff=cutoff),
    ]


def hot_row_counts(db: Session) -> dict[str, int]:
    return {
        "equity_ohlcv": db.query(func.count(PriceHistory.id)).scalar() or 0,
        "options_chain": db.query(func.count(OptionsHistory.id)).scalar() or 0,
    }
