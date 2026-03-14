import pandas as pd
from ta.momentum import RSIIndicator

from app.models.schemas import SignalBase
from app.strategies.base import BaseStrategy
from app.strategies.utils import normalize_ohlcv


class RSIDivergenceStrategy(BaseStrategy):
    name = "rsi_divergence"
    description = "RSI oversold/overbought reversal setup."
    timeframe = "SHORT_TERM"
    default_weight = 0.9

    async def analyze(self, ticker: str, data: pd.DataFrame, options_data=None) -> SignalBase | None:
        df = normalize_ohlcv(data)
        if df.empty or len(df) < 30:
            return None
        df["rsi"] = RSIIndicator(close=df["close"], window=14).rsi()
        last = df.iloc[-1]
        price = float(last["close"])
        rsi = float(last["rsi"])
        if rsi <= 30:
            direction = "LONG"
            confidence = min(0.95, (35 - rsi) / 20 + 0.55)
            target = price * 1.03
            stop = price * 0.985
        elif rsi >= 70:
            direction = "SHORT"
            confidence = min(0.95, (rsi - 65) / 20 + 0.55)
            target = price * 0.97
            stop = price * 1.015
        else:
            return None

        return SignalBase(
            ticker=ticker.upper(),
            strategy_name=self.name,
            direction=direction,
            confidence=max(0.5, confidence),
            entry_price=price,
            target_price=target,
            stop_loss=stop,
            timeframe=self.timeframe,
            metadata={"rsi": rsi},
        )
