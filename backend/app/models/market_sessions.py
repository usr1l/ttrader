from datetime import datetime
from typing import Literal

from pydantic import BaseModel

MarketSession = Literal["premarket", "regular", "after_hours", "overnight"]


class SessionCandle(BaseModel):
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int | None
    session: MarketSession


class SessionHistory(BaseModel):
    ticker: str
    candles: list[SessionCandle]
    retrieved_at: datetime
    latest_observation_at: datetime | None
    last_regular: SessionCandle | None
    last_extended: SessionCandle | None
    session_counts: dict[str, int]
    overnight_status: Literal["observed", "not_supplied"]
    source: str
    zero_volume_ambiguous: bool = False
    delay: str = "unknown"
    notes: list[str]
