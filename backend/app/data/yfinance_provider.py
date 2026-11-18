import asyncio

import pandas as pd
import yfinance as yf

from app.common.time import utc_now
from app.data.cache import TTLCache
from app.data.provider import DataProvider
from app.models.schemas import OptionContract, OptionsChain, Quote, TickerInfo
from app.models.market_sessions import SessionHistory
from app.data.market_sessions import session_history


class YFinanceProvider(DataProvider):
    def __init__(self) -> None:
        self.quote_cache = TTLCache(ttl_seconds=20)
        self.history_cache = TTLCache(ttl_seconds=60)

    async def get_quote(self, ticker: str) -> Quote:
        cache_key = f"quote:{ticker.upper()}"
        cached = self.quote_cache.get(cache_key)
        if cached:
            return cached

        quote = await asyncio.to_thread(self._fetch_quote, ticker)
        self.quote_cache.set(cache_key, quote)
        return quote

    async def get_history(self, ticker: str, period: str, interval: str) -> pd.DataFrame:
        cache_key = f"history:{ticker.upper()}:{period}:{interval}"
        cached = self.history_cache.get(cache_key)
        if cached is not None:
            return cached

        history = await asyncio.to_thread(self._fetch_history, ticker, period, interval)
        self.history_cache.set(cache_key, history)
        return history

    async def get_options_chain(self, ticker: str, expiration: str | None = None) -> OptionsChain:
        return await asyncio.to_thread(self._fetch_options_chain, ticker, expiration)

    async def get_option_expirations(self, ticker: str) -> list[str]:
        return await asyncio.to_thread(self._fetch_option_expirations, ticker)

    async def get_session_history(self, ticker: str, period: str, interval: str) -> SessionHistory:
        key = f"sessions:{ticker.upper()}:{period}:{interval}"
        cached = self.history_cache.get(key)
        if cached is not None:
            return cached
        result = await asyncio.to_thread(self._fetch_session_history, ticker, period, interval)
        self.history_cache.set(key, result)
        return result

    def _fetch_session_history(self, ticker: str, period: str, interval: str) -> SessionHistory:
        tk = yf.Ticker(ticker.upper())
        frame = tk.history(period=period, interval=interval, prepost=True, auto_adjust=False, raise_errors=True)
        frame = frame.reset_index() if not frame.empty else pd.DataFrame()
        metadata = tk.get_history_metadata() if not frame.empty else {}
        result = session_history(ticker.upper(), frame, metadata)
        result.zero_volume_ambiguous = True
        return result

    async def search_ticker(self, query: str) -> list[TickerInfo]:
        # yfinance has limited search APIs; we return a minimal direct-symbol match.
        symbol = query.upper().strip()
        if not symbol:
            return []
        ticker = yf.Ticker(symbol)
        info = await asyncio.to_thread(lambda: ticker.fast_info)
        return [
            TickerInfo(
                ticker=symbol,
                name=symbol,
                exchange=str(info.get("exchange", "")) if info else "",
                currency=str(info.get("currency", "USD")) if info else "USD",
            )
        ]

    def _fetch_quote(self, ticker: str) -> Quote:
        symbol = ticker.upper()
        tk = yf.Ticker(symbol)
        data = tk.fast_info or {}
        last_price = float(data.get("lastPrice") or data.get("regularMarketPrice") or 0.0)
        previous = float(data.get("previousClose") or data.get("regularMarketPreviousClose") or last_price or 0.0)
        volume = int(data.get("lastVolume") or data.get("regularMarketVolume") or 0)
        change = last_price - previous
        change_pct = (change / previous * 100.0) if previous else 0.0
        return Quote(
            ticker=symbol,
            exchange=str(data.get("exchange")) if data.get("exchange") else None,
            price=last_price,
            previous_close=previous,
            change=change,
            change_percent=change_pct,
            volume=volume,
            timestamp=utc_now(),
        )

    def _fetch_history(self, ticker: str, period: str, interval: str) -> pd.DataFrame:
        tk = yf.Ticker(ticker.upper())
        history = tk.history(period=period, interval=interval, auto_adjust=False)
        if history.empty:
            return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
        history = history.reset_index()
        history.attrs["retrieved_at"] = utc_now()
        # yfinance fills null volume with zero before returning its price frame.
        history.attrs["zero_volume_ambiguous"] = True
        return history

    def _fetch_option_expirations(self, ticker: str) -> list[str]:
        tk = yf.Ticker(ticker.upper())
        return list(tk.options or [])

    def _fetch_options_chain(self, ticker: str, expiration: str | None = None) -> OptionsChain:
        symbol = ticker.upper()
        tk = yf.Ticker(symbol)
        expirations = list(tk.options or [])
        selected = expiration or (expirations[0] if expirations else "")
        if not selected:
            return OptionsChain(ticker=symbol, expiration="", calls=[], puts=[])

        chain = tk.option_chain(selected)

        def row_to_contract(row: pd.Series) -> OptionContract:
            return OptionContract(
                contract_symbol=str(row.get("contractSymbol", "")),
                strike=float(row.get("strike", 0.0)),
                last_price=float(row.get("lastPrice")) if pd.notna(row.get("lastPrice")) else None,
                bid=float(row.get("bid")) if pd.notna(row.get("bid")) else None,
                ask=float(row.get("ask")) if pd.notna(row.get("ask")) else None,
                volume=int(row.get("volume")) if pd.notna(row.get("volume")) else None,
                open_interest=int(row.get("openInterest")) if pd.notna(row.get("openInterest")) else None,
                implied_volatility=float(row.get("impliedVolatility"))
                if pd.notna(row.get("impliedVolatility"))
                else None,
                in_the_money=bool(row.get("inTheMoney")) if pd.notna(row.get("inTheMoney")) else None,
                last_trade_at=(row["lastTradeDate"].to_pydatetime()
                               if pd.notna(row.get("lastTradeDate")) and hasattr(row["lastTradeDate"], "to_pydatetime")
                               else None),
            )

        calls = [row_to_contract(row) for _, row in chain.calls.iterrows()]
        puts = [row_to_contract(row) for _, row in chain.puts.iterrows()]
        return OptionsChain(ticker=symbol, expiration=selected, calls=calls, puts=puts)
