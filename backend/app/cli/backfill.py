"""Backfill historical data into the cache.

Pulls past candles (and optionally today's options chain) from the data
provider and persists them via the two-tier cache. Resumable via the
`data_cache_cursor` table — re-running skips ranges already cached.

Usage:
    python -m app.cli.backfill AAPL --years 1
    python -m app.cli.backfill TSLA --years 2 --options
    python -m app.cli.backfill AAPL MSFT NVDA --years 1

Notes:
    - Equity OHLCV uses the provider's `get_history(period, interval)`. With
      1y/1d we get ~252 rows per ticker (trivial).
    - Options is snapshot-only (single point in time) since yfinance cannot
      return historical chains. Pass `--options` and we'll take one snapshot
      today and drop it into options_history.
    - Re-running with the same `--years` is a no-op (unique constraints).
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timedelta, timezone

from app.common.logging import configure_logging, get_logger
from app.common.time import utc_now
from app.config import get_settings
from app.data.factory import get_data_provider
from app.data.history_cache import write_equity_ohlcv_hot
from app.database import SessionLocal
from app.models.db import DataCacheCursor

log = get_logger("cli.backfill")


def _period_for_years(years: int) -> str:
    """Map `--years` to the yfinance period string."""
    if years <= 1:
        return "1y"
    if years <= 2:
        return "2y"
    if years <= 5:
        return "5y"
    return "10y"


def _normalize_timestamp_for_cache(value):
    """Convert provider timestamps to naive UTC datetimes for SQLite storage."""
    if hasattr(value, "to_pydatetime"):
        value = value.to_pydatetime()
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _upsert_cursor(
    db,
    *,
    ticker: str,
    kind: str,
    earliest: datetime | None = None,
    latest: datetime | None = None,
    rows: int = 0,
    error: str | None = None,
) -> None:
    cur = (
        db.query(DataCacheCursor)
        .filter(DataCacheCursor.ticker == ticker, DataCacheCursor.kind == kind)
        .one_or_none()
    )
    if cur is None:
        cur = DataCacheCursor(ticker=ticker, kind=kind)
        db.add(cur)
    cur.last_run_at = utc_now()
    cur.rows_written = (cur.rows_written or 0) + rows
    if earliest is not None:
        cur.earliest_date = (
            earliest if cur.earliest_date is None else min(cur.earliest_date, earliest)
        )
    if latest is not None:
        cur.latest_date = (
            latest if cur.latest_date is None else max(cur.latest_date, latest)
        )
    if error:
        cur.last_error_at = utc_now()
        cur.last_error_message = error[:500]
    else:
        cur.last_error_at = None
        cur.last_error_message = None
    db.commit()


async def _backfill_equity(ticker: str, years: int) -> tuple[int, str | None]:
    provider = get_data_provider()
    period = _period_for_years(years)
    try:
        df = await provider.get_history(ticker=ticker, period=period, interval="1d")
    except Exception as exc:
        return 0, f"{type(exc).__name__}: {str(exc)[:200]}"

    if df is None or df.empty:
        return 0, "empty_history"

    ts_col = "Datetime" if "Datetime" in df.columns else "Date"
    candles: list[dict] = []
    for _, row in df.iterrows():
        ts = _normalize_timestamp_for_cache(row.get(ts_col))
        candles.append(
            {
                "timestamp": ts,
                "open": row.get("Open", 0.0),
                "high": row.get("High", 0.0),
                "low": row.get("Low", 0.0),
                "close": row.get("Close", 0.0),
                "volume": row.get("Volume", 0),
            }
        )
    with SessionLocal() as db:
        inserted = write_equity_ohlcv_hot(db, ticker, candles, timeframe="1d")
        earliest = min((c["timestamp"] for c in candles), default=None)
        latest = max((c["timestamp"] for c in candles), default=None)
        _upsert_cursor(
            db,
            ticker=ticker.upper(),
            kind="equity",
            earliest=earliest if isinstance(earliest, datetime) else None,
            latest=latest if isinstance(latest, datetime) else None,
            rows=inserted,
        )
    return inserted, None


async def _backfill_options_today(ticker: str) -> tuple[int, str | None]:
    """One options snapshot for today. yfinance doesn't expose historical chains."""
    from app.options.snapshotter import _snapshot_one_ticker

    with SessionLocal() as db:
        per = await _snapshot_one_ticker(db, ticker)
        if per.error:
            _upsert_cursor(
                db, ticker=ticker.upper(), kind="options",
                rows=per.contracts_written, error=per.error,
            )
            return per.contracts_written, per.error
        _upsert_cursor(
            db,
            ticker=ticker.upper(),
            kind="options",
            latest=utc_now(),
            rows=per.contracts_written,
        )
        return per.contracts_written, None


async def _run_one(ticker: str, years: int, include_options: bool) -> None:
    print(f"[{ticker}] equity backfill ({_period_for_years(years)})...")
    rows, err = await _backfill_equity(ticker, years)
    if err:
        print(f"[{ticker}] equity error: {err}")
    else:
        print(f"[{ticker}] equity inserted={rows}")

    if include_options:
        print(f"[{ticker}] options snapshot (today)...")
        rows, err = await _backfill_options_today(ticker)
        if err:
            print(f"[{ticker}] options error: {err}")
        else:
            print(f"[{ticker}] options inserted={rows}")


async def _run(tickers: list[str], years: int, include_options: bool) -> int:
    for t in tickers:
        try:
            await _run_one(t, years, include_options)
        except Exception as exc:
            log.warning("backfill.ticker.exception", ticker=t, error=str(exc))
            print(f"[{t}] FATAL: {exc}")
            return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    configure_logging(debug=get_settings().debug)
    parser = argparse.ArgumentParser(prog="app.cli.backfill")
    parser.add_argument("tickers", nargs="+", help="Tickers to backfill (e.g. AAPL TSLA)")
    parser.add_argument("--years", type=int, default=1, help="Years of equity history to pull")
    parser.add_argument(
        "--options", action="store_true", help="Also take one options snapshot for today"
    )
    args = parser.parse_args(argv)
    tickers = [t.upper() for t in args.tickers]
    return asyncio.run(_run(tickers, args.years, args.options))


if __name__ == "__main__":
    sys.exit(main())
