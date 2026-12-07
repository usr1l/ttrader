import pandas as pd

from app.models.schemas import SignalBase
from app.strategies.base import BaseStrategy
from app.strategies.utils import normalize_ohlcv


class VolatilityExpansionStrategy(BaseStrategy):
    name = "volatility_expansion"
    description = "ATR and Bollinger BandWidth expansion setup."
    timeframe = "SHORT_TERM"
    default_weight = 0.95

    async def analyze(self, ticker: str, data: pd.DataFrame, options_data=None) -> SignalBase | None:
        df = normalize_ohlcv(data)
        if df.empty or len(df) < 45:
            return None
        close = df["close"]
        high = df["high"]
        low = df["low"]
        prev_close = close.shift(1)
        true_range = pd.concat(
            [(high - low), (high - prev_close).abs(), (low - prev_close).abs()],
            axis=1,
        ).max(axis=1)
        atr = true_range.rolling(14, min_periods=10).mean()
        sma20 = close.rolling(20, min_periods=15).mean()
        std20 = close.rolling(20, min_periods=15).std(ddof=0)
        upper = sma20 + 2.0 * std20
        lower = sma20 - 2.0 * std20
        width = ((upper - lower) / sma20.replace(0, pd.NA)).astype("float64")
        width_base = width.rolling(40, min_periods=20).mean()
        last_idx = df.index[-1]
        if pd.isna(width.loc[last_idx]) or pd.isna(width_base.loc[last_idx]):
            return None
        expanding = float(width.loc[last_idx]) > float(width_base.loc[last_idx]) * 1.25
        price = float(close.iloc[-1])
        if not expanding:
            return None
        atr_value = float(atr.iloc[-1]) if pd.notna(atr.iloc[-1]) else price * 0.01
        if price > float(upper.iloc[-1]):
            direction = "LONG"
            target = price + atr_value
            stop = price - atr_value * 0.8
        elif price < float(lower.iloc[-1]):
            direction = "SHORT"
            target = price - atr_value
            stop = price + atr_value * 0.8
        else:
            return None
        return SignalBase(
            ticker=ticker.upper(),
            strategy_name=self.name,
            direction=direction,
            confidence=0.64,
            entry_price=price,
            target_price=float(target),
            stop_loss=float(stop),
            timeframe=self.timeframe,
            metadata={"bollinger_width": float(width.loc[last_idx]), "atr": atr_value},
        )
