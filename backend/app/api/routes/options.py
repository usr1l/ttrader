"""Options routes: live chain + Phase 5a unusual + history."""
from __future__ import annotations

from datetime import datetime, timedelta
from json import JSONDecodeError
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import and_, desc, func

from app import database
from app.common.time import utc_now
from app.config import get_settings
from app.data.factory import get_data_provider
from app.market_structure.parsers import symbol
from app.options.counts import count_fields
from app.options.activity import OptionsActivity, options_activity
from app.data.history_cache import read_options_history
from app.models.db import UnusualOption
from app.models.schemas import OptionsChain
from app.training.polygon import polygon_status

router = APIRouter()

TickerSymbol = Annotated[str, Field(min_length=1, max_length=16, strict=True)]


class BackfillRunRequest(BaseModel):
    tickers: list[TickerSymbol] = Field(min_length=1, max_length=100)
    years: int = Field(default=1, ge=1, le=10, strict=True)
    options: bool = Field(default=False, strict=True)

    @field_validator("tickers")
    @classmethod
    def normalize_tickers(cls, value: list[str]) -> list[str]:
        tickers: list[str] = []
        for raw in value:
            ticker = raw.strip().upper()
            if not ticker:
                raise ValueError("tickers must contain non-empty strings")
            tickers.append(ticker)
        return tickers


def _require_debug() -> None:
    if not get_settings().debug:
        raise HTTPException(status_code=404)


def _validation_detail(exc: ValidationError) -> list[dict[str, str]]:
    return [
        {
            "field": ".".join(str(part) for part in err["loc"]),
            "message": str(err["msg"]),
        }
        for err in exc.errors()
    ]


async def _read_backfill_request(request: Request) -> BackfillRunRequest:
    try:
        raw = await request.json()
    except JSONDecodeError:
        raise HTTPException(status_code=400, detail="invalid JSON body")

    try:
        return BackfillRunRequest.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=_validation_detail(exc))


# ---------- Live chain passthroughs (unchanged from earlier phases) ----------


@router.get("/{ticker}/activity", response_model=OptionsActivity)
async def get_activity(ticker: str, expiration: str | None = None) -> OptionsActivity:
    try:
        ticker = symbol(ticker)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        return await options_activity(ticker, expiration)
    except Exception as exc:
        raise HTTPException(502, "Options snapshot is unavailable from the data provider") from exc


@router.get("/{ticker}/expirations", response_model=list[str])
async def get_option_expirations(ticker: str) -> list[str]:
    provider = get_data_provider()
    return await provider.get_option_expirations(ticker)


@router.get("/{ticker}/chain", response_model=OptionsChain)
async def get_options_chain(
    ticker: str, expiration: str | None = Query(default=None)
) -> OptionsChain:
    provider = get_data_provider()
    return await provider.get_options_chain(ticker, expiration=expiration)


# ---------- Phase 5a — Unusual options ----------


def _unusual_row_to_dict(row: UnusualOption) -> dict[str, Any]:
    reasons = []
    if isinstance(row.unusual_reasons_json, dict):
        reasons = list(row.unusual_reasons_json.get("reasons", []))
    counts = count_fields(row.volume, row.open_interest, row.legacy_counts)
    return {
        "ticker": row.ticker,
        "as_of": row.as_of.isoformat(),
        "contract_symbol": row.contract_symbol,
        "expiration": row.expiration,
        "strike": row.strike,
        "side": row.side,
        **counts,
        "vol_oi_ratio": row.vol_oi_ratio if counts["volume"] is not None and counts["open_interest"] else None,
        "iv": row.iv,
        "iv_z": row.iv_z,
        "spot_price": row.spot_price,
        "reasons": reasons,
        "score": row.score,
    }


@router.get("/{ticker}/unusual")
async def list_unusual_for_ticker(
    ticker: str,
    since_days: int = Query(default=7, ge=1, le=365),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict[str, Any]]:
    """Flagged unusual-options hits for a ticker over the last N days, newest first."""
    ticker_u = ticker.upper()
    cutoff = utc_now() - timedelta(days=since_days)
    with database.SessionLocal() as db:
        rows = (
            db.query(UnusualOption)
            .filter(and_(UnusualOption.ticker == ticker_u, UnusualOption.as_of >= cutoff))
            .order_by(desc(UnusualOption.as_of), desc(UnusualOption.score))
            .limit(limit)
            .all()
        )
    return [_unusual_row_to_dict(r) for r in rows]


@router.get("/unusual/trending")
async def unusual_trending(
    since_days: int = Query(default=1, ge=1, le=30),
    limit: int = Query(default=20, ge=1, le=200),
) -> list[dict[str, Any]]:
    """Top tickers by unusual-options activity over the last N days.

    Ranked by total composite score (sum of row scores), tie-broken by hit count.
    """
    cutoff = utc_now() - timedelta(days=since_days)
    with database.SessionLocal() as db:
        rows = (
            db.query(
                UnusualOption.ticker,
                func.count(UnusualOption.id).label("hits"),
                func.sum(UnusualOption.score).label("score_sum"),
                func.max(UnusualOption.as_of).label("latest_as_of"),
            )
            .filter(UnusualOption.as_of >= cutoff)
            .group_by(UnusualOption.ticker)
            .order_by(desc("score_sum"), desc("hits"))
            .limit(limit)
            .all()
        )
    return [
        {
            "ticker": r.ticker,
            "hits": int(r.hits or 0),
            "score_sum": float(r.score_sum or 0.0),
            "latest_as_of": r.latest_as_of.isoformat() if r.latest_as_of else None,
        }
        for r in rows
    ]


@router.get("/{ticker}/history")
async def get_options_history(
    ticker: str,
    start: str | None = Query(default=None, description="YYYY-MM-DD"),
    end: str | None = Query(default=None, description="YYYY-MM-DD"),
    limit: int = Query(default=1000, ge=1, le=10000),
) -> dict[str, Any]:
    """Read per-contract daily snapshots across SQLite (hot) + Parquet (cold).

    Defaults: last 30 days from today. Response carries `rows_hot`/`rows_cold`
    so the UI can tell where data came from.
    """
    try:
        end_dt = datetime.fromisoformat(end) if end else utc_now()
        start_dt = datetime.fromisoformat(start) if start else (end_dt - timedelta(days=30))
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid date format — use YYYY-MM-DD")

    with database.SessionLocal() as db:
        result = read_options_history(db, ticker, start_dt, end_dt)

    records = result.df.head(limit)
    # Normalize Arrow/pandas nulls for JSON, including other partial quote fields.
    rows = records.astype(object).where(records.notna(), None).to_dict(orient="records")
    for row in rows:
        row.update(count_fields(row["volume"], row["open_interest"], row.pop("legacy_counts")))
        row.pop("raw_json", None)
        row["snapshot_date"] = row["snapshot_date"].isoformat()

    return {
        "ticker": ticker.upper(),
        "start": start_dt.isoformat(),
        "end": end_dt.isoformat(),
        "rows_hot": result.rows_hot,
        "rows_cold": result.rows_cold,
        "rows_returned": len(rows),
        "rows": rows,
    }


@router.get("/provider/status")
async def get_options_provider_status() -> dict[str, Any]:
    return polygon_status().to_dict()


# ---------- Dev-only ----------


@router.post("/snapshot/run")
async def trigger_snapshot_run() -> dict[str, Any]:
    """Kick off one nightly snapshot pass. Dev-only."""
    _require_debug()
    from app.options.snapshotter import run_nightly_snapshot

    with database.SessionLocal() as db:
        result = await run_nightly_snapshot(db)
    return result.to_dict()


@router.post("/compact/run")
async def trigger_compaction() -> dict[str, Any]:
    """Kick off one SQLite→Parquet compaction pass. Dev-only."""
    _require_debug()
    from app.data.history_cache import compact_all

    with database.SessionLocal() as db:
        results = compact_all(db)
    return {
        "results": [
            {"kind": r.kind, "partitions_written": r.partitions_written, "rows_moved": r.rows_moved}
            for r in results
        ]
    }


@router.post("/backfill/run")
async def trigger_backfill(request: Request) -> dict[str, Any]:
    """Backfill equity OHLCV (and optionally today's options snapshot) for tickers.

    Body: { tickers: [string], years?: int (default 1), options?: bool }
    Dev-only. Runs synchronously, typically 1-3s per ticker.
    """
    _require_debug()
    body = await _read_backfill_request(request)
    from app.cli.backfill import _backfill_equity, _backfill_options_today

    per: list[dict[str, Any]] = []
    total_equity = 0
    total_options = 0
    for t in body.tickers:
        equity_rows, err = await _backfill_equity(t, body.years)
        total_equity += equity_rows
        entry: dict[str, Any] = {
            "ticker": t,
            "equity_inserted": equity_rows,
            "equity_error": err,
        }
        if body.options:
            opt_rows, opt_err = await _backfill_options_today(t)
            entry["options_inserted"] = opt_rows
            entry["options_error"] = opt_err
            total_options += opt_rows
        per.append(entry)

    return {
        "tickers_run": len(body.tickers),
        "equity_rows_total": total_equity,
        "options_rows_total": total_options,
        "per_ticker": per,
    }
