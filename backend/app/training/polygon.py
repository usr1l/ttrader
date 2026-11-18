from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Any, AsyncIterator
from urllib.parse import quote

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.common.http import get_http_client
from app.common.time import utc_now
from app.config import get_settings
from app.models.db import OptionContractReference, OptionsOHLCV


class PolygonEntitlementError(RuntimeError):
    """Raised when Polygon rejects an options-history request."""


@dataclass
class PolygonProviderStatus:
    provider: str
    configured: bool
    options_history_available: bool
    entitlement_status: str
    messages: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "configured": self.configured,
            "options_history_available": self.options_history_available,
            "entitlement_status": self.entitlement_status,
            "messages": self.messages,
        }


def polygon_status() -> PolygonProviderStatus:
    settings = get_settings()
    provider = (settings.options_history_provider or "").lower()
    configured = bool(settings.polygon_api_key)
    if provider != "polygon":
        return PolygonProviderStatus(
            provider=provider or "yfinance",
            configured=configured,
            options_history_available=False,
            entitlement_status="disabled",
            messages=["OPTIONS_HISTORY_PROVIDER is not polygon"],
        )
    if not configured:
        return PolygonProviderStatus(
            provider="polygon",
            configured=False,
            options_history_available=False,
            entitlement_status="missing_key",
            messages=["POLYGON_API_KEY is not configured"],
        )
    return PolygonProviderStatus(
        provider="polygon",
        configured=True,
        options_history_available=True,
        entitlement_status="unknown",
        messages=[],
    )


def _unix_ms_to_datetime(value: int | float | None) -> datetime:
    if value is None:
        raise ValueError("Polygon aggregate is missing its timestamp")
    return datetime.fromtimestamp(float(value) / 1000, tz=timezone.utc).replace(tzinfo=None)


def parse_contract_reference(raw: dict[str, Any], underlying: str) -> dict[str, Any]:
    contract_type = str(raw.get("contract_type") or raw.get("type") or "").lower()
    side = "put" if contract_type == "put" else "call"
    return {
        "ticker": underlying.upper(),
        "contract_symbol": str(raw.get("ticker") or raw.get("symbol") or ""),
        "expiration": str(raw.get("expiration_date") or ""),
        "strike": float(raw.get("strike_price") or 0.0),
        "side": side,
        "exercise_style": str(raw.get("exercise_style") or ""),
        "shares_per_contract": int(raw.get("shares_per_contract") or 100),
        "primary_exchange": str(raw.get("primary_exchange") or ""),
        "currency": str(raw.get("currency_name") or raw.get("currency") or "USD"),
        "active": bool(raw.get("active", True)),
        "raw_json": raw,
        "updated_at": utc_now(),
    }


def parse_snapshot_fields(raw: dict[str, Any] | None) -> dict[str, float | int | None]:
    result = raw or {}
    greeks = result.get("greeks") if isinstance(result.get("greeks"), dict) else {}
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    return {
        "open_interest": _optional_int(result.get("open_interest")),
        "iv": _optional_float(result.get("implied_volatility") or result.get("iv")),
        "delta": _optional_float(greeks.get("delta")),
        "gamma": _optional_float(greeks.get("gamma")),
        "theta": _optional_float(greeks.get("theta")),
        "vega": _optional_float(greeks.get("vega")),
        "strike": _optional_float(details.get("strike_price")),
    }


def parse_agg_bar(
    raw: dict[str, Any],
    *,
    ticker: str,
    contract_symbol: str,
    timeframe: str = "1d",
    snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        prices = {name: float(raw[field]) for name, field in
                  (("open", "o"), ("high", "h"), ("low", "l"), ("close", "c"))}
        volume = float(raw["v"])
        if not all(isfinite(price) and price >= 0 for price in prices.values()):
            raise ValueError("Invalid price")
        if not volume.is_integer() or volume < 0:
            raise ValueError("Invalid volume")
        timestamp = _unix_ms_to_datetime(raw["t"])
    except (KeyError, TypeError, ValueError, OverflowError, OSError) as exc:
        raise ValueError("Invalid or incomplete Polygon aggregate") from exc
    # A current chain snapshot has no measurement time matching a historical aggregate.
    return {
        "ticker": ticker.upper(),
        "contract_symbol": contract_symbol,
        "timestamp": timestamp,
        "timeframe": timeframe,
        **prices,
        "volume": int(volume),
        "vwap": _optional_float(raw.get("vw")),
        "transactions": _optional_int(raw.get("n")),
        "open_interest": None,
        "iv": None,
        "delta": None,
        "gamma": None,
        "theta": None,
        "vega": None,
        "raw_json": {"bar": raw, **({"undated_snapshot": snapshot} if snapshot else {})},
    }


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class PolygonOptionsHistoryProvider:
    base_url = "https://api.polygon.io"

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or get_settings().polygon_api_key

    def status(self) -> PolygonProviderStatus:
        return polygon_status()

    async def _get(self, url: str, params: dict[str, Any] | None = None) -> httpx.Response:
        target = httpx.URL(url)
        if (target.scheme != "https" or target.host not in {"api.polygon.io", "api.massive.com"}
                or target.port not in (None, 443) or target.userinfo):
            raise ValueError("Unexpected Polygon API origin")
        # The provider cursor is already encoded in a continuation URL.
        if "apiKey" in target.params:
            target = target.copy_remove_param("apiKey")
        return await get_http_client().get(target, params=params, follow_redirects=False,
                                           headers={"Authorization": f"Bearer {self.api_key}"})

    async def _results(self, url: str, params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        pages = set()
        query: dict[str, Any] | None = params
        while url:
            if url in pages:
                raise ValueError("Polygon repeated a results page")
            pages.add(url)
            resp = await self._get(url, query)
            if resp.status_code in {401, 403}:
                raise PolygonEntitlementError(f"Polygon returned HTTP {resp.status_code}")
            resp.raise_for_status()
            body = resp.json()
            for item in body.get("results") or []:
                yield item
            url = body.get("next_url") or ""
            query = None

    async def fetch_contracts(
        self,
        ticker: str,
        *,
        expiration_gte: str,
        expiration_lte: str,
        limit: int = 1000,
        include_expired: bool = True,
    ) -> list[dict[str, Any]]:
        if not self.api_key:
            raise PolygonEntitlementError("POLYGON_API_KEY is not configured")
        rows: list[dict[str, Any]] = []
        seen: set[str] = set()
        expired_values = [False, True] if include_expired else [False]
        for expired in expired_values:
            params = {
                "underlying_ticker": ticker.upper(),
                "expiration_date.gte": expiration_gte,
                "expiration_date.lte": expiration_lte,
                "expired": str(expired).lower(),
                "limit": min(limit, 1000),
            }
            url = f"{self.base_url}/v3/reference/options/contracts"
            async for item in self._results(url, params):
                symbol = str(item.get("ticker") or item.get("symbol") or "")
                if symbol and symbol in seen:
                    continue
                if symbol:
                    seen.add(symbol)
                rows.append(item)
        return rows

    async def fetch_option_bars(
        self,
        contract_symbol: str,
        *,
        start: str,
        end: str,
        multiplier: int = 1,
        timespan: str = "day",
    ) -> list[dict[str, Any]]:
        if not self.api_key:
            raise PolygonEntitlementError("POLYGON_API_KEY is not configured")
        encoded = quote(contract_symbol, safe="")
        url = (
            f"{self.base_url}/v2/aggs/ticker/{encoded}/range/"
            f"{multiplier}/{timespan}/{start}/{end}"
        )
        params = {
            "adjusted": "true",
            "sort": "asc",
            "limit": 50000,
        }
        return [item async for item in self._results(url, params)]

    async def fetch_snapshot(self, ticker: str, contract_symbol: str) -> dict[str, Any] | None:
        if not self.api_key:
            return None
        encoded_contract = quote(contract_symbol, safe="")
        url = f"{self.base_url}/v3/snapshot/options/{ticker.upper()}/{encoded_contract}"
        resp = await self._get(url)
        if resp.status_code in {401, 403, 404}:
            return None
        resp.raise_for_status()
        body = resp.json()
        result = body.get("results")
        return result if isinstance(result, dict) else None


def persist_contract_references(
    db: Session,
    ticker: str,
    contracts: list[dict[str, Any]],
) -> int:
    inserted = 0
    for raw in contracts:
        values = parse_contract_reference(raw, ticker)
        if not values["contract_symbol"]:
            continue
        existing = (
            db.query(OptionContractReference)
            .filter(OptionContractReference.contract_symbol == values["contract_symbol"])
            .one_or_none()
        )
        if existing:
            for key, value in values.items():
                setattr(existing, key, value)
            continue
        db.add(OptionContractReference(**values))
        inserted += 1
    db.commit()
    return inserted


def persist_option_bars(db: Session, rows: list[dict[str, Any]]) -> int:
    inserted = 0
    for values in rows:
        try:
            with db.begin_nested():
                db.add(OptionsOHLCV(**values))
                db.flush()
            inserted += 1
        except IntegrityError:
            continue
    db.commit()
    return inserted
