from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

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
        return utc_now()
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
    snap = parse_snapshot_fields(snapshot)
    return {
        "ticker": ticker.upper(),
        "contract_symbol": contract_symbol,
        "timestamp": _unix_ms_to_datetime(raw.get("t")),
        "timeframe": timeframe,
        "open": float(raw.get("o") or 0.0),
        "high": float(raw.get("h") or 0.0),
        "low": float(raw.get("l") or 0.0),
        "close": float(raw.get("c") or 0.0),
        "volume": int(raw.get("v") or 0),
        "vwap": _optional_float(raw.get("vw")),
        "transactions": _optional_int(raw.get("n")),
        "open_interest": snap["open_interest"],
        "iv": snap["iv"],
        "delta": snap["delta"],
        "gamma": snap["gamma"],
        "theta": snap["theta"],
        "vega": snap["vega"],
        "raw_json": {"bar": raw, "snapshot": snapshot or {}},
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
            params: dict[str, Any] = {
                "underlying_ticker": ticker.upper(),
                "expiration_date.gte": expiration_gte,
                "expiration_date.lte": expiration_lte,
                "expired": str(expired).lower(),
                "limit": min(limit, 1000),
                "apiKey": self.api_key,
            }
            url = f"{self.base_url}/v3/reference/options/contracts"
            client = get_http_client()
            while url:
                resp = await client.get(url, params=params)
                params = {}
                if resp.status_code in {401, 403}:
                    raise PolygonEntitlementError(resp.text[:300])
                resp.raise_for_status()
                body = resp.json()
                for item in list(body.get("results") or []):
                    symbol = str(item.get("ticker") or item.get("symbol") or "")
                    if symbol and symbol in seen:
                        continue
                    if symbol:
                        seen.add(symbol)
                    rows.append(item)
                next_url = body.get("next_url")
                if next_url:
                    separator = "&" if "?" in next_url else "?"
                    url = f"{next_url}{separator}apiKey={quote(self.api_key)}"
                else:
                    url = ""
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
            "apiKey": self.api_key,
        }
        resp = await get_http_client().get(url, params=params)
        if resp.status_code in {401, 403}:
            raise PolygonEntitlementError(resp.text[:300])
        resp.raise_for_status()
        body = resp.json()
        return list(body.get("results") or [])

    async def fetch_snapshot(self, ticker: str, contract_symbol: str) -> dict[str, Any] | None:
        if not self.api_key:
            return None
        encoded_contract = quote(contract_symbol, safe="")
        url = f"{self.base_url}/v3/snapshot/options/{ticker.upper()}/{encoded_contract}"
        resp = await get_http_client().get(url, params={"apiKey": self.api_key})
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
