from abc import ABC, abstractmethod
from typing import Any

import pandas as pd

from app.models.schemas import BacktestResult, SignalBase, Timeframe


class BaseStrategy(ABC):
    name: str = "base"
    description: str = ""
    timeframe: Timeframe = "SHORT_TERM"
    default_weight: float = 1.0

    @abstractmethod
    async def analyze(
        self, ticker: str, data: pd.DataFrame, options_data: dict[str, Any] | None = None
    ) -> SignalBase | None:
        raise NotImplementedError

    async def backtest(self, ticker: str, data: pd.DataFrame) -> BacktestResult:
        raise NotImplementedError(
            "Strategy-level backtest() is deprecated. Use app.backtesting.engine.BacktestEngine."
        )
