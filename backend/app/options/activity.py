"""Timestamped free-provider snapshots. Retrieval time is not a quote time."""
from __future__ import annotations

from app.common.time import utc_now
from app.data.cache import TTLCache
from app.data.factory import get_data_provider
from app.models.schemas import OptionContract, OptionsChain
from pydantic import BaseModel
from datetime import datetime


class OptionsActivity(BaseModel):
    ticker: str
    expiration: str
    calls: list[OptionContract]
    puts: list[OptionContract]
    retrieved_at: datetime
    source: str
    delay: str = "unknown"
    is_live: bool = False
    open_interest_date: str | None = None
    call_volume: int | None
    put_volume: int | None
    put_call_ratio: float | None
    contracts_with_volume: int
    contract_count: int
    notes: list[str]


_cache = TTLCache(ttl_seconds=60)


def summarize(chain: OptionsChain, source: str) -> OptionsActivity:
    calls = [x.volume for x in chain.calls if x.volume is not None]
    puts = [x.volume for x in chain.puts if x.volume is not None]
    call_volume = sum(calls) if calls else None
    put_volume = sum(puts) if puts else None
    return OptionsActivity(
        ticker=chain.ticker, expiration=chain.expiration,
        calls=chain.calls, puts=chain.puts,
        retrieved_at=utc_now(), source=source,
        call_volume=call_volume, put_volume=put_volume,
        put_call_ratio=put_volume / call_volume if put_volume is not None and call_volume else None,
        contracts_with_volume=len(calls) + len(puts), contract_count=len(chain.calls) + len(chain.puts),
        notes=[
            "Snapshot from the free provider; source delay and quote timestamps are unavailable. This is not a live feed.",
            "Volume totals cover the selected expiration and contracts with reported volume only, in contracts rather than shares.",
            "Last-trade timestamps describe trades, not the age of bid/ask quotes. Open interest has no supplied reference date.",
            "Call/put volume and volume/OI alone do not establish trade direction, opening positions or sweep activity.",
        ],
    )


async def options_activity(ticker: str, expiration: str | None) -> OptionsActivity:
    key = (ticker, expiration)
    cached = _cache.get(key)
    if cached is not None:
        return cached
    provider = get_data_provider()
    chain = await provider.get_options_chain(ticker, expiration)
    result = summarize(chain, type(provider).__name__)
    _cache.set(key, result)
    return result
