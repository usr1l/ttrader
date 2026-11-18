"""Classify actual provider bars in New York time; never fill overnight gaps."""
from __future__ import annotations

from datetime import date, datetime, time
from math import isfinite
from zoneinfo import ZoneInfo

import pandas as pd

from app.common.time import utc_now
from app.research.sessions import market_bounds
from app.models.market_sessions import MarketSession, SessionCandle, SessionHistory

EASTERN = ZoneInfo("America/New_York")


def session_at(timestamp: datetime, window: tuple[datetime, datetime] | None = None) -> MarketSession:
    if timestamp.tzinfo is None:
        raise ValueError("Session observations require a timezone")
    local = timestamp.astimezone(EASTERN)
    clock = local.time().replace(tzinfo=None)
    window = window or market_bounds(local.date())
    if window is None:
        if clock < time(4) or clock >= time(20):
            return "overnight"
        raise ValueError("No regular exchange session on this date")
    start, end = (x.astimezone(EASTERN).time().replace(tzinfo=None) for x in window)
    if clock < time(4) or clock >= time(20):
        return "overnight"
    if clock < start:
        return "premarket"
    if clock < end:
        return "regular"
    return "after_hours"


def regular_windows(metadata: dict) -> dict[date, tuple[datetime, datetime]]:
    periods = metadata.get("tradingPeriods")
    result = {}
    if isinstance(periods, pd.DataFrame) and {"start", "end"}.issubset(periods.columns):
        for row in periods.itertuples():
            start, end = pd.Timestamp(row.start), pd.Timestamp(row.end)
            if start.tzinfo is not None and end.tzinfo is not None:
                result[start.tz_convert(EASTERN).date()] = (start.to_pydatetime(), end.to_pydatetime())
    current = metadata.get("currentTradingPeriod", {}).get("regular", {})
    if current.get("start") and current.get("end"):
        start = datetime.fromtimestamp(current["start"], EASTERN)
        end = datetime.fromtimestamp(current["end"], EASTERN)
        result[start.date()] = (start, end)
    return result


def session_history(ticker: str, frame: pd.DataFrame, metadata: dict | None = None) -> SessionHistory:
    windows = regular_windows(metadata or {})
    rows: dict[datetime, SessionCandle] = {}
    skipped = 0
    approximate_schedule = False
    for _, row in frame.iterrows():
        stamp = row.get("Datetime", row.get("Date", row.get("timestamp")))
        if stamp is None or pd.isna(stamp):
            skipped += 1
            continue
        stamp = pd.Timestamp(stamp)
        if stamp.tzinfo is None:
            raise ValueError("Provider returned intraday timestamps without timezone information")
        timestamp = stamp.to_pydatetime()
        try:
            o, h, l, c = (float(row.get(key)) for key in ("Open", "High", "Low", "Close"))
        except (ValueError, TypeError):
            skipped += 1
            continue
        if not all(isfinite(v) and v > 0 for v in (o, h, l, c)) or l > min(o, c) or h < max(o, c):
            skipped += 1
            continue
        volume = row.get("Volume")
        volume = int(volume) if pd.notna(volume) and isfinite(float(volume)) and float(volume) >= 0 else None
        window = windows.get(timestamp.astimezone(EASTERN).date())
        approximate_schedule |= window is None
        try:
            session = session_at(timestamp, window)
        except ValueError:
            skipped += 1
            continue
        rows[timestamp] = SessionCandle(timestamp=timestamp, open=o, high=h, low=l, close=c,
                                       volume=volume, session=session)
    candles = [rows[key] for key in sorted(rows)]
    counts = {session: sum(c.session == session for c in candles) for session in ("premarket", "regular", "after_hours", "overnight")}
    regular = [c for c in candles if c.session == "regular"]
    extended = [c for c in candles if c.session != "regular"]
    notes = [
        "Observed intraday bars include available premarket and after-hours data. Missing periods are not filled or carried forward.",
        "Overnight bars are displayed only when supplied by the provider; this free feed does not guarantee 24-hour coverage.",
        "Session labels use America/New_York time. Provider trading windows take precedence, including supplied early closes.",
        "The last regular bar is an observation, not a certified official close. Retrieval time does not establish quote freshness.",
    ]
    if approximate_schedule:
        notes.append("Some dates lack provider trading windows; those session labels use the XNYS exchange calendar.")
    if skipped:
        notes.append(f"Skipped {skipped} invalid or incomplete bars.")
    return SessionHistory(ticker=ticker, candles=candles, retrieved_at=utc_now(),
                          latest_observation_at=candles[-1].timestamp if candles else None,
                          last_regular=regular[-1] if regular else None,
                          last_extended=extended[-1] if extended else None,
                          session_counts=counts, overnight_status="observed" if counts["overnight"] else "not_supplied",
                          source="yfinance", notes=notes)
