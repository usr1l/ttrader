from __future__ import annotations

import asyncio
from functools import lru_cache
from typing import Any

import yfinance as yf

from app.common.http import get_http_client
from app.data.cache import TTLCache
from app.models.schemas import SecurityIdentifiers


SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
OPENFIGI_MAPPING_URL = "https://api.openfigi.com/v3/mapping"


class SecurityIdentifierService:
    def __init__(self) -> None:
        self.cache = TTLCache(ttl_seconds=6 * 60 * 60)

    async def get(self, ticker: str) -> SecurityIdentifiers:
        symbol = ticker.upper().strip()
        cached = self.cache.get(symbol)
        if cached is not None:
            return cached

        yahoo_result, sec_result, figi_result = await asyncio.gather(
            asyncio.to_thread(_fetch_yahoo_profile, symbol),
            self._fetch_sec_cik(symbol),
            self._fetch_figi(symbol),
            return_exceptions=True,
        )

        yahoo = yahoo_result if isinstance(yahoo_result, dict) else {}
        cik = sec_result if isinstance(sec_result, str) else None
        figi_data = figi_result if isinstance(figi_result, dict) else {}
        sources: list[str] = []
        if yahoo:
            sources.append("Yahoo Finance")
        if cik:
            sources.append("SEC")
        if figi_data:
            sources.append("OpenFIGI")

        identifiers = SecurityIdentifiers(
            ticker=symbol,
            name=_text(yahoo.get("longName") or yahoo.get("shortName") or figi_data.get("name")),
            exchange=_text(yahoo.get("fullExchangeName") or yahoo.get("exchange")),
            currency=_text(yahoo.get("currency")),
            country=_text(yahoo.get("country")),
            sector=_text(yahoo.get("sector")),
            security_type=_text(
                figi_data.get("securityType2") or yahoo.get("typeDisp") or yahoo.get("quoteType")
            ),
            cik=cik,
            isin=_identifier(yahoo.get("isin")),
            figi=_identifier(figi_data.get("compositeFIGI") or figi_data.get("figi")),
            sources=sources,
        )
        self.cache.set(symbol, identifiers)
        return identifiers

    async def _fetch_sec_cik(self, ticker: str) -> str | None:
        response = await get_http_client().get(
            SEC_TICKERS_URL,
            headers={"Accept": "application/json"},
        )
        response.raise_for_status()
        return _find_sec_cik(response.json(), ticker)

    async def _fetch_figi(self, ticker: str) -> dict[str, Any]:
        response = await get_http_client().post(
            OPENFIGI_MAPPING_URL,
            json=[
                {
                    "idType": "TICKER",
                    "idValue": ticker,
                    "exchCode": "US",
                    "marketSecDes": "Equity",
                }
            ],
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        response.raise_for_status()
        return _select_figi(response.json(), ticker)


def _fetch_yahoo_profile(ticker: str) -> dict[str, Any]:
    security = yf.Ticker(ticker)
    info = dict(security.get_info() or {})
    try:
        info["isin"] = security.isin
    except Exception:
        info["isin"] = None
    return info


def _find_sec_cik(payload: Any, ticker: str) -> str | None:
    rows = payload.values() if isinstance(payload, dict) else []
    for row in rows:
        if not isinstance(row, dict) or str(row.get("ticker", "")).upper() != ticker.upper():
            continue
        cik = row.get("cik_str")
        if cik is not None and str(cik).isdigit():
            return str(cik).zfill(10)
    return None


def _select_figi(payload: Any, ticker: str) -> dict[str, Any]:
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        return {}
    rows = payload[0].get("data")
    if not isinstance(rows, list):
        return {}
    exact = [
        row
        for row in rows
        if isinstance(row, dict) and str(row.get("ticker", "")).upper() == ticker.upper()
    ]
    if not exact:
        return {}
    return next(
        (row for row in exact if row.get("securityType2") == "Common Stock"),
        exact[0],
    )


def _text(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _identifier(value: Any) -> str | None:
    text = _text(value)
    return text if text and text not in {"-", "N/A", "None"} else None


@lru_cache
def get_security_identifier_service() -> SecurityIdentifierService:
    return SecurityIdentifierService()
