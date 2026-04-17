from __future__ import annotations

from datetime import datetime
from math import sqrt
from statistics import mean
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.data.history_store import HistoryStore
from app.models.db import BacktestRun, BacktestTrade
from app.models.schemas import BacktestResult
from app.strategies.base import BaseStrategy


class BacktestEngine:
    def __init__(self, history_store: HistoryStore):
        self.history_store = history_store

    async def run_backtest(
        self,
        db: Session,
        strategy: BaseStrategy,
        ticker: str,
        period: str = "6mo",
        interval: str = "1d",
        lookback: int = 60,
        max_hold_bars: int = 15,
    ) -> BacktestRun:
        bars = await self.history_store.get_or_fetch_history(
            db=db,
            ticker=ticker.upper(),
            period=period,
            interval=interval,
        )
        if bars.empty:
            return self._persist_empty_run(
                db=db, strategy_name=strategy.name, ticker=ticker.upper(), period=period, interval=interval
            )

        bars = self._normalize_bars(bars)
        trades = await self._simulate_trades(
            strategy=strategy,
            ticker=ticker.upper(),
            bars=bars,
            lookback=min(max(5, lookback), max(5, len(bars) - 1)),
            max_hold_bars=max_hold_bars,
        )
        metrics = self._compute_metrics(trades)
        run = BacktestRun(
            strategy_name=strategy.name,
            ticker=ticker.upper(),
            period=period,
            interval=interval,
            total_trades=metrics["total_trades"],
            wins=metrics["wins"],
            losses=metrics["losses"],
            win_rate=metrics["win_rate"],
            profit_factor=metrics["profit_factor"],
            avg_return_pct=metrics["avg_return_pct"],
            avg_win=metrics["avg_win"],
            avg_loss=metrics["avg_loss"],
            max_drawdown_pct=metrics["max_drawdown_pct"],
            sharpe_ratio=metrics["sharpe_ratio"],
            total_return_pct=metrics["total_return_pct"],
            created_at=utc_now(),
        )
        db.add(run)
        db.commit()
        db.refresh(run)

        trade_rows = [
            BacktestTrade(
                run_id=run.id,
                ticker=ticker.upper(),
                direction=trade["direction"],
                entry_price=trade["entry_price"],
                exit_price=trade["exit_price"],
                target_price=trade["target_price"],
                stop_loss=trade["stop_loss"],
                return_pct=trade["return_pct"],
                bars_held=trade["bars_held"],
                exit_reason=trade["exit_reason"],
                entry_time=trade["entry_time"],
                exit_time=trade["exit_time"],
            )
            for trade in trades
        ]
        if trade_rows:
            db.add_all(trade_rows)
            db.commit()

        return run

    async def run_backtest_result(
        self, db: Session, strategy: BaseStrategy, ticker: str, period: str = "6mo", interval: str = "1d"
    ) -> BacktestResult:
        run = await self.run_backtest(db=db, strategy=strategy, ticker=ticker, period=period, interval=interval)
        return BacktestResult(
            strategy_name=run.strategy_name,
            ticker=run.ticker,
            total_trades=run.total_trades,
            wins=run.wins,
            losses=run.losses,
            win_rate=run.win_rate,
            profit_factor=run.profit_factor,
            avg_return_pct=run.avg_return_pct,
            avg_win=run.avg_win,
            avg_loss=run.avg_loss,
            max_drawdown_pct=run.max_drawdown_pct,
            sharpe_ratio=run.sharpe_ratio,
            total_return_pct=run.total_return_pct,
        )

    async def _simulate_trades(
        self,
        strategy: BaseStrategy,
        ticker: str,
        bars: pd.DataFrame,
        lookback: int,
        max_hold_bars: int,
    ) -> list[dict[str, Any]]:
        trades: list[dict[str, Any]] = []
        in_position: dict[str, Any] | None = None

        for i in range(lookback, len(bars)):
            window = bars.iloc[: i + 1]
            current = bars.iloc[i]

            if in_position is None:
                signal = await strategy.analyze(ticker=ticker, data=window, options_data=None)
                if signal and signal.direction in {"LONG", "SHORT"}:
                    in_position = {
                        "direction": signal.direction,
                        "entry_price": float(signal.entry_price),
                        "target_price": float(signal.target_price),
                        "stop_loss": float(signal.stop_loss),
                        "entry_idx": i,
                        "entry_time": self._coerce_datetime(current["Datetime"]),
                    }
                continue

            direction = in_position["direction"]
            entry_price = in_position["entry_price"]
            target_price = in_position["target_price"]
            stop_loss = in_position["stop_loss"]
            high = float(current["High"])
            low = float(current["Low"])
            close = float(current["Close"])
            bars_held = i - int(in_position["entry_idx"])

            exit_price: float | None = None
            exit_reason: str | None = None
            if direction == "LONG":
                if low <= stop_loss:
                    exit_price = stop_loss
                    exit_reason = "stop"
                elif high >= target_price:
                    exit_price = target_price
                    exit_reason = "target"
            else:
                if high >= stop_loss:
                    exit_price = stop_loss
                    exit_reason = "stop"
                elif low <= target_price:
                    exit_price = target_price
                    exit_reason = "target"

            if exit_price is None and bars_held >= max_hold_bars:
                exit_price = close
                exit_reason = "timeout"

            if exit_price is None:
                continue

            if direction == "LONG":
                return_pct = ((exit_price - entry_price) / entry_price) * 100 if entry_price else 0.0
            else:
                return_pct = ((entry_price - exit_price) / entry_price) * 100 if entry_price else 0.0

            trades.append(
                {
                    "direction": direction,
                    "entry_price": entry_price,
                    "exit_price": float(exit_price),
                    "target_price": target_price,
                    "stop_loss": stop_loss,
                    "return_pct": float(return_pct),
                    "bars_held": bars_held,
                    "exit_reason": exit_reason,
                    "entry_time": in_position["entry_time"],
                    "exit_time": self._coerce_datetime(current["Datetime"]),
                }
            )
            in_position = None

        if in_position is not None:
            last = bars.iloc[-1]
            entry_price = float(in_position["entry_price"])
            exit_price = float(last["Close"])
            if in_position["direction"] == "LONG":
                return_pct = ((exit_price - entry_price) / entry_price) * 100 if entry_price else 0.0
            else:
                return_pct = ((entry_price - exit_price) / entry_price) * 100 if entry_price else 0.0
            trades.append(
                {
                    "direction": in_position["direction"],
                    "entry_price": entry_price,
                    "exit_price": exit_price,
                    "target_price": float(in_position["target_price"]),
                    "stop_loss": float(in_position["stop_loss"]),
                    "return_pct": float(return_pct),
                    "bars_held": len(bars) - 1 - int(in_position["entry_idx"]),
                    "exit_reason": "timeout",
                    "entry_time": in_position["entry_time"],
                    "exit_time": self._coerce_datetime(last["Datetime"]),
                }
            )
        return trades

    def _compute_metrics(self, trades: list[dict[str, Any]]) -> dict[str, float | int]:
        if not trades:
            return {
                "total_trades": 0,
                "wins": 0,
                "losses": 0,
                "win_rate": 0.0,
                "profit_factor": 0.0,
                "avg_return_pct": 0.0,
                "avg_win": 0.0,
                "avg_loss": 0.0,
                "max_drawdown_pct": 0.0,
                "sharpe_ratio": 0.0,
                "total_return_pct": 0.0,
            }

        returns = [float(t["return_pct"]) for t in trades]
        wins = [r for r in returns if r > 0]
        losses = [r for r in returns if r <= 0]
        gross_profit = sum(wins)
        gross_loss = abs(sum(losses))
        if gross_loss > 0:
            profit_factor = gross_profit / gross_loss
        else:
            profit_factor = gross_profit if gross_profit > 0 else 0.0

        equity = [1.0]
        for r in returns:
            equity.append(equity[-1] * (1 + (r / 100.0)))
        peaks = np.maximum.accumulate(equity)
        drawdowns = [(peak - val) / peak for peak, val in zip(peaks, equity)]
        max_drawdown_pct = max(drawdowns) * 100 if drawdowns else 0.0
        if len(returns) > 1 and np.std(returns, ddof=1) > 0:
            sharpe = (np.mean(returns) / np.std(returns, ddof=1)) * sqrt(252)
        else:
            sharpe = 0.0

        total_return = (equity[-1] - 1.0) * 100.0
        return {
            "total_trades": len(trades),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate": len(wins) / len(trades),
            "profit_factor": float(profit_factor),
            "avg_return_pct": float(mean(returns)) if returns else 0.0,
            "avg_win": float(mean(wins)) if wins else 0.0,
            "avg_loss": abs(float(mean(losses))) if losses else 0.0,
            "max_drawdown_pct": float(max_drawdown_pct),
            "sharpe_ratio": float(sharpe),
            "total_return_pct": float(total_return),
        }

    def _persist_empty_run(self, db: Session, strategy_name: str, ticker: str, period: str, interval: str) -> BacktestRun:
        run = BacktestRun(
            strategy_name=strategy_name,
            ticker=ticker,
            period=period,
            interval=interval,
            total_trades=0,
            wins=0,
            losses=0,
            win_rate=0.0,
            profit_factor=0.0,
            avg_return_pct=0.0,
            avg_win=0.0,
            avg_loss=0.0,
            max_drawdown_pct=0.0,
            sharpe_ratio=0.0,
            total_return_pct=0.0,
            created_at=utc_now(),
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return run

    def _normalize_bars(self, bars: pd.DataFrame) -> pd.DataFrame:
        df = bars.copy()
        if "Datetime" not in df.columns and "Date" in df.columns:
            df = df.rename(columns={"Date": "Datetime"})
        required = ["Datetime", "Open", "High", "Low", "Close", "Volume"]
        for col in required:
            if col not in df.columns:
                if col == "Datetime":
                    df[col] = utc_now()
                else:
                    df[col] = 0.0
        return df[required].dropna().reset_index(drop=True)

    def _coerce_datetime(self, value: Any) -> datetime:
        if isinstance(value, datetime):
            return value
        if hasattr(value, "to_pydatetime"):
            return value.to_pydatetime()
        return utc_now()
