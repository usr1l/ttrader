from abc import ABC, abstractmethod

import pandas as pd

from app.models.schemas import OptionsChain, Quote, TickerInfo
from app.models.market_sessions import SessionHistory


class DataProvider(ABC):
    async def get_session_history(self, ticker: str, period: str, interval: str) -> SessionHistory:
        raise NotImplementedError("This provider does not supply extended-hours history")

    @abstractmethod
    async def get_quote(self, ticker: str) -> Quote:
        raise NotImplementedError

    @abstractmethod
    async def get_history(self, ticker: str, period: str, interval: str) -> pd.DataFrame:
        raise NotImplementedError

    @abstractmethod
    async def get_options_chain(self, ticker: str, expiration: str | None = None) -> OptionsChain:
        raise NotImplementedError

    @abstractmethod
    async def get_option_expirations(self, ticker: str) -> list[str]:
        raise NotImplementedError

    @abstractmethod
    async def search_ticker(self, query: str) -> list[TickerInfo]:
        raise NotImplementedError
