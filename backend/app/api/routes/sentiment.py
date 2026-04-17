"""Sentiment ingestion routes.

Phase 3 exposes only a dev-only manual trigger for the Reddit scraper.
Public read APIs land in Phase 4 once scoring + rollups exist.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.sentiment.scrapers import run_reddit_scrape

router = APIRouter()


def _require_debug() -> None:
    if not get_settings().debug:
        raise HTTPException(status_code=404)


@router.post("/scrape/reddit")
def trigger_reddit_scrape(db: Session = Depends(get_db)) -> dict:
    """Run one Reddit ingestion pass and return a summary. Dev-only."""
    _require_debug()
    result = run_reddit_scrape(db)
    return result.to_dict()
