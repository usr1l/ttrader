from fastapi import APIRouter

from app.api.routes import (
    backtest,
    llm,
    options,
    scanner,
    sentiment,
    signals,
    stocks,
    strategies,
    watchlist,
    ws,
)

api_router = APIRouter()
api_router.include_router(stocks.router, prefix="/stocks", tags=["stocks"])
api_router.include_router(watchlist.router, prefix="/watchlist", tags=["watchlist"])
api_router.include_router(options.router, prefix="/options", tags=["options"])
api_router.include_router(signals.router, prefix="/signals", tags=["signals"])
api_router.include_router(strategies.router, prefix="/strategies", tags=["strategies"])
api_router.include_router(scanner.router, prefix="/scanner", tags=["scanner"])
api_router.include_router(backtest.router, prefix="/backtest", tags=["backtest"])
api_router.include_router(llm.router, prefix="/llm", tags=["llm"])
api_router.include_router(sentiment.router, prefix="/sentiment", tags=["sentiment"])
api_router.include_router(ws.router, tags=["ws"])
