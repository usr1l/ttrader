from fastapi import APIRouter

from app.api.routes import (
    backtest,
    collection,
    journal,
    llm,
    manual_imports,
    source_evidence,
    options,
    research,
    review,
    scanner,
    sentiment,
    signals,
    stocks,
    strategies,
    training,
    watchlist,
    ws,
)

api_router = APIRouter()
api_router.include_router(stocks.router, prefix="/stocks", tags=["stocks"])
api_router.include_router(watchlist.router, prefix="/watchlist", tags=["watchlist"])
api_router.include_router(options.router, prefix="/options", tags=["options"])
api_router.include_router(collection.router, prefix="/research", tags=["research collection"])
api_router.include_router(journal.router, prefix="/research", tags=["research journal"])
api_router.include_router(review.router, prefix="/research", tags=["research review"])
api_router.include_router(manual_imports.router, prefix="/research", tags=["evidence imports"])
api_router.include_router(source_evidence.router, prefix="/research", tags=["source evidence"])
api_router.include_router(research.router, prefix="/research", tags=["research"])
api_router.include_router(signals.router, prefix="/signals", tags=["signals"])
api_router.include_router(strategies.router, prefix="/strategies", tags=["strategies"])
api_router.include_router(training.router, prefix="/training", tags=["training"])
api_router.include_router(scanner.router, prefix="/scanner", tags=["scanner"])
api_router.include_router(backtest.router, prefix="/backtest", tags=["backtest"])
api_router.include_router(llm.router, prefix="/llm", tags=["llm"])
api_router.include_router(sentiment.router, prefix="/sentiment", tags=["sentiment"])
api_router.include_router(ws.router, tags=["ws"])
