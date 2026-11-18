"""US equity session boundaries from the XNYS exchange calendar."""
from datetime import date, datetime
from functools import lru_cache

import exchange_calendars as xcals
import pandas as pd


@lru_cache(maxsize=64)
def _schedule(year: int) -> pd.DataFrame:
    start, end = f"{year}-01-01", f"{year}-12-31"
    return xcals.get_calendar("XNYS", start=start, end=end).schedule


def sessions_between(start: date, end: date) -> list[date]:
    return [stamp.date() for year in range(start.year, end.year + 1)
            for stamp in _schedule(year).loc[str(start):str(end)].index]


@lru_cache(maxsize=8192)
def market_bounds(day: date) -> tuple[datetime, datetime] | None:
    stamp = pd.Timestamp(day)
    schedule = _schedule(day.year)
    if stamp not in schedule.index:
        return None
    row = schedule.loc[stamp]
    return row["open"].to_pydatetime(), row["close"].to_pydatetime()
