from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


FEATURE_COLUMNS = [
    "return_1",
    "return_5",
    "vwap_distance",
    "vwap_cross_score",
    "opening_range_score",
    "rsi_14",
    "rsi_reversal_score",
    "volume_surge_ratio",
    "obv_slope_5",
    "atr_pct",
    "bollinger_width_pct",
    "volatility_expansion_score",
    "donchian_breakout_score",
    "ema_trend_score",
]

FACTOR_NAMES = [
    "VWAP reclaim/reject",
    "Opening range breakout",
    "RSI reversal/divergence",
    "Volume surge plus OBV",
    "ATR/Bollinger volatility expansion",
    "Donchian/EMA trend breakout",
]


@dataclass
class SupervisedFrame:
    frame: pd.DataFrame
    feature_columns: list[str]


def normalize_equity_frame(data: pd.DataFrame) -> pd.DataFrame:
    if data is None or data.empty:
        return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])

    rename_map = {
        "Datetime": "timestamp",
        "Date": "timestamp",
        "Open": "open",
        "High": "high",
        "Low": "low",
        "Close": "close",
        "Volume": "volume",
    }
    df = data.rename(columns=rename_map).copy()
    for col in ["timestamp", "open", "high", "low", "close", "volume"]:
        if col not in df.columns:
            df[col] = 0 if col != "timestamp" else pd.Timestamp.utcnow()
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["timestamp", "open", "high", "low", "close"])
    df["volume"] = df["volume"].fillna(0)
    return df[["timestamp", "open", "high", "low", "close", "volume"]].sort_values("timestamp").reset_index(drop=True)


def build_feature_frame(data: pd.DataFrame) -> pd.DataFrame:
    df = normalize_equity_frame(data)
    if df.empty:
        return df

    close = df["close"]
    high = df["high"]
    low = df["low"]
    volume = df["volume"].replace(0, np.nan)

    df["return_1"] = close.pct_change().replace([np.inf, -np.inf], np.nan)
    df["return_5"] = close.pct_change(5).replace([np.inf, -np.inf], np.nan)

    typical = (high + low + close) / 3.0
    rolling_volume = volume.rolling(20, min_periods=5).sum()
    rolling_vwap_value = (typical * volume).rolling(20, min_periods=5).sum()
    df["vwap_20"] = rolling_vwap_value / rolling_volume
    df["vwap_distance"] = ((close - df["vwap_20"]) / close.replace(0, np.nan)).fillna(0.0)
    reclaimed = (close > df["vwap_20"]) & (close.shift(1) <= df["vwap_20"].shift(1))
    rejected = (close < df["vwap_20"]) & (close.shift(1) >= df["vwap_20"].shift(1))
    df["vwap_cross_score"] = np.select([reclaimed, rejected], [1.0, -1.0], default=0.0)

    prev_high_5 = high.shift(1).rolling(5, min_periods=3).max()
    prev_low_5 = low.shift(1).rolling(5, min_periods=3).min()
    price_range = (prev_high_5 - prev_low_5).replace(0, np.nan)
    df["opening_range_score"] = ((close - ((prev_high_5 + prev_low_5) / 2.0)) / price_range).clip(-1, 1).fillna(0.0)

    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14, min_periods=5).mean()
    loss = (-delta.clip(upper=0)).rolling(14, min_periods=5).mean()
    rs = gain / loss.replace(0, np.nan)
    df["rsi_14"] = (100.0 - (100.0 / (1.0 + rs))).fillna(50.0).clip(0, 100)
    rsi_oversold = ((35.0 - df["rsi_14"]) / 35.0).clip(lower=0, upper=1)
    rsi_overbought = ((df["rsi_14"] - 65.0) / 35.0).clip(lower=0, upper=1)
    price_slope = close.diff(5)
    rsi_slope = df["rsi_14"].diff(5)
    divergence = np.where((price_slope < 0) & (rsi_slope > 0), 0.25, 0.0)
    divergence = np.where((price_slope > 0) & (rsi_slope < 0), -0.25, divergence)
    df["rsi_reversal_score"] = (rsi_oversold - rsi_overbought + divergence).clip(-1, 1)

    volume_mean_20 = volume.rolling(20, min_periods=5).mean()
    df["volume_surge_ratio"] = (df["volume"] / volume_mean_20.replace(0, np.nan)).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    direction = np.sign(close.diff().fillna(0.0))
    df["obv"] = (direction * df["volume"].fillna(0)).cumsum()
    obv_norm = df["obv"].abs().rolling(20, min_periods=5).max().replace(0, np.nan)
    df["obv_slope_5"] = (df["obv"].diff(5) / obv_norm).replace([np.inf, -np.inf], np.nan).fillna(0.0).clip(-1, 1)

    prev_close = close.shift(1)
    true_range = pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    df["atr_14"] = true_range.rolling(14, min_periods=5).mean()
    df["atr_pct"] = (df["atr_14"] / close.replace(0, np.nan)).replace([np.inf, -np.inf], np.nan).fillna(0.0)
    sma20 = close.rolling(20, min_periods=10).mean()
    std20 = close.rolling(20, min_periods=10).std(ddof=0)
    bb_upper = sma20 + 2.0 * std20
    bb_lower = sma20 - 2.0 * std20
    df["bollinger_width_pct"] = ((bb_upper - bb_lower) / sma20.replace(0, np.nan)).fillna(0.0)
    width_base = df["bollinger_width_pct"].rolling(60, min_periods=20).mean()
    df["volatility_expansion_score"] = (
        (df["bollinger_width_pct"] / width_base.replace(0, np.nan)) - 1.0
    ).replace([np.inf, -np.inf], np.nan).fillna(0.0).clip(-1, 1)

    donchian_high = high.shift(1).rolling(20, min_periods=10).max()
    donchian_low = low.shift(1).rolling(20, min_periods=10).min()
    df["donchian_breakout_score"] = np.select(
        [close > donchian_high, close < donchian_low],
        [1.0, -1.0],
        default=0.0,
    )
    ema20 = close.ewm(span=20, adjust=False, min_periods=10).mean()
    ema50 = close.ewm(span=50, adjust=False, min_periods=20).mean()
    df["ema_trend_score"] = ((ema20 - ema50) / close.replace(0, np.nan) * 20.0).clip(-1, 1).fillna(0.0)

    for col in FEATURE_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce").replace([np.inf, -np.inf], np.nan).fillna(0.0)
    return df


def build_supervised_frame(data: pd.DataFrame, *, horizons: tuple[int, ...] = (1, 5)) -> SupervisedFrame:
    df = build_feature_frame(data)
    if df.empty:
        return SupervisedFrame(frame=df, feature_columns=FEATURE_COLUMNS.copy())

    for horizon in horizons:
        future_close = df["close"].shift(-horizon)
        future_high = df["high"].shift(-1).rolling(horizon, min_periods=1).max().shift(-(horizon - 1))
        future_low = df["low"].shift(-1).rolling(horizon, min_periods=1).min().shift(-(horizon - 1))
        base = df["close"].replace(0, np.nan)
        df[f"y_return_{horizon}"] = ((future_close / base) - 1.0).replace([np.inf, -np.inf], np.nan)
        df[f"y_high_{horizon}"] = ((future_high / base) - 1.0).replace([np.inf, -np.inf], np.nan)
        df[f"y_low_{horizon}"] = ((future_low / base) - 1.0).replace([np.inf, -np.inf], np.nan)
        df[f"y_direction_{horizon}"] = np.select(
            [df[f"y_return_{horizon}"] > 0, df[f"y_return_{horizon}"] < 0],
            [1, -1],
            default=0,
        )
    return SupervisedFrame(frame=df, feature_columns=FEATURE_COLUMNS.copy())


def latest_factor_contributions(feature_frame: pd.DataFrame) -> list[dict[str, Any]]:
    if feature_frame.empty:
        return []
    row = feature_frame.iloc[-1]
    factors = [
        (
            "VWAP reclaim/reject",
            float(row["vwap_distance"] + row["vwap_cross_score"] * 0.5),
            float(row["vwap_distance"]),
            "Price location and recent cross around rolling VWAP.",
        ),
        (
            "Opening range breakout",
            float(row["opening_range_score"]),
            float(row["opening_range_score"]),
            "Close relative to the recent range midpoint.",
        ),
        (
            "RSI reversal/divergence",
            float(row["rsi_reversal_score"]),
            float(row["rsi_14"]),
            "RSI reversal pressure and a compact divergence proxy.",
        ),
        (
            "Volume surge plus OBV",
            float((min(float(row["volume_surge_ratio"]) / 3.0, 1.0) * np.sign(row["obv_slope_5"]))),
            float(row["volume_surge_ratio"]),
            "Relative volume with OBV slope confirmation.",
        ),
        (
            "ATR/Bollinger volatility expansion",
            float(row["volatility_expansion_score"] * np.sign(row["return_5"])),
            float(row["bollinger_width_pct"]),
            "Volatility expansion aligned with recent price direction.",
        ),
        (
            "Donchian/EMA trend breakout",
            float(row["donchian_breakout_score"] * 0.7 + row["ema_trend_score"] * 0.3),
            float(row["ema_trend_score"]),
            "Donchian breakout state and EMA trend alignment.",
        ),
    ]
    output: list[dict[str, Any]] = []
    for name, score, value, description in factors:
        clipped = max(-1.0, min(1.0, score))
        if clipped > 0.05:
            direction = "LONG"
        elif clipped < -0.05:
            direction = "SHORT"
        else:
            direction = "NEUTRAL"
        output.append(
            {
                "name": name,
                "value": float(value),
                "score": float(clipped),
                "direction": direction,
                "description": description,
            }
        )
    return output
