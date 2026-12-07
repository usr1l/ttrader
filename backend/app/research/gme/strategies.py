"""Finite rule and threshold trials for development-only policy selection.

Select on development observations, freeze the selected configuration, then use
``evaluate_policy`` on later periods. Calling selection again on the final test
would invalidate that test. The registry order also defines all tie breaking.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.research.gme.execution import simulate_long_only


def rule_registry() -> list[dict[str, Any]]:
    """Return the 16 declared rules, without data-dependent grid expansion."""
    entries = [
        {"family": "breakout", "volume_min": volume}
        for volume in (1.0, 1.5)
    ] + [
        {"family": "pullback", "rsi_max": rsi}
        for rsi in (40, 50)
    ] + [
        {"family": "reversal", "return_5_max": drop, "rsi_max": rsi}
        for drop in (-0.1, -0.2) for rsi in (30, 40)
    ]
    result = []
    for entry in entries:
        if entry["family"] == "breakout":
            name = f"breakout_volume{entry['volume_min']:g}"
        elif entry["family"] == "pullback":
            name = f"pullback_rsi{entry['rsi_max']}"
        else:
            name = f"reversal_drop{abs(entry['return_5_max']):g}_rsi{entry['rsi_max']}"
        for exit_profile in ("fixed_5", "atr_stop1.5_target3_5"):
            result.append({
                **entry, "name": f"{name}_{exit_profile}",
                "exit_profile": exit_profile, "horizon": 5,
                "stop_atr": None if exit_profile == "fixed_5" else 1.5,
                "target_atr": None if exit_profile == "fixed_5" else 3.0,
            })
    return result


def rule_signal(frame: pd.DataFrame, config: dict[str, Any]) -> pd.Series:
    """Produce a 0/1 close-of-session signal using only declared current features."""
    family = config["family"]
    if family == "breakout":
        signal = (frame["breakout_distance_20"] > 0) & (frame["relative_volume_20"] >= config["volume_min"])
    elif family == "pullback":
        ema20 = frame["close"] / (1 + frame["ema20_distance"]).replace(0, np.nan)
        ema50 = frame["close"] / (1 + frame["ema50_distance"]).replace(0, np.nan)
        signal = (ema20 > ema50) & (frame["close"] > ema50) & (frame["rsi_14"] < config["rsi_max"])
    elif family == "reversal":
        signal = (frame["return_5"] < config["return_5_max"]) & (frame["rsi_14"] < config["rsi_max"])
    else:
        raise ValueError(f"Unknown rule family: {family}")
    return signal.fillna(False).astype(float).rename("signal")


def _bounds(start: Any, end: Any) -> tuple[pd.Timestamp, pd.Timestamp]:
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    if start.tz is not None or end.tz is not None or start > end:
        raise ValueError("start and end must be ordered, timezone-naive dates")
    if start != start.normalize() or end != end.normalize():
        raise ValueError("start and end must be normalized session dates")
    return start, end


def evaluate_policy(
    frame: pd.DataFrame,
    predictions: pd.Series,
    horizon: int,
    threshold: float | None,
    start: Any,
    end: Any,
    cost_bps: float = 10,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate a frozen policy; signal and exit dates both stay inside bounds.

    The first eligible signal is at or after start, with entry on its following
    session. Bars after end cannot supply exit fills. Daily equity includes all
    supplied sessions inside the bounds, including sessions spent in cash.
    ``threshold=None`` explicitly disables the policy and returns cash results.
    """
    start, end = _bounds(start, end)
    bars = frame.loc[(frame.index >= start) & (frame.index <= end)].copy()
    selected_predictions = predictions.reindex(bars.index)
    source_predictions = int(selected_predictions.notna().sum())
    if config is not None and config.get("horizon", horizon) != horizon:
        raise ValueError("policy horizon differs from its frozen rule configuration")
    stop = config.get("stop_atr") if config is not None else None
    target = config.get("target_atr") if config is not None else None
    if threshold is None:
        selected_predictions = pd.Series(np.nan, index=bars.index, dtype=float)
    result = simulate_long_only(
        bars, selected_predictions, horizon=horizon,
        threshold=0.5 if threshold is None else threshold,
        cost_bps=cost_bps, stop_atr=stop, target_atr=target,
        atr=bars.get("atr_14"),
    )
    metrics = result["metrics"]
    metrics.update({
        "policy_gate": "NO_TRADE" if threshold is None else "ENABLED",
        "threshold": threshold,
        "source_prediction_count": source_predictions,
        "prediction_coverage": source_predictions / len(bars) if len(bars) else 0.0,
        "signal_coverage": metrics["signals"] / source_predictions if source_predictions else 0.0,
        "trade_coverage": metrics["trades"] / source_predictions if source_predictions else 0.0,
        "evaluation_start": start.date().isoformat(),
        "evaluation_end": end.date().isoformat(),
    })
    return result


def _gate_summary(result: dict[str, Any], start: pd.Timestamp, end: pd.Timestamp) -> dict[str, Any]:
    metrics = result["metrics"]
    trades = result["trades"]
    counts = trades["entry_date"].dt.year.value_counts().to_dict() if len(trades) else {}
    year_counts = {year: int(counts.get(year, 0)) for year in range(start.year, end.year + 1)}
    reasons = []
    if metrics["trades"] < 30:
        reasons.append("fewer_than_30_trades")
    if metrics["max_drawdown"] > 0.30:
        reasons.append("drawdown_above_30_percent")
    if metrics["average_trade_return"] is None or metrics["average_trade_return"] <= 0:
        reasons.append("nonpositive_average_trade_return")
    if len(year_counts) > 1 and any(count < 5 for count in year_counts.values()):
        reasons.append("fewer_than_5_trades_in_a_calendar_year")
    sharpe = metrics["annualized_sharpe"]
    if sharpe is None or not np.isfinite(sharpe):
        reasons.append("undefined_daily_sharpe")
    return {
        **metrics, "trades_by_year": year_counts,
        "gate_passed": not reasons, "gate_reasons": ";".join(reasons),
    }


def _selected_index(rows: list[dict[str, Any]]) -> int | None:
    eligible = [i for i, row in enumerate(rows) if row["gate_passed"]]
    return max(eligible, key=lambda i: (rows[i]["annualized_sharpe"], -i)) if eligible else None


def select_rule(summary: pd.DataFrame) -> dict[str, Any] | None:
    """Recover the gated development winner with registry-order tie breaking."""
    if summary.empty:
        return None
    ordered = summary.sort_values("registry_order", kind="stable")
    rows = ordered.to_dict(orient="records")
    chosen = _selected_index(rows)
    if chosen is None:
        return None
    name = rows[chosen]["name"]
    return next(config for config in rule_registry() if config["name"] == name)


def evaluate_rules(
    frame: pd.DataFrame, start: Any, end: Any,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Evaluate every fixed rule and select on the caller's development period."""
    start, end = _bounds(start, end)
    registry = rule_registry()
    rows: list[dict[str, Any]] = []
    backtests: dict[str, Any] = {}
    for order, config in enumerate(registry):
        result = evaluate_policy(
            frame, rule_signal(frame, config), config["horizon"], 0.5,
            start, end, config=config,
        )
        backtests[config["name"]] = result
        rows.append({
            **config, "registry_order": order,
            **_gate_summary(result, start, end),
        })
    chosen = _selected_index(rows)
    for i, row in enumerate(rows):
        row["selected"] = i == chosen
    return pd.DataFrame(rows), backtests


def select_threshold(
    frame: pd.DataFrame,
    predictions: pd.Series,
    target: Any,
    horizon: int,
    start: Any,
    end: Any,
) -> tuple[float | None, pd.DataFrame, dict[str, Any]]:
    """Select among declared thresholds using development-only execution metrics.

    ``target`` accepts a target name or an object exposing name and column.
    Selected-label accuracy measures the fraction of selected positive forecasts
    whose target occurred. Coverage and all failed configurations accompany it.
    It is separate from the win rate of completed, cost-adjusted trades.
    """
    start, end = _bounds(start, end)
    target_name = getattr(target, "name", str(target))
    target_column = getattr(target, "column", f"y_{target_name}")
    if target_column not in frame:
        raise ValueError(f"Missing target column: {target_column}")
    thresholds = (0.1, 0.2, 0.3, 0.4, 0.5) if target_name == "pop_5" else (0.5, 0.55, 0.6, 0.65, 0.7, 0.8, 0.9)
    eligible = frame.loc[(frame.index >= start) & (frame.index <= end)]
    if f"label_end_{horizon}" not in eligible:
        raise ValueError(f"Missing label_end_{horizon} for complete-outcome coverage")
    eligible = eligible.loc[eligible[f"label_end_{horizon}"] <= end]
    p = predictions.reindex(eligible.index)
    known = p.notna() & eligible[target_column].notna()
    rows: list[dict[str, Any]] = []
    backtests: dict[str, Any] = {}
    for order, threshold in enumerate(thresholds):
        result = evaluate_policy(frame, predictions, horizon, threshold, start, end)
        backtests[f"{threshold:g}"] = result
        selected = known & (p >= threshold)
        rows.append({
            "target": target_name, "registry_order": order,
            **_gate_summary(result, start, end),
            "known_target_predictions": int(known.sum()),
            "selected_target_predictions": int(selected.sum()),
            "selected_label_accuracy": float(eligible.loc[selected, target_column].mean()) if selected.any() else None,
            "selected_label_coverage": float(selected.sum() / known.sum()) if known.any() else 0.0,
        })
    chosen = _selected_index(rows)
    for i, row in enumerate(rows):
        row["selected"] = i == chosen
    selected_threshold = float(thresholds[chosen]) if chosen is not None else None
    return selected_threshold, pd.DataFrame(rows), backtests
