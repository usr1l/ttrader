"""30-day rolling IV baseline per ticker, for z-score gating.

Computes median implied-volatility across contracts per snapshot_date, then
rolling mean + stddev across the last N days. Used by `unusual.py` to flag
IV spikes only when we have enough baseline history to trust the z-score.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.config import get_settings
from app.models.db import OptionsHistory


@dataclass
class IVBaseline:
    ticker: str
    mean: float
    std: float
    days_observed: int
    have_baseline: bool  # True iff days_observed >= settings.unusual_iv_baseline_days


def compute_iv_baseline(db: Session, ticker: str, *, as_of: datetime | None = None) -> IVBaseline:
    """Return the rolling IV baseline for `ticker` as of `as_of`.

    `have_baseline` is True only when we have at least the configured minimum
    number of distinct snapshot dates in the lookback window. Callers should
    skip the IV z-score trigger when it's False.
    """
    settings = get_settings()
    window_days = settings.unusual_iv_baseline_days
    end = as_of or utc_now()
    start = end - timedelta(days=window_days)

    # Daily median IV across all contracts on that snapshot_date
    rows = (
        db.query(
            func.date(OptionsHistory.snapshot_date).label("capture_day"),
            func.avg(OptionsHistory.iv).label("mean_iv"),
        )
        .filter(
            OptionsHistory.ticker == ticker.upper(),
            OptionsHistory.snapshot_date >= start,
            OptionsHistory.snapshot_date < end,
            OptionsHistory.iv.is_not(None),
        )
        .group_by(func.date(OptionsHistory.snapshot_date))
        .order_by(func.date(OptionsHistory.snapshot_date).asc())
        .all()
    )

    if not rows:
        return IVBaseline(ticker=ticker.upper(), mean=0.0, std=0.0, days_observed=0, have_baseline=False)

    series = pd.Series([float(r.mean_iv) for r in rows], dtype=float)
    mean = float(series.mean())
    std = float(series.std(ddof=0))  # population stddev — stable for small N
    days = int(series.shape[0])
    return IVBaseline(
        ticker=ticker.upper(),
        mean=mean,
        std=std,
        days_observed=days,
        have_baseline=days >= window_days,
    )
