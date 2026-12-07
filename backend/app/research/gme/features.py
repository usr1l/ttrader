"""Causal close-of-session features and explicitly aligned future outcomes."""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.research.journal_factors import wilder_average, wilder_rsi
from app.research.gme.data import CORPORATE_BOUNDARY, validate_bars


LOCAL_FEATURES = [
    "return_1", "return_5", "return_20", "rsi_14", "relative_volume_20",
    "ema20_distance", "ema50_distance", "bollinger_width_20", "realized_vol_20",
    "breakout_distance_20", "drawdown_60", "range_location", "signed_volume_5", "atr_pct",
]
MARKET_FEATURES = [
    "spy_return_1", "spy_return_5", "spy_return_20", "spy_rsi_14", "spy_vol_20",
    "relative_return_5", "relative_return_20", "correlation_60", "vix_level", "vix_change_5",
]
FEATURE_SETS: dict[str, list[str]] = {"local": LOCAL_FEATURES, "market": LOCAL_FEATURES + MARKET_FEATURES}


def build_features(bars: pd.DataFrame) -> pd.DataFrame:
    validate_bars(bars)
    required = {"spy_close", "vix_close"}
    if not required.issubset(bars.columns):
        raise ValueError(f"Missing market columns: {sorted(required.difference(bars.columns))}")
    frame = bars.copy()
    close, high, low, volume = (frame[column] for column in ("close", "high", "low", "volume"))
    spy = frame["spy_close"]
    for horizon in (1, 5, 20):
        frame[f"return_{horizon}"] = close.pct_change(horizon, fill_method=None)
        frame[f"spy_return_{horizon}"] = spy.pct_change(horizon, fill_method=None)
    frame["rsi_14"] = wilder_rsi(close)
    frame["spy_rsi_14"] = wilder_rsi(spy)
    prior_volume = volume.shift(1).rolling(20, min_periods=20).mean()
    frame["relative_volume_20"] = volume / prior_volume.replace(0, np.nan)
    for span in (20, 50):
        ema = close.ewm(span=span, adjust=False, min_periods=span).mean()
        frame[f"ema{span}_distance"] = close / ema - 1
    frame["bollinger_width_20"] = 4 * close.rolling(20, min_periods=20).std(ddof=0) / close.rolling(20, min_periods=20).mean()
    frame["realized_vol_20"] = frame["return_1"].rolling(20, min_periods=20).std(ddof=1)
    frame["spy_vol_20"] = frame["spy_return_1"].rolling(20, min_periods=20).std(ddof=1)
    frame["breakout_distance_20"] = close / high.shift(1).rolling(20, min_periods=20).max() - 1
    frame["drawdown_60"] = close / high.shift(1).rolling(60, min_periods=60).max() - 1
    frame["range_location"] = ((close - low) / (high - low).replace(0, np.nan)).where(high != low, 0.5)
    frame["signed_volume_5"] = (np.sign(close.diff()) * volume).rolling(5, min_periods=5).sum() / (5 * prior_volume.replace(0, np.nan))
    true_range = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    frame["atr_14"] = wilder_average(true_range)
    frame["atr_pct"] = frame["atr_14"] / close
    for horizon in (5, 20):
        frame[f"relative_return_{horizon}"] = frame[f"return_{horizon}"] - frame[f"spy_return_{horizon}"]
    frame["correlation_60"] = frame["return_1"].rolling(60, min_periods=60).corr(frame["spy_return_1"])
    frame["vix_level"] = frame["vix_close"]
    frame["vix_change_5"] = frame["vix_close"].pct_change(5, fill_method=None)
    frame[FEATURE_SETS["market"]] = frame[FEATURE_SETS["market"]].replace([np.inf, -np.inf], np.nan)
    return frame


def add_targets(frame: pd.DataFrame) -> pd.DataFrame:
    """Signal at close t, tradable entry at open t+1, horizon h ends at t+h.

    A direction is one only for a strictly positive return. Flat returns count
    in the nonpositive class. Targets spanning the warrant boundary are missing;
    a separate flag records this deliberate exclusion.
    """
    result = frame.copy()
    dates = pd.Series(result.index, index=result.index)
    result["entry_date"] = dates.shift(-1)
    entry = result["open"].shift(-1)
    result["entry_open"] = entry
    for horizon in (1, 5):
        end = dates.shift(-horizon)
        result[f"label_end_{horizon}"] = end
        crossing = (result.index < CORPORATE_BOUNDARY) & (end >= CORPORATE_BOUNDARY)
        result[f"crossing_boundary_{horizon}"] = crossing
        complete = end.notna() & ~crossing
        forward_high = pd.concat([result["high"].shift(-i) for i in range(1, horizon + 1)], axis=1).max(axis=1, skipna=False)
        forward_low = pd.concat([result["low"].shift(-i) for i in range(1, horizon + 1)], axis=1).min(axis=1, skipna=False)
        trade_return = result["close"].shift(-horizon) / entry - 1
        close_return = result["close"].shift(-horizon) / result["close"] - 1
        result[f"return_trade_{horizon}"] = trade_return.where(complete)
        result[f"y_direction_{horizon}"] = (trade_return > 0).astype(float).where(complete & trade_return.notna())
        result[f"return_close_{horizon}"] = close_return.where(complete)
        result[f"target_return_close_{horizon}"] = close_return.where(complete)
        result[f"future_high_{horizon}"] = forward_high.where(complete)
        result[f"future_low_{horizon}"] = forward_low.where(complete)
        result[f"range_return_high_{horizon}"] = (forward_high / result["close"] - 1).where(complete)
        result[f"range_return_low_{horizon}"] = (forward_low / result["close"] - 1).where(complete)
    result["y_close_direction_1"] = (result["return_close_1"] > 0).astype(float).where(result["return_close_1"].notna())
    result["y_pop_5"] = (result["future_high_5"] / entry >= 1.10).astype(float).where(result["future_high_5"].notna() & entry.notna())
    return result
