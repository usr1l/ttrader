import pandas as pd
from ta.volume import VolumeWeightedAveragePrice

from app.models.schemas import SignalBase
from app.strategies.base import BaseStrategy
from app.strategies.utils import normalize_ohlcv


class VWAPCrossStrategy(BaseStrategy):
    name = "vwap_cross"
    description = "Detect close crossing VWAP with volume confirmation."
    timeframe = "SHORT_TERM"
    default_weight = 1.0

    async def analyze(self, ticker: str, data: pd.DataFrame, options_data=None) -> SignalBase | None:
        df = normalize_ohlcv(data)
        if df.empty or len(df) < 20:
            return None

        vwap = VolumeWeightedAveragePrice(
            high=df["high"], low=df["low"], close=df["close"], volume=df["volume"]
        ).volume_weighted_average_price()
        df["vwap"] = vwap
        last = df.iloc[-1]
        prev = df.iloc[-2]
        direction = None
        if prev["close"] < prev["vwap"] and last["close"] > last["vwap"]:
            direction = "LONG"
        elif prev["close"] > prev["vwap"] and last["close"] < last["vwap"]:
            direction = "SHORT"

        if not direction:
            return None

        confidence = min(1.0, abs(float(last["close"] - last["vwap"])) / max(float(last["close"]), 1.0) * 20)
        return SignalBase(
            ticker=ticker.upper(),
            strategy_name=self.name,
            direction=direction,
            confidence=max(0.5, confidence),
            entry_price=float(last["close"]),
            target_price=float(last["close"] * (1.02 if direction == "LONG" else 0.98)),
            stop_loss=float(last["close"] * (0.99 if direction == "LONG" else 1.01)),
            timeframe=self.timeframe,
            metadata={"vwap": float(last["vwap"]), "close": float(last["close"])},
        )
