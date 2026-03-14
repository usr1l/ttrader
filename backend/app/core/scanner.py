import logging
from datetime import datetime

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.aggregator import SignalAggregator
from app.core.position_sizer import PositionSizer
from app.data.history_store import HistoryStore
from app.data.provider import DataProvider
from app.models.db import BacktestRun, ScanResult, Signal, StrategyConfig, Watchlist
from app.models.schemas import AggregatedSignal, ScannerRunResponse, SignalBase
from app.strategies.registry import StrategyRegistry

logger = logging.getLogger(__name__)


class MarketScanner:
    def __init__(
        self,
        provider: DataProvider,
        registry: StrategyRegistry,
        aggregator: SignalAggregator,
        position_sizer: PositionSizer,
    ) -> None:
        self.provider = provider
        self.history_store = HistoryStore(provider=provider)
        self.registry = registry
        self.aggregator = aggregator
        self.position_sizer = position_sizer

    async def run_scan(self, db: Session, scan_type: str = "manual") -> ScannerRunResponse:
        self.registry.ensure_defaults(db)
        tickers = self._load_tickers(db)
        movers: list[str] = []
        generated_signals = 0
        aggregated_signals: list[dict] = []

        weights = {
            row.name: row.weight for row in db.query(StrategyConfig).filter(StrategyConfig.enabled.is_(True)).all()
        }

        for ticker in tickers:
            quote = await self.provider.get_quote(ticker)
            if quote.previous_close <= 0:
                continue
            gap_pct = abs((quote.price - quote.previous_close) / quote.previous_close) * 100.0
            if gap_pct < 1.0 and quote.volume < 100_000:
                continue
            movers.append(ticker)

            history = await self.history_store.get_or_fetch_history(
                db=db, ticker=ticker, period="1mo", interval="15m"
            )
            strategy_signals: list[SignalBase] = []
            for strategy in self.registry.all():
                signal = await strategy.analyze(ticker=ticker, data=history, options_data=None)
                if signal:
                    strategy_signals.append(signal)
                    db.add(
                        Signal(
                            ticker=signal.ticker,
                            strategy_name=signal.strategy_name,
                            direction=signal.direction,
                            confidence=signal.confidence,
                            entry_price=signal.entry_price,
                            target_price=signal.target_price,
                            stop_loss=signal.stop_loss,
                            timeframe=signal.timeframe,
                            metadata_json=signal.metadata,
                        )
                    )
                    generated_signals += 1

            if strategy_signals:
                aggregated = self.aggregator.aggregate(ticker=ticker, signals=strategy_signals, strategy_weights=weights)
                self._apply_sizing(db, aggregated)
                aggregated_signals.append(aggregated.model_dump())

        db.add(
            ScanResult(
                scan_type=scan_type,
                scan_time=datetime.utcnow(),
                results={"movers": movers, "aggregated_signals": aggregated_signals},
                signals_generated=generated_signals,
            )
        )
        db.commit()

        return ScannerRunResponse(
            scan_type=scan_type,
            scanned_count=len(tickers),
            generated_signals=generated_signals,
            movers=movers,
        )

    def _load_tickers(self, db: Session) -> list[str]:
        rows = db.query(Watchlist).filter(Watchlist.active.is_(True)).all()
        if rows:
            return [row.ticker.upper() for row in rows]
        return ["SPY", "QQQ", "AAPL", "TSLA", "NVDA", "MSFT", "AMZN"]

    def _apply_sizing(self, db: Session, aggregated: AggregatedSignal) -> None:
        if not aggregated.contributing_signals:
            return
        main = aggregated.contributing_signals[0]
        backtest_win_rate = 0.5
        avg_win = 2.0
        avg_loss = 1.0
        strategy_cfg = (
            db.query(StrategyConfig).filter(StrategyConfig.name == main.strategy_name).first()
        )
        if strategy_cfg and strategy_cfg.backtest_win_rate > 0:
            backtest_win_rate = strategy_cfg.backtest_win_rate
        else:
            logger.warning(
                "Strategy %s has no calibrated backtest win rate; using fallback 0.5",
                main.strategy_name,
            )

        latest_run = (
            db.query(BacktestRun)
            .filter(
                BacktestRun.strategy_name == main.strategy_name,
                BacktestRun.ticker == aggregated.ticker,
            )
            .order_by(desc(BacktestRun.created_at))
            .first()
        )
        if latest_run:
            avg_win = latest_run.avg_win if latest_run.avg_win > 0 else avg_win
            avg_loss = latest_run.avg_loss if latest_run.avg_loss > 0 else avg_loss

        sizing = self.position_sizer.size_position(
            portfolio_value=25_000.0,
            entry_price=main.entry_price,
            target_price=main.target_price,
            stop_loss=main.stop_loss,
            confidence_score=aggregated.overall_score,
            backtest_win_rate=backtest_win_rate,
            avg_win=avg_win,
            avg_loss=avg_loss,
        )
        aggregated.suggested_lot_size = sizing.recommended_shares
        aggregated.estimated_success_pct = sizing.estimated_success_pct
