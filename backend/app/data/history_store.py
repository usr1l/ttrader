from __future__ import annotations

from datetime import timedelta

import pandas as pd
from sqlalchemy import and_, desc
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.data.provider import DataProvider
from app.models.db import PriceHistory


class HistoryStore:
    """DB-backed OHLCV cache to reduce repeated provider fetches."""

    def __init__(self, provider: DataProvider):
        self.provider = provider

    async def get_or_fetch_history(
        self,
        db: Session,
        ticker: str,
        period: str = "6mo",
        interval: str = "1d",
    ) -> pd.DataFrame:
        symbol = ticker.upper()
        cached = self._load_cached_history(db=db, ticker=symbol, interval=interval, period=period)
        if not cached.empty and len(cached) >= self._min_bars_hint(period):
            return cached

        fetched = await self.provider.get_history(ticker=symbol, period=period, interval=interval)
        if fetched.empty:
            return cached

        self._upsert_history(db=db, ticker=symbol, interval=interval, history=fetched)
        refreshed = self._load_cached_history(db=db, ticker=symbol, interval=interval, period=period)
        return refreshed if not refreshed.empty else fetched

    def _load_cached_history(self, db: Session, ticker: str, interval: str, period: str) -> pd.DataFrame:
        since_dt = utc_now() - self._period_to_timedelta(period)
        rows = (
            db.query(PriceHistory)
            .filter(
                and_(
                    PriceHistory.ticker == ticker,
                    PriceHistory.timeframe == interval,
                    PriceHistory.timestamp >= since_dt,
                )
            )
            .order_by(PriceHistory.timestamp.asc())
            .all()
        )
        if not rows:
            return pd.DataFrame(columns=["Datetime", "Open", "High", "Low", "Close", "Volume"])

        return pd.DataFrame(
            [
                {
                    "Datetime": row.timestamp,
                    "Open": row.open,
                    "High": row.high,
                    "Low": row.low,
                    "Close": row.close,
                    "Volume": row.volume,
                }
                for row in rows
            ]
        )

    def _upsert_history(self, db: Session, ticker: str, interval: str, history: pd.DataFrame) -> None:
        df = history.copy()
        if "Datetime" not in df.columns and "Date" in df.columns:
            df = df.rename(columns={"Date": "Datetime"})
        if "Datetime" not in df.columns:
            return

        rows_to_insert: list[PriceHistory] = []
        for _, row in df.iterrows():
            ts = row.get("Datetime")
            if ts is None:
                continue
            timestamp = ts.to_pydatetime() if hasattr(ts, "to_pydatetime") else ts
            existing = (
                db.query(PriceHistory)
                .filter(
                    and_(
                        PriceHistory.ticker == ticker,
                        PriceHistory.timeframe == interval,
                        PriceHistory.timestamp == timestamp,
                    )
                )
                .order_by(desc(PriceHistory.id))
                .first()
            )
            values = {
                "open": float(row.get("Open", 0.0)),
                "high": float(row.get("High", 0.0)),
                "low": float(row.get("Low", 0.0)),
                "close": float(row.get("Close", 0.0)),
                "volume": int(row.get("Volume", 0)),
            }
            if existing:
                existing.open = values["open"]
                existing.high = values["high"]
                existing.low = values["low"]
                existing.close = values["close"]
                existing.volume = values["volume"]
            else:
                rows_to_insert.append(
                    PriceHistory(
                        ticker=ticker,
                        timestamp=timestamp,
                        timeframe=interval,
                        **values,
                    )
                )
        if rows_to_insert:
            db.add_all(rows_to_insert)
        db.commit()

    def _period_to_timedelta(self, period: str) -> timedelta:
        unit = period[-1]
        try:
            value = int(period[:-1])
        except ValueError:
            value = 6
            unit = "m"
        if unit == "d":
            return timedelta(days=value)
        if unit == "y":
            return timedelta(days=365 * value)
        if unit == "w":
            return timedelta(days=7 * value)
        return timedelta(days=30 * value)

    def _min_bars_hint(self, period: str) -> int:
        unit = period[-1] if period else "m"
        try:
            value = int(period[:-1]) if period else 6
        except ValueError:
            value = 6
            unit = "m"
        if unit == "d":
            return max(5, value // 2)
        if unit == "w":
            return max(10, value * 3)
        if unit == "y":
            return max(50, value * 120)
        return max(20, value * 20)
