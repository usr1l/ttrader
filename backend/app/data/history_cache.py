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
from functools import lru_cache
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from filelock import FileLock
from sqlalchemy import String, and_, bindparam, cast, delete, extract, func, select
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
    hot_df = pa.Table.from_pylist(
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
                "legacy_counts": r.legacy_counts,
                "iv": r.iv,
                "in_the_money": r.in_the_money,
                "spot_price": r.spot_price,
            }
            for r in rows
        ]
    ).to_pandas(types_mapper=pd.ArrowDtype)

    cold_frames: list[pd.DataFrame] = []
    for path in _partitions_for_range("options_chain", ticker_u, start, end):
        try:
            df = pq.read_table(path).to_pandas(types_mapper=pd.ArrowDtype)
            if df.empty:
                continue
            if "legacy_counts" not in df:
                df["legacy_counts"] = True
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


def _publish_partition(path: Path, incoming: pd.DataFrame) -> None:
    """Publish a verified merge while the caller holds the partition lock."""
    keys = (["snapshot_date", "contract_symbol"] if "contract_symbol" in incoming
            else ["timestamp", "timeframe"])
    frames = []
    if path.exists():
        # Propagate read failures. A damaged archive may contain the only copy.
        previous = pq.read_table(path).to_pandas(types_mapper=pd.ArrowDtype)
        if previous[keys].isna().any().any() or previous.duplicated(keys).any():
            raise ValueError(f"Invalid historical keys in {path}")
        if "contract_symbol" in incoming and "legacy_counts" not in previous:
            previous["legacy_counts"] = True
        frames.append(previous)
    if incoming[keys].isna().any().any() or incoming.duplicated(keys).any():
        raise ValueError(f"Invalid incoming keys for {path}")
    frames.append(incoming)
    merged = pd.concat(frames, ignore_index=True).drop_duplicates(keys, keep="last")
    expected = pa.Table.from_pandas(merged, preserve_index=False)
    with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as stage:
        temporary = Path(stage.name)
    try:
        pq.write_table(expected, temporary, compression="snappy")
        if not pq.read_table(temporary).equals(expected):
            raise ValueError(f"Staged archive failed verification for {path}")
        with temporary.open("rb") as staged_file:
            os.fsync(staged_file.fileno())
        os.replace(temporary, path)
        if os.name == "posix":
            directory = os.open(path.parent, os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def _write_partition(path: Path, df: pd.DataFrame) -> None:
    """Merge with the current file under the same lock used by compaction."""
    with FileLock(str(path) + ".lock"):
        _publish_partition(path, df)


def _compact(db: Session, kind: CacheKind, *, cutoff: datetime | None) -> CompactionResult:
    cutoff = cutoff or (utc_now() - timedelta(days=get_settings().history_hot_retention_days))
    if kind == "equity_ohlcv":
        table = PriceHistory.__table__
        timestamp = table.c.timestamp
    else:
        table = OptionsHistory.__table__
        timestamp = table.c.snapshot_date
    partitions = db.execute(
        select(table.c.ticker, extract("year", timestamp), extract("month", timestamp))
        .where(timestamp < cutoff).distinct()
    ).all()
    db.commit()

    # Keep JSON's original representation both in the archive and in comparison
    # with the hot row. Re-encoding decoded JSON can change whitespace or keys.
    columns = [cast(c, String).label(c.name) if c.name == "raw_json" else c for c in table.c]
    remove_exact = delete(table).where(*[
        c.is_not_distinct_from(bindparam("saved_" + c.name, type_=c.type)) for c in columns
    ])
    written = moved = 0
    for ticker, year, month in partitions:
        first = datetime(year, month, 1)
        following = first.replace(year=year + 1, month=1) if month == 12 else first.replace(month=month + 1)
        path = _partition_path(kind, ticker, year, month)
        with FileLock(str(path) + ".lock"):
            # A previous compactor may have moved or replaced these rows while we waited.
            rows = db.execute(select(*columns).where(
                table.c.ticker == ticker, timestamp >= first, timestamp < min(following, cutoff)
            )).mappings().all()
            db.commit()
            if not rows:
                continue
            # Construct directly from typed rows. Pandas float inference on a
            # nullable integer column can round large counts before publication.
            archive = {c.name: [r[c.name] for r in rows] for c in columns if c.name != "id"}
            frame = pa.table(archive).to_pandas(types_mapper=pd.ArrowDtype)
            _publish_partition(path, frame)
            try:
                result = db.execute(remove_exact, [
                    {"saved_" + name: value for name, value in r.items()} for r in rows
                ])
                db.commit()
            except Exception:
                db.rollback()
                raise
            written += 1
            moved += result.rowcount
    log.info("cache.compaction.done", kind=kind, partitions_written=written,
             rows_moved=moved, cutoff=cutoff.isoformat())
    return CompactionResult(kind, written, moved)


def compact_equity_ohlcv(db: Session, *, cutoff: datetime | None = None) -> CompactionResult:
    return _compact(db, "equity_ohlcv", cutoff=cutoff)


def compact_options_history(db: Session, *, cutoff: datetime | None = None) -> CompactionResult:
    return _compact(db, "options_chain", cutoff=cutoff)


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


def _date_counts(db: Session, model, column, ticker: str, start, end, timeframe=None):
    day = func.date(column)
    query = select(day.label("day"), func.count(model.id)).where(model.ticker == ticker)
    if timeframe:
        query = query.where(model.timeframe == timeframe)
    if start:
        query = query.where(day >= start.isoformat())
    if end:
        query = query.where(day <= end.isoformat())
    return {d: count for d, count in db.execute(query.group_by(day))}


@lru_cache(maxsize=2048)
def _partition_days(path: str, inode: int, size: int, modified_ns: int, kind: str) -> tuple:
    """Cache day/interval counts, invalidated when compaction replaces the file."""
    import pyarrow.compute as pc
    column = "timestamp" if kind == "equity_ohlcv" else "snapshot_date"
    columns = [column, "timeframe"] if kind == "equity_ohlcv" else [column]
    projected = pq.ParquetFile(path).read(columns=columns)
    days = pc.strftime(projected[column], format="%Y-%m-%d")
    groups = {"day": days}
    if kind == "equity_ohlcv":
        groups["interval"] = projected["timeframe"]
    table = pa.table(groups)
    result = table.group_by(list(groups)).aggregate([(next(iter(groups)), "count")])
    return tuple((r["day"], r.get("interval", ""), r["day_count"]) for r in result.to_pylist())


def cache_coverage(db: Session, ticker: str, dataset: str | None, interval: str | None, start, end) -> list[dict]:
    """Inventory stored price/chain rows without treating them as point-in-time evidence.

    Hot and cold counts stay separate: a crash after publishing a partition
    can temporarily leave the same rows in both layers.
    """
    result = []
    kinds = (("daily_prices", "1d", "equity_ohlcv"), ("minute_prices", "1m", "equity_ohlcv"),
             ("minute_prices", "5m", "equity_ohlcv"), ("options", "", "options_chain"))
    for label, frequency, kind in kinds:
        if dataset and label != dataset or interval and frequency != interval:
            continue
        model, column = ((PriceHistory, PriceHistory.timestamp) if kind == "equity_ohlcv"
                         else (OptionsHistory, OptionsHistory.snapshot_date))
        hot = _date_counts(db, model, column, ticker, start, end, frequency)
        cold = {}
        unreadable = []
        directory = Path(get_settings().history_data_path) / kind / ticker
        for path in sorted(directory.glob("????-??.parquet")):
            month = path.stem
            if start and month < start.isoformat()[:7] or end and month > end.isoformat()[:7]:
                continue
            try:
                stat = path.stat()
                rows = _partition_days(str(path), stat.st_ino, stat.st_size, stat.st_mtime_ns, kind)
            except (OSError, ValueError, pa.ArrowException, KeyError):
                unreadable.append(month)
                continue
            for day, frame, count in rows:
                if frame != frequency or start and day < start.isoformat() or end and day > end.isoformat():
                    continue
                cold[day] = cold.get(day, 0) + count
        if not hot and not cold and not unreadable:
            continue
        days = hot.keys() | cold.keys()
        result.append(dict(dataset=label, interval=frequency, first=min(days, default=None),
                           last=max(days, default=None), sqlite_rows=sum(hot.values()),
                           parquet_rows=sum(cold.values()), recorded_days=len(days),
                           unreadable_partitions=unreadable))
    return result
