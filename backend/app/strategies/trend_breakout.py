import pandas as pd

from app.models.schemas import SignalBase
from app.strategies.base import BaseStrategy
from app.strategies.utils import normalize_ohlcv


class DonchianEMATrendStrategy(BaseStrategy):
    name = "donchian_ema_trend"
    description = "Donchian breakout with EMA trend alignment."
    timeframe = "LONG_TERM"
    default_weight = 1.05

    async def analyze(self, ticker: str, data: pd.DataFrame, options_data=None) -> SignalBase | None:
        df = normalize_ohlcv(data)
        if df.empty or len(df) < 60:
            return None
        close = df["close"]
        high = df["high"]
        low = df["low"]
        ema20 = close.ewm(span=20, adjust=False, min_periods=20).mean()
        ema50 = close.ewm(span=50, adjust=False, min_periods=50).mean()
        donchian_high = high.shift(1).rolling(20, min_periods=15).max()
        donchian_low = low.shift(1).rolling(20, min_periods=15).min()
        price = float(close.iloc[-1])
        if price > float(donchian_high.iloc[-1]) and float(ema20.iloc[-1]) > float(ema50.iloc[-1]):
            direction = "LONG"
            confidence = 0.69
            target = price * 1.05
            stop = min(float(donchian_low.iloc[-1]), price * 0.97)
        elif price < float(donchian_low.iloc[-1]) and float(ema20.iloc[-1]) < float(ema50.iloc[-1]):
            direction = "SHORT"
            confidence = 0.67
            target = price * 0.95
            stop = max(float(donchian_high.iloc[-1]), price * 1.03)
        else:
            return None
        return SignalBase(
            ticker=ticker.upper(),
            strategy_name=self.name,
            direction=direction,
            confidence=confidence,
            entry_price=price,
            target_price=float(target),
            stop_loss=float(stop),
            timeframe=self.timeframe,
            metadata={
                "donchian_high": float(donchian_high.iloc[-1]),
                "donchian_low": float(donchian_low.iloc[-1]),
                "ema20": float(ema20.iloc[-1]),
                "ema50": float(ema50.iloc[-1]),
            },
        )
