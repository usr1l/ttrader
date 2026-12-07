import pandas as pd

from app.models.schemas import SignalBase
from app.strategies.base import BaseStrategy
from app.strategies.utils import normalize_ohlcv


class VolumeSurgeStrategy(BaseStrategy):
    name = "volume_surge"
    description = "Volume spike with OBV confirmation."
    timeframe = "SHORT_TERM"
    default_weight = 1.0

    async def analyze(self, ticker: str, data: pd.DataFrame, options_data=None) -> SignalBase | None:
        df = normalize_ohlcv(data)
        if df.empty or len(df) < 25:
            return None
        avg_volume = float(df["volume"].tail(20).mean())
        last = df.iloc[-1]
        volume = float(last["volume"])
        if avg_volume <= 0 or volume < avg_volume * 1.8:
            return None

        price = float(last["close"])
        obv = ((df["close"].diff().fillna(0).apply(lambda v: 1 if v > 0 else (-1 if v < 0 else 0))) * df["volume"]).cumsum()
        obv_slope = float(obv.iloc[-1] - obv.iloc[-6]) if len(obv) >= 6 else 0.0
        candle_up = float(last["close"]) > float(last["open"])
        direction = "LONG" if candle_up and obv_slope >= 0 else "SHORT"
        confidence = min(0.95, 0.55 + ((volume / avg_volume) - 1.8) * 0.15)
        return SignalBase(
            ticker=ticker.upper(),
            strategy_name=self.name,
            direction=direction,
            confidence=max(0.55, confidence),
            entry_price=price,
            target_price=price * (1.025 if direction == "LONG" else 0.975),
            stop_loss=price * (0.99 if direction == "LONG" else 1.01),
            timeframe=self.timeframe,
            metadata={"last_volume": volume, "avg_volume_20": avg_volume, "obv_slope_5": obv_slope},
        )
