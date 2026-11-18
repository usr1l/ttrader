"""Descriptive event study; these records never feed the trading model."""
from __future__ import annotations

from bisect import bisect_left
from datetime import date, timedelta
from statistics import mean
from typing import Literal

import pandas as pd

from app.models.research_schemas import EventAnalysisResponse, FailEvent, FailPoint
from app.training.features import normalize_equity_frame


def _closes(frame: pd.DataFrame) -> dict[date, float]:
    normalized = normalize_equity_frame(frame)
    return {row.timestamp.date(): float(row.close) for row in normalized.itertuples()
            if pd.notna(row.close) and row.close > 0}


def analyze_fail_events(
    ticker: str, records: list[FailPoint], equity: pd.DataFrame, spy: pd.DataFrame,
    *, offset: int = 35, counting: Literal["calendar", "sessions"] = "calendar",
    horizon: int = 5, percentile: float = 90,
) -> EventAnalysisResponse:
    g, s = _closes(equity), _closes(spy)
    dates = sorted(g.keys() & s.keys())
    index = {d: i for i, d in enumerate(dates)}
    events: list[FailEvent] = []
    for row in records:
        if row.percentile is None or row.percentile < percentile or not dates:
            continue
        if counting == "calendar":
            anchor_idx = bisect_left(dates, row.settlement_date + timedelta(days=offset))
        else:
            # Count actual shared sessions, excluding the settlement date itself.
            if row.settlement_date not in index:
                continue
            anchor_idx = index[row.settlement_date] + offset
        end_idx = anchor_idx + horizon
        if anchor_idx >= len(dates) or end_idx >= len(dates):
            continue
        start, end = dates[anchor_idx], dates[end_idx]
        gr, sr = (g[end] / g[start] - 1) * 100, (s[end] / s[start] - 1) * 100
        events.append(FailEvent(settlement_date=row.settlement_date, anchor_date=start, end_date=end,
                                quantity=row.quantity, ticker_return_pct=gr, spy_return_pct=sr,
                                excess_return_pct=gr - sr))
    # Baseline uses the same calendar window as the event anchors.
    baseline = []
    if events:
        first, last = min(e.anchor_date for e in events), max(e.anchor_date for e in events)
        for i, start in enumerate(dates[:-horizon]):
            if first <= start <= last:
                end = dates[i + horizon]
                baseline.append(((g[end] / g[start] - 1) - (s[end] / s[start] - 1)) * 100)
    return EventAnalysisResponse(
        ticker=ticker, offset=offset, counting=counting, horizon=horizon, events=events,
        baseline_count=len(baseline),
        mean_excess_return_pct=mean(e.excess_return_pct for e in events) if events else None,
        baseline_mean_excess_return_pct=mean(baseline) if baseline else None,
        notes=[
            f"Descriptive study of balances at or above the {percentile:g}th percentile of loaded data; not a forecast or causal test.",
            f"Calendar offsets roll forward to the next available shared {ticker}/SPY session. Session offsets exclude the settlement date.",
            "Returns run from the anchor close to the close after the selected number of shared sessions; SPY dividends are excluded.",
            "Publication timing, overlapping events, sample selection and multiple testing prevent interpreting these results as a tradable edge.",
            "C+35 is a research offset, not an inferred settlement deadline or the age of individual fails.",
        ],
    )
