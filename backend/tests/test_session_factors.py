from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.research.journal_factors import compute_factors
from app.research.sessions import market_bounds, sessions_between

ET = ZoneInfo("America/New_York")


def candle(stamp, close=20, volume=50):
    return dict(timestamp=stamp.isoformat(), high=close+1, low=close-1, close=close,
                volume=volume, session="regular")


def test_exchange_calendar_closures_and_dst():
    assert sessions_between(date(2026, 11, 25), date(2026, 11, 27)) == [date(2026, 11, 25), date(2026, 11, 27)]
    assert market_bounds(date(2026, 11, 26)) is None
    assert market_bounds(date(2026, 11, 27))[1].astimezone(ET).hour == 13
    assert market_bounds(date(2025, 1, 9)) is None  # national day of mourning
    assert market_bounds(date(2026, 3, 6))[0].hour == 14
    assert market_bounds(date(2026, 3, 9))[0].hour == 13


def test_intraday_prior_clock_slot_and_overnight_reset():
    dates = sessions_between(date(2026, 3, 2), date(2026, 4, 10))[:21]
    rows = []
    for day in dates:
        opening = datetime(day.year, day.month, day.day, 9, 30, tzinfo=ET)
        for minute in range(21):
            rows.append(candle(opening + timedelta(minutes=minute), 20+minute,
                               1000 if minute == 0 else 20))
    rows[-21]["volume"] = 2000
    factors = compute_factors(rows, "1m")
    assert factors[-21]["relative_volume20"] == 2
    assert factors[-20]["relative_volume20"] == 1
    assert factors[-21]["return_pct"] is None and factors[-21]["rsi"] is None
    assert factors[-1]["ema20"] is not None
    assert compute_factors(rows[:-21], "1m") == factors[:-21]
    rows.pop(-5)
    assert compute_factors(rows, "1m")[-1]["ema20"] is None


def test_flat_series_and_missing_volume_preserve_warm_up():
    dates = sessions_between(date(2026, 1, 1), date(2026, 4, 10))[:61]
    rows = [candle(datetime(d.year, d.month, d.day, tzinfo=ET)) for d in dates]
    rows[49]["volume"] = None
    values = compute_factors(rows)
    assert values[13]["atr14"] == pytest.approx(2)
    assert values[58]["drawdown60_pct"] is None
    assert values[-1]["drawdown60_pct"] == values[-1]["volatility20_pct"] == 0
    assert values[-1]["relative_volume20"] is None


def test_daily_returns_cross_holidays_but_restart_after_a_missing_session():
    dates = [date(2026, 11, d) for d in (25, 26, 27, 30)] + [date(2026, 12, 2)]
    rows = [candle(datetime(d.year, d.month, d.day, tzinfo=ET), close=n)
            for d, n in zip(dates, [10, 1000, 11, 22, 30])]
    values = compute_factors(rows)
    assert all(v is None for v in values[1].values())  # Thanksgiving
    assert values[2]["return_pct"] == pytest.approx(10)
    assert values[3]["return_pct"] == 100
    assert values[4]["return_pct"] is None  # Tuesday's bar is missing.
