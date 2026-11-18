"""Past-only indicators for one ordered candle series with a consistent basis."""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.research.sessions import sessions_between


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


def _price_factors(frame: pd.DataFrame) -> pd.DataFrame:
    close = frame["close"]
    fast = close.ewm(span=12, adjust=False, min_periods=12).mean()
    slow = close.ewm(span=26, adjust=False, min_periods=26).mean()
    macd = fast - slow
    signal = macd.ewm(span=9, adjust=False, min_periods=9).mean()
    previous = close.shift(1)
    change = close.pct_change(fill_method=None) * 100
    ranges = pd.concat([frame.high - frame.low, (frame.high - previous).abs(),
                        (frame.low - previous).abs()], axis=1)
    return pd.DataFrame({
        "rsi": wilder_rsi(close), "macd": macd, "signal": signal, "histogram": macd - signal,
        "ema20": close.ewm(span=20, adjust=False, min_periods=20).mean(),
        "atr14": wilder_average(ranges.max(axis=1), 14), "return_pct": change,
        "drawdown60_pct": (close / close.rolling(60).max() - 1) * 100,
        "volatility20_pct": change.rolling(20).std(ddof=1),
    })


def compute_factors(bars: list[dict], interval: str = "1d") -> list[dict[str, float | None]]:
    """Warm up recursive indicators on ordered bars of one listing and price basis.

    Within-day indicators restart across exchange sessions and missing intraday
    bars. Intraday relative volume uses prior bars at the same Eastern minute
    and session, so the opening auction is never compared with midday volume.
    """
    if not bars:
        return []
    frame = pd.DataFrame(bars)
    frame["volume"] = frame["volume"].astype(float)
    minutes = {"1m": 1, "2m": 2, "5m": 5, "15m": 15, "30m": 30, "1h": 60}.get(interval)
    if minutes:
        local = pd.to_datetime(frame.timestamp, utc=True).dt.tz_convert("America/New_York")
        day, session = local.dt.date, frame.session
        breaks = day.ne(day.shift()) | session.ne(session.shift()) | local.diff().ne(pd.Timedelta(minutes=minutes))
        result = pd.concat([_price_factors(group) for _, group in frame.groupby(breaks.cumsum(), sort=False)]).sort_index()
        slot = local.dt.hour * 60 + local.dt.minute
        prior = frame.volume.groupby([session, slot]).transform(lambda col: col.shift().rolling(20).mean())
    elif interval == "1d":
        days = pd.to_datetime(frame.timestamp, utc=True).dt.tz_convert("America/New_York").dt.date
        ordinal = {day: i for i, day in enumerate(sessions_between(days.min(), days.max()))}
        positions = days.map(ordinal).dropna()
        # Never turn a multi-session move across missing observations into a daily return.
        segments = positions.diff().ne(1).cumsum()
        eligible = frame.loc[positions.index]
        pieces = [_price_factors(group) for _, group in eligible.groupby(segments, sort=False)]
        result = (pd.concat(pieces) if pieces else _price_factors(frame.iloc[:0])).reindex(frame.index)
        prior = eligible.volume.groupby(segments).transform(lambda v: v.shift().rolling(20).mean())
    else:
        result = _price_factors(frame)
        prior = frame.volume.shift(1).rolling(20).mean()
    result["relative_volume20"] = frame.volume.div(prior.where(prior > 0))
    return result.astype(object).where(result.notna(), None).to_dict("records")
