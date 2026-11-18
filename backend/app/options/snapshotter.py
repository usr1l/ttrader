"""Nightly options-chain snapshot job.

For each watchlist ticker: pull every expiration from the data provider,
write per-contract rows into `options_history`, then run unusual-options
detection and persist hits into `unusual_options`.

Idempotent on re-run via the unique constraints on both tables
(`(ticker, snapshot_date, contract_symbol)` and `(ticker, as_of, contract_symbol)`).
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import and_, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.common.logging import get_logger
from app.common.time import utc_now
from app.config import get_settings
from app.data.factory import get_data_provider
from app.models.db import OptionsHistory, UnusualOption, Watchlist
from app.models.schemas import OptionContract, OptionsChain, Quote
from app.options.history_store import compute_iv_baseline
from app.options.unusual import detect

log = get_logger("options.snapshotter")


@dataclass
class TickerSnapshotResult:
    ticker: str
    contracts_written: int
    flagged_inserted: int
    error: str | None = None


@dataclass
class SnapshotRunResult:
    tickers_run: int = 0
    contracts_written: int = 0
    flagged_inserted: int = 0
    errors: int = 0
    per_ticker: list[TickerSnapshotResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tickers_run": self.tickers_run,
            "contracts_written": self.contracts_written,
            "flagged_inserted": self.flagged_inserted,
            "errors": self.errors,
            "per_ticker": [
                {
                    "ticker": t.ticker,
                    "contracts_written": t.contracts_written,
                    "flagged_inserted": t.flagged_inserted,
                    "error": t.error,
                }
                for t in self.per_ticker
            ],
        }


def _resolve_universe(db: Session) -> list[str]:
    """Return the ticker list to snapshot based on OPTIONS_SNAPSHOT_UNIVERSE."""
    s = get_settings()
    mode = (s.options_snapshot_universe or "watchlist").lower()
    if mode == "watchlist":
        rows = (
            db.query(Watchlist.ticker)
            .filter(Watchlist.active.is_(True))
            .order_by(Watchlist.ticker.asc())
            .all()
        )
        return [r[0] for r in rows]
    # Future: sp100, sp500, etc. Fall back to watchlist.
    rows = db.query(Watchlist.ticker).filter(Watchlist.active.is_(True)).all()
    return [r[0] for r in rows]


def _chain_to_rows(
    chain: OptionsChain, spot_price: float | None, snapshot_date: datetime
) -> list[dict[str, Any]]:
    """Flatten OptionsChain.calls + puts into OptionsHistory insert dicts."""
    rows: list[dict[str, Any]] = []
    for side, contracts in (("call", chain.calls), ("put", chain.puts)):
        for c in contracts:
            rows.append(
                {
                    "ticker": chain.ticker.upper(),
                    "snapshot_date": snapshot_date,
                    "contract_symbol": c.contract_symbol,
                    "expiration": chain.expiration,
                    "strike": float(c.strike),
                    "side": side,
                    "bid": c.bid,
                    "ask": c.ask,
                    "last_price": c.last_price,
                    "volume": c.volume,
                    "open_interest": c.open_interest,
                    "iv": c.implied_volatility,
                    "in_the_money": c.in_the_money,
                    "spot_price": spot_price,
                    "raw_json": {},
                }
            )
    return rows


def _persist_options_history(db: Session, rows: list[dict[str, Any]], *, commit: bool = True) -> int:
    """Insert contract rows into options_history, dupes silently skipped."""
    inserted = 0
    for r in rows:
        try:
            with db.begin_nested():
                db.add(OptionsHistory(**r))
                db.flush()
            inserted += 1
        except IntegrityError:
            continue
    if commit:
        db.commit()
    return inserted


def _avg_volume_lookup(db: Session, ticker: str, as_of: datetime, days: int = 30) -> dict[str, float]:
    """30-day average volume per contract_symbol for the large-print trigger."""
    cutoff = as_of - timedelta(days=days)
    rows = (
        db.query(
            OptionsHistory.contract_symbol,
            func.avg(OptionsHistory.volume).label("avg_vol"),
        )
        .filter(
            and_(
                OptionsHistory.ticker == ticker.upper(),
                OptionsHistory.snapshot_date >= cutoff,
                OptionsHistory.snapshot_date < as_of,
                OptionsHistory.volume.is_not(None),
                ~((OptionsHistory.legacy_counts.is_(True)) & (OptionsHistory.volume == 0)),
            )
        )
        .group_by(OptionsHistory.contract_symbol)
        .all()
    )
    return {r.contract_symbol: float(r.avg_vol) for r in rows}


def _persist_unusual_hits(
    db: Session,
    ticker: str,
    as_of: datetime,
    flagged_df: pd.DataFrame,
    *, commit: bool = True,
) -> int:
    if flagged_df.empty:
        return 0
    inserted = 0
    for _, r in flagged_df.iterrows():
        reasons = list(r.get("unusual_reasons") or [])
        try:
            with db.begin_nested():
                db.add(
                    UnusualOption(
                        ticker=ticker.upper(),
                        as_of=as_of,
                        contract_symbol=str(r["contract_symbol"]),
                        expiration=str(r.get("expiration", "")),
                        strike=float(r.get("strike", 0) or 0),
                        side=str(r.get("side", "")),
                        volume=int(r["volume"]) if pd.notna(r.get("volume")) else None,
                        open_interest=int(r["open_interest"]) if pd.notna(r.get("open_interest")) else None,
                        vol_oi_ratio=float(r["vol_oi_ratio"]) if pd.notna(r.get("vol_oi_ratio")) else None,
                        iv=float(r["iv"]) if pd.notna(r.get("iv")) else None,
                        iv_z=float(r["iv_z"]) if pd.notna(r.get("iv_z")) else None,
                        spot_price=float(r["spot_price"]) if pd.notna(r.get("spot_price")) else None,
                        unusual_reasons_json={"reasons": reasons},
                        score=float(r.get("score") or 0.0),
                        raw_json={},
                    )
                )
                db.flush()
            inserted += 1
        except IntegrityError:
            continue
    if commit:
        db.commit()
    return inserted


async def _snapshot_one_ticker(db: Session, ticker: str) -> TickerSnapshotResult:
    """Pull full chain (across expirations) for one ticker and persist."""
    provider = get_data_provider()
    snapshot_date = utc_now()

    try:
        quote: Quote = await provider.get_quote(ticker)
        spot = float(quote.price) if quote.price else None
    except Exception:
        spot = None

    try:
        expirations = await provider.get_option_expirations(ticker)
    except Exception as exc:
        return TickerSnapshotResult(
            ticker=ticker,
            contracts_written=0,
            flagged_inserted=0,
            error=f"get_expirations: {type(exc).__name__}: {str(exc)[:200]}",
        )

    rows: list[dict[str, Any]] = []
    incomplete: list[str] = []
    for exp in expirations:
        try:
            chain = await provider.get_options_chain(ticker, expiration=exp)
        except Exception as exc:
            incomplete.append(exp)
            log.warning(
                "snapshotter.chain.failed",
                ticker=ticker,
                expiration=exp,
                error=type(exc).__name__,
                message=str(exc)[:200],
            )
            continue
        if not chain.calls or not chain.puts:
            incomplete.append(exp)
        rows.extend(_chain_to_rows(chain, spot_price=spot, snapshot_date=snapshot_date))

    coverage_error = "incomplete expirations: " + ", ".join(incomplete) if incomplete else None
    if not rows:
        return TickerSnapshotResult(
            ticker=ticker,
            contracts_written=0,
            flagged_inserted=0,
            error=coverage_error or "no_contracts",
        )

    written = _persist_options_history(db, rows)

    # Detection — needs baseline + avg-vol lookups
    baseline = compute_iv_baseline(db, ticker, as_of=snapshot_date)
    avg_vol = _avg_volume_lookup(db, ticker, snapshot_date)
    df = pd.DataFrame(rows, dtype=object)
    result = detect(df, iv_baseline=baseline, avg_volume_by_contract=avg_vol, complete_chain=not incomplete)
    flagged_inserted = _persist_unusual_hits(db, ticker, snapshot_date, result.flagged)

    log.info(
        "snapshotter.ticker.done",
        ticker=ticker,
        contracts_written=written,
        contracts_seen=len(rows),
        flagged=flagged_inserted,
        reasons=result.reasons_counts,
        have_baseline=baseline.have_baseline,
    )

    return TickerSnapshotResult(
        ticker=ticker,
        contracts_written=written,
        flagged_inserted=flagged_inserted,
        error=coverage_error,
    )


async def run_nightly_snapshot(db: Session, *, tickers: list[str] | None = None) -> SnapshotRunResult:
    """Top-level entry point — snapshot the active universe."""
    universe = tickers if tickers is not None else _resolve_universe(db)
    result = SnapshotRunResult()
    for ticker in universe:
        per = await _snapshot_one_ticker(db, ticker)
        result.per_ticker.append(per)
        result.tickers_run += 1
        result.contracts_written += per.contracts_written
        result.flagged_inserted += per.flagged_inserted
        if per.error:
            result.errors += 1
    log.info(
        "snapshotter.run.done",
        tickers=result.tickers_run,
        contracts_written=result.contracts_written,
        flagged_inserted=result.flagged_inserted,
        errors=result.errors,
    )
    return result
