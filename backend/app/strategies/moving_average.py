import pandas as pd
from ta.trend import EMAIndicator, SMAIndicator

from app.models.schemas import SignalBase
from app.strategies.base import BaseStrategy
from app.strategies.utils import normalize_ohlcv


class MovingAverageStrategy(BaseStrategy):
    name = "moving_average"
    description = "EMA 9/21 and SMA 50 trend alignment."
    timeframe = "LONG_TERM"
    default_weight = 1.1

    async def analyze(self, ticker: str, data: pd.DataFrame, options_data=None) -> SignalBase | None:
        df = normalize_ohlcv(data)
        if df.empty or len(df) < 60:
            return None
        df["ema9"] = EMAIndicator(close=df["close"], window=9).ema_indicator()
        df["ema21"] = EMAIndicator(close=df["close"], window=21).ema_indicator()
        df["sma50"] = SMAIndicator(close=df["close"], window=50).sma_indicator()
        last = df.iloc[-1]
        price = float(last["close"])
        if last["ema9"] > last["ema21"] and price > float(last["sma50"]):
            direction = "LONG"
            confidence = 0.7
            target = price * 1.06
            stop = price * 0.96
        elif last["ema9"] < last["ema21"] and price < float(last["sma50"]):
            direction = "SHORT"
            confidence = 0.68
            target = price * 0.94
            stop = price * 1.04
        else:
            return None
        return SignalBase(
            ticker=ticker.upper(),
            strategy_name=self.name,
            direction=direction,
            confidence=confidence,
            entry_price=price,
            target_price=target,
            stop_loss=stop,
            timeframe=self.timeframe,
            metadata={"ema9": float(last["ema9"]), "ema21": float(last["ema21"]), "sma50": float(last["sma50"])},
        )

