from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Literal
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.data.factory import get_data_provider
from app.data.security_identifiers import get_security_identifier_service
from app.database import get_db
from app.models.schemas import PriceCandle, Quote, SecurityIdentifiers, StockForecastResponse, TickerInfo
from app.training.forecast import build_stock_forecast
from app.models.market_sessions import SessionHistory
from app.market_structure.parsers import symbol

router = APIRouter()


@router.get("/search", response_model=list[TickerInfo])
async def search_tickers(q: str = Query(..., min_length=1)) -> list[TickerInfo]:
    provider = get_data_provider()
    return await provider.search_ticker(q)


@router.get("/{ticker}/quote", response_model=Quote)
async def get_quote(ticker: str) -> Quote:
    provider = get_data_provider()
    return await provider.get_quote(ticker)


@router.get("/{ticker}/identifiers", response_model=SecurityIdentifiers)
async def get_identifiers(ticker: str) -> SecurityIdentifiers:
    return await get_security_identifier_service().get(ticker)


@router.get("/{ticker}/sessions", response_model=SessionHistory)
async def get_sessions(
    ticker: str, period: Literal["1d", "5d", "1mo"] = "5d",
    interval: Literal["1m", "2m", "5m", "15m", "30m", "1h"] = "5m",
) -> SessionHistory:
    if interval == "1m" and period == "1mo":
        raise HTTPException(422, "One-minute extended history supports 1d or 5d")
    try:
        ticker = symbol(ticker)
        return await get_data_provider().get_session_history(ticker, period, interval)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except NotImplementedError as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, "Extended-hours history is unavailable from the provider") from exc


@router.get("/{ticker}/history", response_model=list[PriceCandle])
async def get_history(
    ticker: str,
    period: str = Query("1mo"),
    interval: str = Query("15m"),
) -> list[PriceCandle]:
    provider = get_data_provider()
    history = await provider.get_history(ticker=ticker, period=period, interval=interval)
    if history.empty:
        return []
    timestamp_col = "Datetime" if "Datetime" in history.columns else "Date"
    candles: list[PriceCandle] = []
    for _, row in history.iterrows():
        ts = row.get(timestamp_col)
        if ts is None:
            ts = utc_now()
        candles.append(
            PriceCandle(
                timestamp=ts.to_pydatetime() if hasattr(ts, "to_pydatetime") else ts,
                open=float(row.get("Open", 0.0)),
                high=float(row.get("High", 0.0)),
                low=float(row.get("Low", 0.0)),
                close=float(row.get("Close", 0.0)),
                volume=int(row.get("Volume", 0)),
            )
        )
    return candles


@router.get("/{ticker}/forecast", response_model=StockForecastResponse)
async def get_forecast(ticker: str, db: Session = Depends(get_db)) -> StockForecastResponse:
    return await build_stock_forecast(db, ticker)


@router.get("/{ticker}/details")
async def get_stock_details(ticker: str, _: Session = Depends(get_db)) -> dict:
    provider = get_data_provider()
    quote = await provider.get_quote(ticker)
    return {
        "ticker": quote.ticker,
        "name": quote.ticker,
        "sector": "",
        "market_cap": None,
        "currency": "USD",
    }
