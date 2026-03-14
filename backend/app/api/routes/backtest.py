from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.backtesting.engine import BacktestEngine
from app.data.factory import get_data_provider
from app.data.history_store import HistoryStore
from app.database import get_db
from app.models.db import BacktestRun, BacktestTrade, StrategyConfig, Watchlist
from app.models.schemas import (
    BacktestRequest,
    BacktestRunAllRequest,
    BacktestRunRead,
    BacktestTradeRead,
    CalibrateResponse,
    CalibratedWeight,
)
from app.strategies.registry import registry

router = APIRouter()

history_store = HistoryStore(provider=get_data_provider())
backtest_engine = BacktestEngine(history_store=history_store)


@router.post("/run", response_model=BacktestRunRead)
async def run_backtest(payload: BacktestRequest, db: Session = Depends(get_db)) -> BacktestRun:
    strategy = registry.get(payload.strategy_name)
    if not strategy:
        raise HTTPException(status_code=404, detail=f"Unknown strategy '{payload.strategy_name}'")
    return await backtest_engine.run_backtest(
        db=db,
        strategy=strategy,
        ticker=payload.ticker.upper(),
        period=payload.period,
        interval=payload.interval,
    )


@router.post("/run-all", response_model=list[BacktestRunRead])
async def run_all_backtests(payload: BacktestRunAllRequest, db: Session = Depends(get_db)) -> list[BacktestRun]:
    registry.ensure_defaults(db)
    tickers = _resolve_tickers(db=db, payload_tickers=payload.tickers)
    enabled_configs = db.query(StrategyConfig).filter(StrategyConfig.enabled.is_(True)).all()
    results: list[BacktestRun] = []
    for config in enabled_configs:
        strategy = registry.get(config.name)
        if not strategy:
            continue
        for ticker in tickers:
            run = await backtest_engine.run_backtest(
                db=db,
                strategy=strategy,
                ticker=ticker,
                period=payload.period,
                interval=payload.interval,
            )
            results.append(run)
    return results


@router.get("/results", response_model=list[BacktestRunRead])
def list_backtest_results(
    db: Session = Depends(get_db),
    strategy_name: str | None = Query(default=None),
    ticker: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[BacktestRun]:
    query = db.query(BacktestRun)
    if strategy_name:
        query = query.filter(BacktestRun.strategy_name == strategy_name)
    if ticker:
        query = query.filter(BacktestRun.ticker == ticker.upper())
    return query.order_by(desc(BacktestRun.created_at)).limit(limit).all()


@router.get("/results/{run_id}/trades", response_model=list[BacktestTradeRead])
def list_backtest_trades(run_id: int, db: Session = Depends(get_db)) -> list[BacktestTrade]:
    exists = db.query(BacktestRun).filter(BacktestRun.id == run_id).first()
    if not exists:
        raise HTTPException(status_code=404, detail="Backtest run not found")
    return db.query(BacktestTrade).filter(BacktestTrade.run_id == run_id).order_by(BacktestTrade.id.asc()).all()


@router.post("/calibrate", response_model=CalibrateResponse)
async def calibrate_weights(payload: BacktestRunAllRequest, db: Session = Depends(get_db)) -> CalibrateResponse:
    registry.ensure_defaults(db)
    tickers = _resolve_tickers(db=db, payload_tickers=payload.tickers) or ["SPY", "QQQ", "AAPL", "TSLA", "NVDA"]
    enabled_configs = db.query(StrategyConfig).filter(StrategyConfig.enabled.is_(True)).all()

    per_strategy_runs: dict[str, list[BacktestRun]] = {}
    for config in enabled_configs:
        strategy = registry.get(config.name)
        if not strategy:
            continue
        runs: list[BacktestRun] = []
        for ticker in tickers:
            run = await backtest_engine.run_backtest(
                db=db,
                strategy=strategy,
                ticker=ticker,
                period=payload.period,
                interval=payload.interval,
            )
            runs.append(run)
        per_strategy_runs[config.name] = runs

    raw_scores: dict[str, float] = {}
    for name, runs in per_strategy_runs.items():
        if not runs:
            raw_scores[name] = 0.0
            continue
        raw_scores[name] = sum(run.profit_factor * run.win_rate for run in runs) / len(runs)

    non_zero_scores = [score for score in raw_scores.values() if score > 0]
    mean_score = sum(non_zero_scores) / len(non_zero_scores) if non_zero_scores else 1.0
    updates: list[CalibratedWeight] = []
    now = datetime.utcnow()
    for config in enabled_configs:
        runs = per_strategy_runs.get(config.name, [])
        if not runs:
            continue
        old_weight = config.weight
        raw = raw_scores.get(config.name, 0.0)
        config.weight = raw / mean_score if mean_score > 0 else old_weight
        config.backtest_win_rate = sum(run.win_rate for run in runs) / len(runs)
        config.backtest_profit_factor = sum(run.profit_factor for run in runs) / len(runs)
        config.last_backtested = now
        db.add(config)
        updates.append(
            CalibratedWeight(
                strategy_name=config.name,
                old_weight=old_weight,
                new_weight=config.weight,
                avg_win_rate=config.backtest_win_rate,
                avg_profit_factor=config.backtest_profit_factor,
            )
        )
    db.commit()
    return CalibrateResponse(updated=updates)


def _resolve_tickers(db: Session, payload_tickers: list[str]) -> list[str]:
    if payload_tickers:
        return [item.upper() for item in payload_tickers if item.strip()]
    watchlist = db.query(Watchlist).filter(Watchlist.active.is_(True)).all()
    if watchlist:
        return [row.ticker.upper() for row in watchlist]
    return ["SPY", "QQQ", "AAPL", "TSLA", "NVDA"]
