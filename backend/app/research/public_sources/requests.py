"""Bounded source requests. Public cache identifiers never contain credentials."""
from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time, timedelta
from email.utils import parsedate_to_datetime
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request
from zoneinfo import ZoneInfo

import httpx

from app.config import get_settings
from app.market_structure.parsers import FINRA_INTEREST, FINRA_VOLUME, SEC_INDEX
from app.research.collection_types import Artifact, Batch, SourceFailure

NY = ZoneInfo("America/New_York")
SEC_TICKERS = "https://www.sec.gov/files/company_tickers.json"
SEC_DATA = "https://data.sec.gov"
FED = "https://www.federalreserve.gov"
SERIES = {"DFF": "percent", "DGS10": "percent", "CPIAUCSL": "index 1982-84=100", "UNRATE": "percent"}
MAX_BYTES = 48 * 1024 * 1024
PAGE_SIZE = 1000


def today():
    return datetime.now(NY).date()


def yahoo_symbol(ticker):
    return ticker.upper().replace(".", "-")


def interest_start(batch):
    # The current run must pick up delayed reports for earlier settlement dates.
    return batch.start - timedelta(days=45) if batch.lane == "current" else batch.start


def request_for(b: Batch):
    """Return the public URL and an optional JSON POST payload."""
    d = b.dataset
    if d in ("daily_prices", "minute_prices"):
        if b.interval not in ("1d", "1m", "5m"):
            raise ValueError("Unsupported chart interval")
        params = {"period1": int(datetime.combine(b.start, time(), NY).timestamp()),
                  "period2": int(datetime.combine(b.end + timedelta(days=1), time(), NY).timestamp()),
                  "interval": b.interval, "events": "div,splits,capitalGains", "includePrePost": "false"}
        return f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_symbol(b.symbol)}?{urlencode(params)}", None
    if d == "short_interest":
        return FINRA_INTEREST, {"limit": 500, "compareFilters": [
            {"compareType": "EQUAL", "fieldName": "symbolCode", "fieldValue": b.symbol}],
            "dateRangeFilters": [{"fieldName": "settlementDate", "startDate": str(interest_start(b)), "endDate": str(b.end)}]}
    if d == "short_volume":
        return f"{FINRA_VOLUME}CNMSshvol{b.start:%Y%m%d}.txt", None
    if d == "fails":
        if b.detail:
            if not re.fullmatch(r"https://www\.sec\.gov/[\w/.-]+/cnsfails\d{6}[ab]\.zip", b.detail):
                raise ValueError("Unexpected SEC archive URL")
            return b.detail, None
        return SEC_INDEX, None
    if d == "options":
        url = f"https://query2.finance.yahoo.com/v7/finance/options/{yahoo_symbol(b.symbol)}"
        if b.detail:
            expiration = date.fromisoformat(b.detail)
            url += f"?date={int(datetime.combine(expiration, time(), UTC).timestamp())}"
        return url, None
    if d == "flex":
        if b.detail == "ESS":
            return f"https://marketdata.theocc.com/ess-reports?reportDate={b.start:%Y%m%d}", None
        typ = b.detail or "OI"
        if typ not in {"PR", "OI"}:
            raise ValueError("Invalid FLEX report type")
        return f"https://marketdata.theocc.com/flex-reports?reportType={typ}&optionType=E&reportDate={b.start:%Y%m%d}", None
    if d == "filings":
        if not b.detail:
            return SEC_TICKERS, None
        kind, cik, *rest = b.detail.split(":")
        if not re.fullmatch(r"\d{10}", cik):
            raise ValueError("Invalid issuer identifier")
        if kind == "submissions" and not rest:
            return f"{SEC_DATA}/submissions/CIK{cik}.json", None
        if kind == "facts" and not rest:
            return f"{SEC_DATA}/api/xbrl/companyfacts/CIK{cik}.json", None
        if kind == "archive" and len(rest) == 1 and re.fullmatch(rf"CIK{cik}-submissions-\d+\.json", rest[0]):
            return f"{SEC_DATA}/submissions/{rest[0]}", None
        raise ValueError("Invalid EDGAR resource")
    if d == "fed":
        if b.detail:
            if not re.fullmatch(r"/newsevents/pressreleases/monetary\d{8}[a-z]1?\.htm", b.detail):
                raise ValueError("Invalid Fed statement path")
            return FED + b.detail, None
        path = (f"fomchistorical{b.start.year}.htm" if today().year - b.start.year >= 6 else "fomccalendars.htm")
        return f"{FED}/monetarypolicy/{path}", None
    if d == "macro":
        series, offset = (b.detail or "DFF:0").split(":")
        if series not in SERIES or not offset.isdecimal() or int(offset) > 1_000_000:
            raise ValueError("Invalid ALFRED page")
        # A current vintage can revise data from many previous periods.
        first = date(2019, 1, 1) if b.lane == "current" else b.start
        params = dict(series_id=series, file_type="json", observation_start=first, observation_end=b.end,
                      realtime_start="1776-07-04", realtime_end="9999-12-31",
                      output_type=1, limit=PAGE_SIZE, offset=int(offset))
        return "https://api.stlouisfed.org/fred/series/observations?" + urlencode(params), None
    raise ValueError("Unsupported research source")


def artifact_key(b):
    url, body = request_for(b)
    # Current-only option chains have no historical date in their provider URL.
    if b.dataset == "options":
        return f"{b.start.isoformat()} {url}"
    return url if body is None else url + " " + json.dumps(body, sort_keys=True, separators=(",", ":"))


def artifact_ttl(b):
    if b.dataset in ("options", "minute_prices") or (b.dataset == "daily_prices" and b.lane == "current"):
        return timedelta(minutes=1)
    return timedelta(hours=12)


def failure_for_status(status, b, retry=None):
    if status in (401, 403) and b.dataset == "macro":
        return SourceFailure("setup", "FRED rejected the configured API key")
    if status == 404:
        if b.end >= today() - timedelta(days=35):
            return SourceFailure("pending", "Provider has not posted the requested resource", retry or 14400)
        return SourceFailure("gap", "Provider has no resource for the requested range")
    if status in (400, 422):
        return SourceFailure("gap", f"Provider rejected this source range (HTTP {status})")
    return SourceFailure("retry", f"Source returned HTTP {status}", retry or (3600 if status in (403, 429) else None))


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _fred(url, key, b):
    # V1 requires a query credential. This private transport avoids HTTP client
    # URL logging and refuses redirects. Only the public URL gets archived.
    try:
        with build_opener(_NoRedirect()).open(Request(url + "&" + urlencode({"api_key": key})), timeout=25) as response:
            data = response.read(MAX_BYTES + 1)
    except HTTPError as exc:
        if exc.code == 400:
            reason = exc.read(2048).decode(errors="replace").lower()
            if "api_key" in reason or "api key" in reason:
                raise SourceFailure("setup", "FRED rejected the configured API key") from None
        raise failure_for_status(exc.code, b, _retry_after(exc.headers.get("Retry-After"))) from None
    except (OSError, URLError):
        raise SourceFailure("retry", "FRED connection failed") from None
    if len(data) > MAX_BYTES:
        raise SourceFailure("gap", "FRED response exceeded the bounded page size")
    return data


def _options(url, ticker):
    # Use the installed provider's cookie/crumb negotiation but archive its
    # original response bytes before yfinance converts missing fields to floats.
    import yfinance as yf
    try:
        response = yf.Ticker(yahoo_symbol(ticker))._data.get(url=url, timeout=20)
    except Exception:
        raise SourceFailure("retry", "Yahoo options connection or session unavailable") from None
    return response.status_code, response.content


def _retry_after(value):
    if not value:
        return None
    if value.isdecimal():
        return int(value)
    try:
        return max(1, int((parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds()))
    except (ValueError, TypeError):
        return None


async def fetch_batch(b):
    url, body = request_for(b)
    if b.dataset == "options" and b.start != today():
        raise SourceFailure("gap", "Historical chains require prior captures or a licensed archive")
    if b.dataset == "macro":
        key = get_settings().fred_api_key
        if not key:
            raise SourceFailure("setup", "Set FRED_API_KEY to collect FRED and ALFRED vintages")
        raw = await asyncio.to_thread(_fred, url, key, b)
        return Artifact(raw, url, "application/json")
    if b.dataset == "options":
        status, raw = await asyncio.to_thread(_options, url, b.symbol)
        if status != 200:
            raise failure_for_status(status, b)
        if len(raw) > MAX_BYTES:
            raise SourceFailure("gap", "Option chain exceeded the source size limit")
        return Artifact(raw, url, "application/json")
    headers = {"User-Agent": get_settings().sec_user_agent if b.dataset in ("filings", "fails") else "TTrader/0.1 public research"}
    if body is not None:
        headers["Accept"] = "application/json"
    try:
        async with httpx.AsyncClient(timeout=25, headers=headers) as client:
            async with client.stream("GET" if body is None else "POST", url, json=body) as response:
                if response.status_code != 200:
                    raise failure_for_status(response.status_code, b, _retry_after(response.headers.get("Retry-After")))
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    content.extend(chunk)
                    if len(content) > MAX_BYTES:
                        raise SourceFailure("gap", "Source response exceeded the bounded download size")
                return Artifact(bytes(content), url, response.headers.get("content-type", "application/octet-stream").split(";")[0])
    except httpx.HTTPError:
        raise SourceFailure("retry", "Public source connection failed") from None
