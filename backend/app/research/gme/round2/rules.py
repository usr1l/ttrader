"""Predeclared exploratory rules and conservative target-before-stop labels.

All signals use completed daily bars. Labels and fills share the frozen first
study's execution convention. The 2026 history has already been inspected and
must not be described as a new unseen test of this second study.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.research.gme.data import CORPORATE_BOUNDARY, validate_bars
from app.research.gme.execution import _Position, _exit_fill
from app.research.gme.features import wilder_rsi
from app.research.gme.strategies import evaluate_policy


def add_barrier_target(frame: pd.DataFrame) -> pd.DataFrame:
    """Label a +2 ATR target before a -1 ATR stop over five future sessions.

    ATR is fixed at the completed signal close. Entry is the next open. Every
    planned window must be complete and avoid corporate boundaries, including
    windows where the observed path would have exited before the boundary.
    ``label_end_5`` remains the full planned window end for conservative purging.
    Missing labels have missing exits, not zero-return fabricated observations.
    """
    validate_bars(frame)
    required = {"atr_14", "label_end_5"}
    if not required.issubset(frame):
        raise ValueError(f"Barrier labels require {sorted(required)}")
    expected_end = pd.Series(frame.index, index=frame.index).shift(-5)
    actual_end = pd.to_datetime(frame["label_end_5"])
    matches = (actual_end == expected_end) | (actual_end.isna() & expected_end.isna())
    if not matches.all():
        raise ValueError("label_end_5 must match the fifth following session")
    boundary = (
        frame["corporate_boundary"]
        if "corporate_boundary" in frame
        else pd.Series(frame.index == CORPORATE_BOUNDARY, index=frame.index)
    )
    if boundary.isna().any() or not boundary.isin([True, False]).all():
        raise ValueError("corporate_boundary must contain nonmissing booleans")
    boundary_values = boundary.to_numpy(dtype=bool)
    result = frame.copy()
    labels = np.full(len(frame), np.nan)
    returns = np.full(len(frame), np.nan)
    exits: list[Any] = [pd.NaT] * len(frame)
    reasons: list[str] = ["incomplete_horizon"] * len(frame)
    ambiguous = pd.array([pd.NA] * len(frame), dtype="boolean")
    for signal_idx in range(max(0, len(frame) - 5)):
        entry_idx, end_idx = signal_idx + 1, signal_idx + 5
        signal_date, end_date = frame.index[signal_idx], frame.index[end_idx]
        crosses_known_boundary = signal_date < CORPORATE_BOUNDARY <= end_date
        if crosses_known_boundary or boundary_values[entry_idx:end_idx + 1].any():
            reasons[signal_idx] = "corporate_boundary"
            continue
        atr = float(frame["atr_14"].iloc[signal_idx])
        if not np.isfinite(atr) or atr <= 0:
            reasons[signal_idx] = "missing_atr"
            continue
        entry = float(frame["open"].iloc[entry_idx])
        stop, target = entry - atr, entry + 2 * atr
        if stop <= 0:
            reasons[signal_idx] = "invalid_stop"
            continue
        # Reuse the fixed v1 fill policy instead of maintaining competing rules.
        position = _Position(
            signal_date=signal_date, entry_date=frame.index[entry_idx],
            entry_idx=entry_idx, exit_idx=end_idx, probability=1.0,
            entry_raw=entry, entry=entry, shares=1.0, stop=stop, target=target,
        )
        for session_idx in range(entry_idx, end_idx + 1):
            price, reason = _exit_fill(position, frame.iloc[session_idx], session_idx)
            if price is not None:
                labels[signal_idx] = float(reason in {"target", "target_gap"})
                returns[signal_idx] = price / entry - 1
                exits[signal_idx] = frame.index[session_idx]
                reasons[signal_idx] = str(reason)
                ambiguous[signal_idx] = reason == "stop_ambiguous"
                break
    result["y_barrier_5"] = labels
    result["barrier_exit_return"] = returns
    result["barrier_exit_date"] = pd.Series(exits, index=frame.index, dtype="datetime64[ns]")
    result["barrier_exit_reason"] = pd.Series(reasons, index=frame.index, dtype="str")
    result["barrier_ambiguous"] = pd.Series(ambiguous, index=frame.index)
    return result


def rule_registry() -> list[dict[str, Any]]:
    """Return exactly 40 fixed configurations; ordering supplies stable ties.

    RSI: 16 configurations. Bollinger reversal: 8. Observed gap reversal: 8.
    Breakout: 8. The selected finite comparisons avoid a full Cartesian search.
    """
    entries: list[tuple[str, dict[str, Any], str]] = []
    for period in (2, 5):
        for threshold in (10, 20):
            for trend in (False, True):
                for profile in ("fixed3", "atr5"):
                    name = f"rsi{period}_below{threshold}_trend{int(trend)}_{profile}"
                    entries.append((name, {"family": "rsi_reversion", "rsi_period": period,
                                           "rsi_max": threshold, "trend_filter": trend}, profile))
    for z_max in (-1.5, -2.0):
        for trend in (False, True):
            for profile in ("fixed3", "atr5"):
                name = f"bollinger_z{abs(z_max):g}_spytrend{int(trend)}_{profile}"
                entries.append((name, {"family": "bollinger_reversion", "z_max": z_max,
                                       "spy_trend_filter": trend}, profile))
    for gap in (-0.02, -0.04):
        for profile in ("fixed1", "fixed3", "fixed5", "atr5"):
            name = f"gapdown{abs(gap):g}_intraday_recovery_{profile}"
            entries.append((name, {"family": "gap_reversal", "gap_max": gap}, profile))
    breakout_profiles = (
        (1.2, None, "fixed5"), (2.0, None, "fixed5"),
        (1.2, 0.75, "fixed5"), (1.2, 0.75, "atr5"),
    )
    for lookback in (20, 55):
        for volume, compression, profile in breakout_profiles:
            compression_name = "none" if compression is None else f"{compression:g}"
            name = f"breakout{lookback}_volume{volume:g}_compression{compression_name}_{profile}"
            entries.append((name, {"family": "volume_breakout", "lookback": lookback,
                                   "volume_min": volume, "compression_max": compression}, profile))
    configs = []
    for order, (name, parameters, profile) in enumerate(entries):
        configs.append({
            "id": f"r2_{order + 1:03d}", "name": name, "registry_order": order,
            **parameters, "exit_profile": profile,
            "horizon": 5 if profile == "atr5" else int(profile[-1]),
            "stop_atr": 1.0 if profile == "atr5" else None,
            "target_atr": 2.0 if profile == "atr5" else None,
        })
    return configs


def rule_signal(frame: pd.DataFrame, config: dict[str, Any]) -> pd.Series:
    """Return completed-session entry signals, with no future opening input."""
    close = frame["close"]
    family = config["family"]
    if family == "rsi_reversion":
        period = int(config["rsi_period"])
        rsi = frame[f"rsi_{period}"] if f"rsi_{period}" in frame else wilder_rsi(close, period)
        signal = rsi < config["rsi_max"]
        if config["trend_filter"]:
            ema200 = close.ewm(span=200, adjust=False, min_periods=200).mean()
            signal &= close > ema200
    elif family == "bollinger_reversion":
        mean = close.rolling(20, min_periods=20).mean()
        std = close.rolling(20, min_periods=20).std(ddof=0).replace(0, np.nan)
        signal = (close - mean) / std < config["z_max"]
        if config["spy_trend_filter"]:
            spy = frame["spy_close"]
            signal &= spy > spy.ewm(span=200, adjust=False, min_periods=200).mean()
    elif family == "gap_reversal":
        gap = frame["gap_return1"] if "gap_return1" in frame else frame["open"] / close.shift(1) - 1
        intraday = frame["intraday_return1"] if "intraday_return1" in frame else close / frame["open"] - 1
        signal = (gap <= config["gap_max"]) & (intraday > 0)
    elif family == "volume_breakout":
        lookback = int(config["lookback"])
        prior_high = frame["high"].shift(1).rolling(lookback, min_periods=lookback).max()
        volume_ratio = (
            frame["relative_volume_20"] if "relative_volume_20" in frame
            else frame["volume"] / frame["volume"].shift(1).rolling(20, min_periods=20).mean().replace(0, np.nan)
        )
        signal = (close > prior_high) & (volume_ratio >= config["volume_min"])
        if config["compression_max"] is not None:
            daily_range = frame["high"] - frame["low"]
            prior_compression = (
                daily_range.rolling(5, min_periods=5).mean()
                / daily_range.rolling(20, min_periods=20).mean().replace(0, np.nan)
            ).shift(1)
            signal &= prior_compression < config["compression_max"]
    else:
        raise ValueError(f"Unknown round-two rule family: {family}")
    return signal.fillna(False).astype(float).rename("signal")


def evaluate_rule(
    frame: pd.DataFrame, config: dict[str, Any] | None,
    start: Any, end: Any, cost_bps: float = 10,
) -> dict[str, Any]:
    """Run a supplied rule inside explicit bounds, without selecting parameters.

    Compute indicators from full supplied history before clipping the execution
    interval. A None configuration is an explicit cash/no-trade policy.
    """
    predictions = (
        rule_signal(frame, config) if config is not None
        else pd.Series(np.nan, index=frame.index, dtype=float)
    )
    result = evaluate_policy(
        frame, predictions, int(config["horizon"]) if config is not None else 1,
        0.5 if config is not None else None, start, end,
        cost_bps=cost_bps, config=config,
    )
    result["metrics"].update({
        "rule_id": config["id"] if config is not None else None,
        "rule_name": config["name"] if config is not None else None,
        "rule_family": config["family"] if config is not None else None,
        "round2_exploratory": True,
    })
    return result
