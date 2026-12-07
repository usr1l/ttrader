"""Declared price-only buy-and-hold comparison, never used for model selection.

This postprocessing module leaves the frozen forecasting and execution sources
unchanged. A warrant boundary forces a cash interval; the result therefore is
not continuous shareholder total return across that corporate action.
"""
from __future__ import annotations

import argparse
import json
from math import sqrt
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.research.gme.data import research_root, sha256_file
from app.research.gme.execution import simulate_long_only


def _combined_metrics(
    trades: pd.DataFrame, equity: pd.DataFrame, chunk_metrics: list[dict[str, Any]],
    *, cost_bps: float,
) -> dict[str, Any]:
    """Aggregate chained unit-capital simulations using the engine's conventions."""
    sessions = equity.loc[~equity["is_initial"].astype(bool)]
    daily_returns = sessions["daily_return"].astype(float)
    daily_std = float(daily_returns.std(ddof=1)) if len(daily_returns) > 1 else 0.0
    returns = trades["net_return"].to_numpy(dtype=float)
    pnl = trades["net_pnl"].to_numpy(dtype=float)
    gross_profit = float(pnl[pnl > 0].sum())
    gross_loss = float(-pnl[pnl < 0].sum())
    diagnostics = {
        key: sum(int(chunk[key]) for chunk in chunk_metrics)
        for key in (
            "signals", "missing_predictions", "skipped_overlap", "skipped_incomplete_horizon",
            "skipped_corporate_boundary", "skipped_missing_atr", "skipped_invalid_stop",
        )
    }
    return {
        "total_return": float(equity["equity"].iloc[-1] - 1) if len(equity) else 0.0,
        "max_drawdown": float(equity["drawdown"].max()) if len(equity) else 0.0,
        "annualized_sharpe": float(daily_returns.mean() / daily_std * sqrt(252)) if daily_std > 0 else None,
        "exposure": float(sessions["exposed"].mean()) if len(sessions) else 0.0,
        "trades": len(trades),
        "win_rate": float((returns > 0).mean()) if len(returns) else None,
        "profit_factor": gross_profit / gross_loss if gross_loss > 0 else None,
        "average_trade_return": float(returns.mean()) if len(returns) else None,
        "sessions": len(sessions), "cost_bps_per_side": cost_bps,
        "capital_fraction": 1.0, **diagnostics,
    }


def build_benchmark(
    frame: pd.DataFrame, start: Any, end: Any, cost_bps: float = 10,
) -> dict[str, Any]:
    """Buy at the first following open and hold through the last supplied close.

    When a corporate-boundary bar occurs inside the period, exit at the prior
    session's close. Remain in cash through the boundary bar; its close supplies
    a fresh signal for the next session's open. Every reentry pays another pair
    of execution costs. This is an explicit research comparison convention, not
    a claim that an unannounced event was predictable.
    """
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if start.tz is not None or end.tz is not None or start > end:
        raise ValueError("start and end must be ordered timezone-naive dates")
    if start != start.normalize() or end != end.normalize():
        raise ValueError("start and end must be normalized session dates")
    bars = frame.loc[(frame.index >= start) & (frame.index <= end)].copy()
    # Run the existing engine once with no signals to validate all observations
    # and retain its exact empty/cash result shape.
    cash_result = simulate_long_only(
        bars, pd.Series(dtype=float, index=pd.DatetimeIndex([])), horizon=1, cost_bps=cost_bps,
    )
    boundary_positions = (
        np.flatnonzero(bars["corporate_boundary"].to_numpy(dtype=bool)).tolist()
        if "corporate_boundary" in bars else []
    )
    starts = sorted(set([0, *boundary_positions])) if len(bars) else []
    stops = starts[1:] + [len(bars)]
    capital = 1.0
    equity_chunks: list[pd.DataFrame] = []
    trade_chunks: list[pd.DataFrame] = []
    chunk_metrics: list[dict[str, Any]] = []
    for segment_number, (first, stop) in enumerate(zip(starts, stops)):
        chunk = bars.iloc[first:stop]
        signal = pd.Series(1.0, index=chunk.index[:1], dtype=float)
        result = simulate_long_only(
            chunk, signal, horizon=max(1, len(chunk) - 1), cost_bps=cost_bps,
        )
        chunk_equity = result["equity"].copy()
        if segment_number:
            chunk_equity = chunk_equity.loc[~chunk_equity["is_initial"].astype(bool)].copy()
        chunk_equity[["equity", "cash", "position_value", "shares"]] *= capital
        chunk_trades = result["trades"].copy()
        for column in ("shares", "net_pnl", "entry_cost", "exit_cost"):
            chunk_trades[column] = chunk_trades[column].astype(float) * capital
        if len(chunk_trades):
            trade_chunks.append(chunk_trades)
        equity_chunks.append(chunk_equity)
        chunk_metrics.append(result["metrics"])
        capital = float(chunk_equity["equity"].iloc[-1])
    if equity_chunks:
        equity = pd.concat(equity_chunks)
        trades = pd.concat(trade_chunks, ignore_index=True) if trade_chunks else cash_result["trades"]
        equity["daily_return"] = equity["equity"].pct_change(fill_method=None).fillna(0.0)
        equity["drawdown"] = 1 - equity["equity"] / equity["equity"].cummax()
        metrics = _combined_metrics(trades, equity, chunk_metrics, cost_bps=cost_bps)
    else:
        equity, trades, metrics = cash_result["equity"], cash_result["trades"], cash_result["metrics"]
    boundary_dates = bars.index[boundary_positions].strftime("%Y-%m-%d").tolist()
    metrics.update({
        "benchmark": "buy_and_hold_with_warrant_boundary_cash" if boundary_dates else "buy_and_hold",
        "comparison_only": True, "used_for_strategy_selection": False,
        "return_basis": "split-adjusted share-price return; excludes dividends, warrants and cash interest",
        "entry_timing": "next regular open after first signal session at or after evaluation start",
        "boundary_rule": "exit before boundary; cash on boundary session; reenter next open with fresh costs",
        "corporate_boundary_dates": boundary_dates,
        "boundary_cash_sessions": len(boundary_dates),
        "segment_count": len(starts),
        "evaluation_start": start.date().isoformat(), "evaluation_end": end.date().isoformat(),
        "total_execution_cost": float(trades["entry_cost"].sum() + trades["exit_cost"].sum()),
    })
    return {"trades": trades, "equity": equity, "metrics": metrics}


def write_benchmarks(root: Path) -> None:
    """Write declared comparisons after the frozen final evaluation completes."""
    from app.research.gme.study import END, FINAL_START, fingerprints, load_frame, save_backtest

    root = research_root(root)
    if not (root / "final" / "complete.json").exists():
        raise RuntimeError("Complete the frozen final evaluation before writing buy-and-hold comparisons")
    freeze_path = root / "freeze.json"
    if freeze_path.exists():
        frozen = json.loads(freeze_path.read_text())
        if frozen["fingerprints"] != fingerprints(root):
            raise RuntimeError("Frozen source/data changed; benchmark comparison refused")
    destinations = (
        (root / "development" / "benchmarks" / "buy_hold", "2023-01-01", "2025-12-31"),
        (root / "final" / "benchmarks" / "buy_hold", FINAL_START, END),
    )
    if any(destination.exists() for destination, _, _ in destinations):
        raise RuntimeError("Buy-and-hold comparison already exists; preserve its recorded result")
    frame = load_frame(root)
    for destination, start, end in destinations:
        result = build_benchmark(frame, start, end)
        result["metrics"]["benchmark_source_sha256"] = sha256_file(Path(__file__))
        save_backtest(destination, result)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[4])
    args = parser.parse_args()
    write_benchmarks(args.root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
