from __future__ import annotations

import asyncio
from datetime import date
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from app.data.factory import get_data_provider
from app.database import get_db
from app.market_structure.analysis import analyze_fail_events
from app.market_structure.parsers import MAX_UPLOAD_BYTES, parse_fails_file, symbol
from app.market_structure.store import balance_evidence, fails, ingest, row_versions, short_activity
from app.models.research_schemas import (
    BalanceEvidence, EventAnalysisResponse, FailsResponse, PublicRowVersion, RefreshRequest, RefreshResponse, ShortActivityResponse,
)

router = APIRouter()


def _ticker(ticker: str) -> str:
    try:
        return symbol(ticker)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{ticker}/short-activity", response_model=ShortActivityResponse)
def get_short_activity(ticker: str, public_by: AwareDatetime | None = None, db: Session = Depends(get_db)) -> ShortActivityResponse:
    return short_activity(db, _ticker(ticker), public_by)


@router.get("/{ticker}/fails", response_model=FailsResponse)
def get_fails(ticker: str, cusip: str | None = None, public_by: AwareDatetime | None = None,
              db: Session = Depends(get_db)) -> FailsResponse:
    return fails(db, _ticker(ticker), cusip, public_by)


@router.get("/{ticker}/versions", response_model=list[PublicRowVersion])
def get_versions(
    ticker: str, dataset: Literal["short_interest", "short_volume", "fails"], measurement_date: date,
    cusip: str | None = None, public_by: AwareDatetime | None = None, db: Session = Depends(get_db),
) -> list[PublicRowVersion]:
    return row_versions(db, _ticker(ticker), dataset, measurement_date, cusip, public_by)


@router.get("/{ticker}/fails/balance", response_model=BalanceEvidence)
def get_balance(
    ticker: str, settlement_date: date, cusip: str = Query(pattern=r"^[A-Z0-9]{9}$"),
    public_by: AwareDatetime | None = None, db: Session = Depends(get_db),
) -> BalanceEvidence:
    return balance_evidence(db, _ticker(ticker), settlement_date, cusip, public_by)


@router.post("/{ticker}/refresh", response_model=RefreshResponse)
async def refresh_research(ticker: str, payload: RefreshRequest, db: Session = Depends(get_db)) -> RefreshResponse:
    ticker = _ticker(ticker)
    from app.research.collection_planner import legacy_refresh
    from app.research.collection_status import job_info
    from app.models.collection import CollectionJob, CollectionTarget
    from app.common.time import utc_now

    ids = legacy_refresh(db, ticker, payload)
    now = utc_now()
    results = [job_info(db.get(CollectionJob, job_id), db.get(CollectionTarget, (job_id, ticker)), now)
               for job_id in ids]
    db.commit()
    return RefreshResponse(ticker=ticker, results=results)


@router.post("/{ticker}/fails/import", response_model=RefreshResponse)
async def import_fails(
    ticker: str, request: Request, filename: str = Query(max_length=64), db: Session = Depends(get_db),
) -> RefreshResponse:
    ticker = _ticker(ticker)
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "SEC file exceeds 20 MB")
    try:
        rows, coverage = parse_fails_file(bytes(data), filename, ticker)
        result = ingest(db, ticker, "fails", f"manual:{filename}", bytes(data), rows,
                        coverage, manual=True)
    except (ValueError, KeyError, UnicodeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return RefreshResponse(ticker=ticker, results=[result])


@router.get("/{ticker}/fail-events", response_model=EventAnalysisResponse)
async def fail_events(
    ticker: str, offset: int = Query(35, ge=0, le=252),
    counting: Literal["calendar", "sessions"] = "calendar",
    horizon: int = Query(5, ge=1, le=60), percentile: float = Query(90, ge=0, le=100),
    cusip: str | None = None, public_by: AwareDatetime | None = None, db: Session = Depends(get_db),
) -> EventAnalysisResponse:
    if public_by is not None:
        raise HTTPException(422, "This event study uses latest price history. Historical price availability is unverified.")
    ticker = _ticker(ticker)
    records = fails(db, ticker, cusip).records
    if not records:
        return analyze_fail_events(ticker, [], pd.DataFrame(), pd.DataFrame(),
                                   offset=offset, counting=counting, horizon=horizon, percentile=percentile)
    provider = get_data_provider()
    try:
        equity, spy = await asyncio.gather(
            provider.get_history(ticker, period="5y", interval="1d"),
            provider.get_history("SPY", period="5y", interval="1d"),
        )
    except Exception as exc:
        raise HTTPException(502, "Price history is unavailable for the event analysis") from exc
    return analyze_fail_events(ticker, records, equity, spy, offset=offset,
                               counting=counting, horizon=horizon, percentile=percentile)
