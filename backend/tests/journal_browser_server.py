"""Serve the built frontend and real research API against a disposable provider and DB."""
import sys
from pathlib import Path

import pandas as pd
import uvicorn
from fastapi.staticfiles import StaticFiles

from app.research.sessions import sessions_between

class FixtureProvider:
    def __init__(self, directory: Path):
        self.directory = directory
        today = pd.Timestamp.now(tz="America/New_York").normalize()
        prior = sessions_between((today - pd.Timedelta(days=365)).date(),
                                 (today - pd.Timedelta(days=1)).date())
        self.days = pd.DatetimeIndex(prior[-155:], tz="America/New_York")

    async def get_history(self, ticker, period, interval):
        revision = (self.directory / "feed").read_text().strip()
        if revision == "workflow":
            dates = sessions_between(self.days[-65].date(), self.days[-1].date())[-32:]
            candles = []
            for index, day in enumerate(dates):
                close = 120 if ticker == "GME" and index == 22 else 100 if ticker == "GME" else 200 + index
                candles.append(dict(Date=pd.Timestamp(day, tz="America/New_York"), Open=close,
                                    High=close + 1, Low=close - 1, Close=close,
                                    Volume=3000 if index == 22 else 1000))
            return pd.DataFrame(candles)
        if revision == "offline":
            raise ConnectionError("Fixture feed offline")
        # The bootstrap request has recent bars. An unbounded lookup also reaches
        # a prior year while retaining the exact values of the overlapping rows.
        rows = [
            {"Date": day, "Open": i + 10, "High": i + 14, "Low": i + 9,
             "Close": i + (13 if revision == "corrected" else 11),
             "Volume": i + (20000 if revision == "corrected" else 10000)}
            for i, day in enumerate(self.days)
        ]
        if period == "max":
            older = pd.bdate_range(end=self.days[0] - pd.Timedelta(days=1), periods=300)
            rows = [dict(rows[0], Date=day) for day in older] + rows
        return pd.DataFrame(rows)

    async def search_ticker(self, query):
        return [dict(ticker=query.upper(), name=query.upper(), currency="USD", exchange="TEST")]


def main():
    directory = Path(sys.argv[1]).resolve(strict=True)
    from app.config import get_settings
    from app.database import engine

    expected = directory / "journal.db"
    if (Path.cwd() != directory or Path(engine.url.database).resolve() != expected
            or get_settings().database_url != f"sqlite:///{expected}"
            or Path(get_settings().history_data_path).resolve() != directory / "archive"):
        raise RuntimeError("Browser test requires an isolated SQLite engine and archive")

    from app import main as application
    from app.data import factory

    factory._provider_instance = FixtureProvider(directory)
    application.start_scheduler = lambda: None
    application.stop_scheduler = lambda: None
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    application.app.mount("/", StaticFiles(directory=dist, html=True))
    uvicorn.run(application.app, host="127.0.0.1", port=int(sys.argv[2]))


if __name__ == "__main__":
    main()
