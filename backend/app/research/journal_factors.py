"""Past-only indicators for one ordered candle series with a consistent basis."""
from __future__ import annotations

import numpy as np
import pandas as pd


def wilder_average(values: pd.Series, period: int = 14) -> pd.Series:
    """Seed with a full simple mean, then use Wilder's recursive smoothing.

    Missing values break a segment and require a new complete seed. This keeps
    missing source values from becoming silently forward-filled observations.
    """
    if period < 1:
        raise ValueError("period must be positive")
    data = values.to_numpy(dtype=float)
    output = np.full(len(data), np.nan)
    seed: list[float] = []
    previous = np.nan
    for i, value in enumerate(data):
        if not np.isfinite(value):
            seed = []
            previous = np.nan
            continue
        if np.isnan(previous):
            seed.append(float(value))
            if len(seed) == period:
                previous = float(np.mean(seed))
                output[i] = previous
        else:
            previous = (previous * (period - 1) + value) / period
            output[i] = previous
    return pd.Series(output, index=values.index, name=values.name)


def wilder_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gains = wilder_average(delta.clip(lower=0), period)
    losses = wilder_average((-delta).clip(lower=0), period)
    total = gains + losses
    rsi = (100 * gains / total).where(total != 0, 50.0)
    return rsi.where(gains.notna() & losses.notna()).rename(f"rsi_{period}")


def compute_factors(bars: list[dict]) -> list[dict[str, float | None]]:
    """Use completed warm-ups and the first close as the recursive EMA seed."""
    close = pd.Series([bar["close"] for bar in bars], dtype=float)
    fast = close.ewm(span=12, adjust=False, min_periods=12).mean()
    slow = close.ewm(span=26, adjust=False, min_periods=26).mean()
    macd = fast - slow
    signal = macd.ewm(span=9, adjust=False, min_periods=9).mean()
    values = pd.DataFrame({"rsi": wilder_rsi(close), "macd": macd, "signal": signal,
                           "histogram": macd - signal})
    return values.astype(object).where(values.notna(), None).to_dict("records")
