"""Daily-bar long-only research execution, independent of the live trading engine.

Predictions belong to completed signal-session closes. Entries use the following
session's open, and an h-session holding period includes the entry session.
Returns, drawdown, exposure and cost inputs use decimal fractions, except the
explicitly named ``cost_bps`` input. All supplied bars define the evaluation
calendar, including cash-only sessions. Fractional shares are permitted.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import sqrt
from typing import Any

import numpy as np
import pandas as pd


TRADE_COLUMNS = [
    "signal_date", "entry_date", "exit_date", "planned_exit_date", "probability",
    "entry_raw", "entry", "exit_raw", "exit", "shares", "capital_fraction",
    "stop", "target", "bars_held", "reason", "net_return", "net_pnl",
    "entry_cost", "exit_cost",
]


@dataclass
class _Position:
    signal_date: pd.Timestamp
    entry_date: pd.Timestamp
    entry_idx: int
    exit_idx: int
    probability: float
    entry_raw: float
    entry: float
    shares: float
    stop: float | None
    target: float | None


def _validate_dates(index: pd.Index, name: str) -> None:
    if not isinstance(index, pd.DatetimeIndex):
        raise ValueError(f"{name} must use a DatetimeIndex")
    if index.tz is not None or index.hasnans or not index.is_unique:
        raise ValueError(f"{name} dates must be naive, nonmissing and unique")
    if not index.equals(index.normalize()):
        raise ValueError(f"{name} dates must be normalized to midnight")


def _validate_inputs(
    bars: pd.DataFrame, predictions: pd.Series, *, horizon: int,
    threshold: float, cost_bps: float, capital_fraction: float,
    stop_atr: float | None, target_atr: float | None, atr: pd.Series | None,
) -> None:
    _validate_dates(bars.index, "bars")
    _validate_dates(predictions.index, "predictions")
    if not bars.index.is_monotonic_increasing:
        raise ValueError("bars must be sorted in increasing session order")
    if not predictions.index.isin(bars.index).all():
        raise ValueError("every prediction date must exist in bars")
    required = ["open", "high", "low", "close", "volume"]
    if not set(required).issubset(bars.columns):
        raise ValueError("bars require open, high, low, close and volume")
    values = bars[required].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("bars contain missing or nonfinite OHLCV")
    if (values[:, :4] <= 0).any() or (values[:, 4] < 0).any():
        raise ValueError("bar prices must be positive and volume nonnegative")
    if (
        (bars["high"] < bars[["open", "close", "low"]].max(axis=1)).any()
        or (bars["low"] > bars[["open", "close", "high"]].min(axis=1)).any()
    ):
        raise ValueError("bar high and low do not contain open and close")
    if "corporate_boundary" in bars:
        boundary = bars["corporate_boundary"]
        if boundary.isna().any() or not boundary.isin([True, False]).all():
            raise ValueError("corporate_boundary must contain nonmissing booleans")
    probability = predictions.to_numpy(dtype=float)
    nonmissing = probability[~np.isnan(probability)]
    if not np.isfinite(nonmissing).all() or ((nonmissing < 0) | (nonmissing > 1)).any():
        raise ValueError("nonmissing predictions must be probabilities in [0, 1]")
    if isinstance(horizon, bool) or not isinstance(horizon, (int, np.integer)) or horizon < 1:
        raise ValueError("horizon must be a positive integer")
    if not np.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("threshold must be in [0, 1]")
    if not np.isfinite(cost_bps) or not 0 <= cost_bps < 10_000:
        raise ValueError("cost_bps must be nonnegative and below 10000 per side")
    if not np.isfinite(capital_fraction) or not 0 < capital_fraction <= 1:
        raise ValueError("capital_fraction must be in (0, 1]")
    for value in (stop_atr, target_atr):
        if value is not None and (not np.isfinite(value) or value <= 0):
            raise ValueError("ATR multipliers must be positive and finite")
    if stop_atr is not None or target_atr is not None:
        if atr is None:
            raise ValueError("ATR barriers require signal-date atr values")
        _validate_dates(atr.index, "atr")


def _exit_fill(
    position: _Position, bar: pd.Series, session_idx: int,
) -> tuple[float | None, str | None]:
    opening, high, low = float(bar["open"]), float(bar["high"]), float(bar["low"])
    stop, target = position.stop, position.target
    if stop is not None and opening <= stop:
        return opening, "stop_gap"
    if target is not None and opening >= target:
        # Do not award a favorable opening gap beyond the resting target.
        return target, "target_gap"
    stop_hit = stop is not None and low <= stop
    target_hit = target is not None and high >= target
    if stop_hit:
        return stop, "stop_ambiguous" if target_hit else "stop"
    if target_hit:
        return target, "target"
    if session_idx == position.exit_idx:
        return float(bar["close"]), "horizon"
    return None, None


def simulate_long_only(
    bars: pd.DataFrame,
    predictions: pd.Series,
    *,
    horizon: int,
    threshold: float = 0.5,
    cost_bps: float = 10,
    stop_atr: float | None = None,
    target_atr: float | None = None,
    atr: pd.Series | None = None,
    capital_fraction: float = 1.0,
) -> dict[str, Any]:
    """Simulate completed, non-overlapping trades without forced terminal fills.

    Costs inflate entry prices and reduce exit prices by ``cost_bps`` per side.
    Entry allocation includes its cost. ATR barriers use raw entry plus/minus
    the multiplier times signal-date ATR. If both barriers fall within a daily
    bar, the stop executes first; daily OHLC cannot identify the actual order.

    A planned window containing a corporate-boundary flag is excluded, even
    when a stop could have exited earlier. This is an explicit research sample
    filter, not evidence that historical traders knew an unannounced event.
    Missing ATR and incomplete horizons skip entries and remain in diagnostics.

    Equity contains an initial unit-equity row, flagged ``is_initial``, dated
    one calendar day before the first supplied bar. Sharpe uses actual supplied
    sessions only, including cash sessions. Its 252-session annualization is
    an assumption. No interest, dividends, warrants or borrow are modeled.
    """
    _validate_inputs(
        bars, predictions, horizon=horizon, threshold=threshold,
        cost_bps=cost_bps, capital_fraction=capital_fraction,
        stop_atr=stop_atr, target_atr=target_atr, atr=atr,
    )
    cost = cost_bps / 10_000
    cash = 1.0
    position: _Position | None = None
    records: list[dict[str, Any]] = []
    equity_rows: list[dict[str, Any]] = []
    diagnostics = {
        "signals": int((predictions >= threshold).sum()),
        "missing_predictions": int(predictions.isna().sum()),
        "skipped_overlap": 0,
        "skipped_incomplete_horizon": 0,
        "skipped_corporate_boundary": 0,
        "skipped_missing_atr": 0,
        "skipped_invalid_stop": 0,
    }
    aligned = predictions.reindex(bars.index)
    boundary = (
        bars["corporate_boundary"].to_numpy(dtype=bool)
        if "corporate_boundary" in bars else np.zeros(len(bars), dtype=bool)
    )
    if len(bars):
        equity_rows.append({
            "date": bars.index[0] - pd.Timedelta(days=1), "equity": 1.0,
            "cash": 1.0, "position_value": 0.0, "shares": 0.0,
            "exposed": False, "is_initial": True,
        })
    for i, (day, bar) in enumerate(bars.iterrows()):
        probability = float(aligned.iloc[i - 1]) if i else np.nan
        qualifies = np.isfinite(probability) and probability >= threshold
        if qualifies and position is not None:
            diagnostics["skipped_overlap"] += 1
        elif qualifies:
            exit_idx = i + horizon - 1
            if exit_idx >= len(bars):
                diagnostics["skipped_incomplete_horizon"] += 1
            elif boundary[i:exit_idx + 1].any():
                diagnostics["skipped_corporate_boundary"] += 1
            else:
                entry_raw = float(bar["open"])
                signal_date = bars.index[i - 1]
                atr_value = float(atr.get(signal_date, np.nan)) if atr is not None else np.nan
                needs_atr = stop_atr is not None or target_atr is not None
                stop = entry_raw - stop_atr * atr_value if stop_atr is not None else None
                target = entry_raw + target_atr * atr_value if target_atr is not None else None
                if needs_atr and (not np.isfinite(atr_value) or atr_value <= 0):
                    diagnostics["skipped_missing_atr"] += 1
                elif stop is not None and stop <= 0:
                    diagnostics["skipped_invalid_stop"] += 1
                else:
                    entry = entry_raw * (1 + cost)
                    allocation = cash * capital_fraction
                    shares = allocation / entry
                    cash -= allocation
                    position = _Position(
                        signal_date=signal_date, entry_date=day, entry_idx=i,
                        exit_idx=exit_idx, probability=probability,
                        entry_raw=entry_raw, entry=entry, shares=shares,
                        stop=stop, target=target,
                    )
        exposed = position is not None
        if position is not None:
            exit_raw, reason = _exit_fill(position, bar, i)
            if exit_raw is not None:
                exit_price = exit_raw * (1 - cost)
                cash += position.shares * exit_price
                records.append({
                    "signal_date": position.signal_date,
                    "entry_date": position.entry_date, "exit_date": day,
                    "planned_exit_date": bars.index[position.exit_idx],
                    "probability": position.probability,
                    "entry_raw": position.entry_raw, "entry": position.entry,
                    "exit_raw": exit_raw, "exit": exit_price,
                    "shares": position.shares, "capital_fraction": capital_fraction,
                    "stop": position.stop, "target": position.target,
                    "bars_held": i - position.entry_idx + 1, "reason": reason,
                    "net_return": exit_price / position.entry - 1,
                    "net_pnl": position.shares * (exit_price - position.entry),
                    "entry_cost": position.shares * (position.entry - position.entry_raw),
                    "exit_cost": position.shares * (exit_raw - exit_price),
                })
                position = None
        shares = position.shares if position is not None else 0.0
        position_value = shares * float(bar["close"])
        equity_rows.append({
            "date": day, "equity": cash + position_value, "cash": cash,
            "position_value": position_value, "shares": shares,
            "exposed": exposed, "is_initial": False,
        })
    # The final close may generate a signal, but its next session is absent.
    if len(bars) and pd.notna(aligned.iloc[-1]) and aligned.iloc[-1] >= threshold:
        diagnostics["skipped_incomplete_horizon"] += 1
    if position is not None:
        raise RuntimeError("execution left a position open despite a complete planned horizon")

    trades = pd.DataFrame(records, columns=TRADE_COLUMNS)
    equity = pd.DataFrame(equity_rows, columns=[
        "date", "equity", "cash", "position_value", "shares", "exposed", "is_initial",
    ]).set_index("date", drop=False)
    equity.index = pd.DatetimeIndex(equity.index, name="date")
    equity["daily_return"] = equity["equity"].pct_change(fill_method=None).fillna(0.0)
    equity["drawdown"] = 1 - equity["equity"] / equity["equity"].cummax()
    sessions = equity.loc[~equity["is_initial"].astype(bool)]
    daily_returns = sessions["daily_return"].astype(float)
    daily_std = float(daily_returns.std(ddof=1)) if len(daily_returns) > 1 else 0.0
    returns = trades["net_return"].to_numpy(dtype=float)
    pnl = trades["net_pnl"].to_numpy(dtype=float)
    gross_profit = float(pnl[pnl > 0].sum())
    gross_loss = float(-pnl[pnl < 0].sum())
    metrics = {
        "total_return": float(equity["equity"].iloc[-1] - 1) if len(equity) else 0.0,
        "max_drawdown": float(equity["drawdown"].max()) if len(equity) else 0.0,
        "annualized_sharpe": float(daily_returns.mean() / daily_std * sqrt(252)) if daily_std > 0 else None,
        "exposure": float(sessions["exposed"].mean()) if len(sessions) else 0.0,
        "trades": len(trades),
        "win_rate": float((returns > 0).mean()) if len(returns) else None,
        "profit_factor": gross_profit / gross_loss if gross_loss > 0 else None,
        "average_trade_return": float(returns.mean()) if len(returns) else None,
        "sessions": len(sessions), "cost_bps_per_side": cost_bps,
        "capital_fraction": capital_fraction,
        **diagnostics,
    }
    return {"trades": trades, "equity": equity, "metrics": metrics}
