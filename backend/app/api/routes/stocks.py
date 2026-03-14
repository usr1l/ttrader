from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.data.factory import get_data_provider
from app.database import get_db
from app.models.schemas import PriceCandle, Quote, TickerInfo

router = APIRouter()


@router.get("/search", response_model=list[TickerInfo])
async def search_tickers(q: str = Query(..., min_length=1)) -> list[TickerInfo]:
    provider = get_data_provider()
    return await provider.search_ticker(q)


@router.get("/{ticker}/quote", response_model=Quote)
async def get_quote(ticker: str) -> Quote:
    provider = get_data_provider()
    return await provider.get_quote(ticker)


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
            ts = datetime.utcnow()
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
