from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.market_structure.parsers import symbol
from app.research.collection_planner import manual_refresh
from app.research.collection_status import control, coverage, list_jobs
from app.research.collection_types import DATASETS


class CollectRequest(BaseModel):
    datasets: list[str] = Field(default_factory=lambda: list(DATASETS), min_length=1)

    @field_validator("datasets")
    @classmethod
    def known_datasets(cls, values):
        if set(values) - set(DATASETS):
            raise ValueError("Unknown collection dataset")
        return values


router = APIRouter()


def _symbol(value: str) -> str:
    try:
        return symbol(value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/{ticker}/collection/refresh")
def refresh_collection(ticker: str, request: CollectRequest, db: Session = Depends(get_db)):
    ticker = _symbol(ticker)
    ids = manual_refresh(db, ticker, set(request.datasets))
    db.commit()
    return dict(ticker=ticker, job_ids=ids)


@router.get("/{ticker}/collection/jobs")
def get_jobs(ticker: str, dataset: str | None = None, status: str | None = None,
             limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
             db: Session = Depends(get_db)):
    return list_jobs(db, _symbol(ticker), dataset, status, limit, offset)


@router.post("/{ticker}/collection/jobs/{job_id}/{action}")
def update_job(ticker: str, job_id: int, action: Literal["pause", "resume", "cancel"], db: Session = Depends(get_db)):
    result = control(db, _symbol(ticker), job_id, action)
    if result is None:
        raise HTTPException(404, "Unknown collection job for this ticker")
    return result


@router.get("/{ticker}/coverage")
def get_coverage(ticker: str, dataset: str | None = None, start: date | None = None,
                 end: date | None = None, interval: str | None = None, db: Session = Depends(get_db)):
    if start and end and start > end:
        raise HTTPException(422, "Start must precede end")
    return coverage(db, _symbol(ticker), dataset, start, end, interval)
