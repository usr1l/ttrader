from __future__ import annotations

from datetime import datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.config import get_settings
from app.market_structure.parsers import (
    FINRA_INTEREST, FINRA_VOLUME, SEC_INDEX, discover_fails_files,
    parse_fails_document, parse_short_interest, parse_short_volume,
)
from app.market_structure.store import ingest, record_error
from app.models.market_structure import ResearchImport
from app.models.research_schemas import RefreshRequest, RefreshResponse


async def refresh(db: Session, ticker: str, request: RefreshRequest) -> RefreshResponse:
    # A short-lived client also works in the scheduler's separate event loop.
    async with httpx.AsyncClient(timeout=30, follow_redirects=True, headers={"User-Agent": "TTrader/0.1"}) as client:
        results: list[dict] = []
        if "short_interest" in request.datasets:
            try:
                response = await client.post(FINRA_INTEREST, headers={"Accept": "application/json"}, json={
                    "limit": 5000,
                    "compareFilters": [{"compareType": "EQUAL", "fieldName": "symbolCode", "fieldValue": ticker}],
                })
                response.raise_for_status()
                payload = response.json()
                if isinstance(payload, list) and len(payload) >= 5000:
                    raise ValueError("FINRA result reached the limit; refusing incomplete history")
                rows = parse_short_interest(payload, ticker)
                coverage = (rows[0]["settlement_date"], rows[-1]["settlement_date"]) if rows else None
                results.append(ingest(db, ticker, "short_interest", FINRA_INTEREST, response.content, rows, coverage))
            except Exception as exc:
                results.append(record_error(db, ticker, "short_interest", FINRA_INTEREST, str(exc)))

        if "short_volume" in request.datasets:
            day = datetime.now(ZoneInfo("America/New_York")).date()
            # Include today; a not-yet-published file is explicitly unavailable.
            for _ in range(request.short_volume_days):
                while day.weekday() >= 5:
                    day -= timedelta(days=1)
                url = f"{FINRA_VOLUME}CNMSshvol{day:%Y%m%d}.txt"
                try:
                    response = await client.get(url)
                    response.raise_for_status()
                    rows = parse_short_volume(response.text, ticker, day)
                    results.append(ingest(db, ticker, "short_volume", url, response.content, rows, (day, day)))
                except Exception as exc:
                    results.append(record_error(db, ticker, "short_volume", url, str(exc)))
                    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in {403, 429}:
                        break
                day -= timedelta(days=1)

        if "fails" in request.datasets:
            url = SEC_INDEX
            try:
                headers = {"User-Agent": get_settings().sec_user_agent}
                response = await client.get(SEC_INDEX, headers=headers)
                response.raise_for_status()
                urls = discover_fails_files(response.text, request.fails_months)
                if not urls:
                    raise ValueError("No SEC archive links discovered. Import an original SEC ZIP below.")
                for url in reversed(urls):
                    last = db.scalar(select(ResearchImport).where(
                        ResearchImport.ticker == ticker, ResearchImport.dataset == "fails",
                        ResearchImport.source_url == url, ResearchImport.status == "ok",
                    ).order_by(ResearchImport.retrieved_at.desc()))
                    if last and last.retrieved_at > utc_now() - timedelta(hours=20):
                        continue
                    response = await client.get(url, headers=headers)
                    response.raise_for_status()
                    if response.url.scheme != "https" or response.url.host != "www.sec.gov":
                        raise ValueError("SEC download redirected outside the official source")
                    filename = urlparse(url).path.rsplit("/", 1)[-1]
                    document = parse_fails_document(response.content, filename, ticker)
                    if not document.settlement_days:
                        raise ValueError("SEC archive contains no settlement observations")
                    results.append(ingest(db, ticker, "fails", url, response.content,
                                          document.rows, document.coverage,
                                          verified_days=document.settlement_days if document.verified_complete else (),
                                          replace_complete=document.verified_complete))
            except Exception as exc:
                results.append(record_error(db, ticker, "fails", url, f"{exc}. Original SEC ZIP import is available."))
    return RefreshResponse(ticker=ticker, results=results)
