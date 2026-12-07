import pandas as pd

from app.models.schemas import SignalBase
from app.strategies.base import BaseStrategy
from app.strategies.utils import normalize_ohlcv


class OpeningRangeBreakoutStrategy(BaseStrategy):
    name = "opening_range_breakout"
    description = "Recent range breakout with volume confirmation."
    timeframe = "SHORT_TERM"
    default_weight = 1.0

    async def analyze(self, ticker: str, data: pd.DataFrame, options_data=None) -> SignalBase | None:
        df = normalize_ohlcv(data)
        if df.empty or len(df) < 25:
            return None
        last = df.iloc[-1]
        prior = df.iloc[-21:-1]
        range_high = float(prior["high"].max())
        range_low = float(prior["low"].min())
        avg_volume = float(prior["volume"].tail(10).mean())
        price = float(last["close"])
        volume_ok = avg_volume > 0 and float(last["volume"]) >= avg_volume * 1.15
        if price > range_high and volume_ok:
            direction = "LONG"
            confidence = min(0.92, 0.58 + ((price - range_high) / max(price, 1.0)) * 12.0)
            target = price + (range_high - range_low) * 0.6
            stop = max(range_low, price * 0.985)
        elif price < range_low and volume_ok:
            direction = "SHORT"
            confidence = min(0.92, 0.58 + ((range_low - price) / max(price, 1.0)) * 12.0)
            target = price - (range_high - range_low) * 0.6
            stop = min(range_high, price * 1.015)
        else:
            return None
        return SignalBase(
            ticker=ticker.upper(),
            strategy_name=self.name,
            direction=direction,
            confidence=max(0.55, confidence),
            entry_price=price,
            target_price=float(target),
            stop_loss=float(stop),
            timeframe=self.timeframe,
            metadata={"range_high": range_high, "range_low": range_low},
        )
