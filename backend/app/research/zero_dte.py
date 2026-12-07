from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Literal

import numpy as np
import pandas as pd

from app.training.features import build_feature_frame, latest_factor_contributions

Direction = Literal["CALL", "PUT", "NO_TRADE"]
ScoreFunction = Callable[[pd.Series, pd.Series | None], float]
ExitProfile = tuple[str, float | None, float | None]
POSITION_FRACTION = 0.01

EXIT_PROFILES: tuple[ExitProfile, ...] = (
    ("close", None, None),
    ("target50_hold", 0.50, None),
    ("target100_hold", 1.00, None),
    ("target150_hold", 1.50, None),
    ("target50_stop50", 0.50, -0.50),
    ("target100_stop50", 1.00, -0.50),
    ("target150_stop60", 1.50, -0.60),
)

NYSE_FULL_DAY_HOLIDAYS_2026 = {
    date(2026, 1, 1),
    date(2026, 1, 19),
    date(2026, 2, 16),
    date(2026, 4, 3),
    date(2026, 5, 25),
    date(2026, 6, 19),
    date(2026, 7, 3),
    date(2026, 9, 7),
    date(2026, 11, 26),
    date(2026, 12, 25),
}

LIQUID_UNIVERSE = [
    "SPY",
    "QQQ",
    "IWM",
    "DIA",
    "AAPL",
    "MSFT",
    "NVDA",
    "TSLA",
    "META",
    "AMZN",
    "GOOGL",
    "AMD",
    "AVGO",
    "COIN",
    "MSTR",
    "NFLX",
    "PLTR",
    "SMCI",
    "MU",
    "INTC",
    "BA",
    "UBER",
    "SHOP",
]


@dataclass
class BacktestMetrics:
    trades: int = 0
    win_rate: float = 0.0
    expectancy: float = 0.0
    median_return: float = 0.0
    profit_factor: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    max_drawdown_pct: float = 0.0
    total_return_pct: float = 0.0
    p95_loss: float = 0.0
    return_std: float = 0.0
    expectancy_std_error: float = 0.0
    expectancy_zscore: float = 0.0
    positive_expectancy_confidence: float = 0.0
    position_fraction: float = POSITION_FRACTION
    position_sized_expectancy: float = 0.0
    position_sized_total_return_pct: float = 0.0
    position_sized_max_drawdown_pct: float = 0.0
    position_sized_p95_loss: float = 0.0


@dataclass
class StrategyResult:
    name: str
    direction: Direction
    score: float
    metrics: BacktestMetrics
    latest_signal: dict[str, Any] = field(default_factory=dict)


@dataclass
class ContractCandidate:
    ticker: str
    expiration: str
    side: Direction
    contract_symbol: str
    strike: float
    bid: float | None
    ask: float | None
    mid: float | None
    volume: int | None
    open_interest: int | None
    implied_volatility: float | None
    moneyness_pct: float | None
    reason: str


@dataclass
class TickerResearch:
    ticker: str
    last_close: float | None
    last_daily_bar: str | None
    results: list[StrategyResult]
    factors: list[dict[str, Any]]
    candidate: ContractCandidate | None = None
    contract_audit: dict[str, Any] = field(default_factory=dict)
    shadow_candidate: ContractCandidate | None = None
    shadow_contract_audit: dict[str, Any] = field(default_factory=dict)
    rolling_candidate: ContractCandidate | None = None
    rolling_contract_audit: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


@dataclass
class ResearchReport:
    generated_at: str
    requested_target_date: str | None
    target_trade_date: str | None
    market_open_available: bool
    calendar_note: str
    target_expiration: str | None
    tickers: list[TickerResearch]
    notes: list[str]


def normalize_ohlcv(data: pd.DataFrame) -> pd.DataFrame:
    if data is None or data.empty:
        return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])
    df = data.reset_index().copy()
    rename = {
        "Date": "timestamp",
        "Datetime": "timestamp",
        "Open": "open",
        "High": "high",
        "Low": "low",
        "Close": "close",
        "Volume": "volume",
    }
    df = df.rename(columns=rename)
    if "timestamp" not in df.columns:
        first = df.columns[0]
        df = df.rename(columns={first: "timestamp"})
    keep = ["timestamp", "open", "high", "low", "close", "volume"]
    for col in keep:
        if col not in df.columns:
            df[col] = 0 if col != "timestamp" else pd.NaT
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    for col in ["open", "high", "low", "close", "volume"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.dropna(subset=["timestamp", "open", "high", "low", "close"]).sort_values("timestamp").reset_index(drop=True)


def parse_target_date(value: str | None) -> date:
    if value:
        return date.fromisoformat(value)
    return date.today()


def is_regular_equity_session(day: date) -> bool:
    if day.weekday() >= 5:
        return False
    if day.year == 2026 and day in NYSE_FULL_DAY_HOLIDAYS_2026:
        return False
    return True


def next_regular_equity_session(day: date) -> date:
    cursor = day
    while not is_regular_equity_session(cursor):
        cursor += timedelta(days=1)
    return cursor


def calendar_note_for_target(day: date) -> tuple[bool, str, date | None]:
    if is_regular_equity_session(day):
        return True, f"{day.isoformat()} is a regular U.S. equity session date in the local calendar.", day
    next_session = next_regular_equity_session(day + timedelta(days=1))
    if day.weekday() >= 5:
        reason = "weekend"
    elif day.year == 2026 and day in NYSE_FULL_DAY_HOLIDAYS_2026:
        reason = "NYSE full-day holiday"
    else:
        reason = "non-trading day"
    return (
        False,
        f"{day.isoformat()} is a {reason}; no regular U.S. equity market open exists for a 0DTE entry. "
        f"The next regular session is {next_session.isoformat()}.",
        None,
    )


def _feature_ready_frame(daily: pd.DataFrame) -> pd.DataFrame:
    prepared = daily.rename(
        columns={
            "timestamp": "Datetime",
            "open": "Open",
            "high": "High",
            "low": "Low",
            "close": "Close",
            "volume": "Volume",
        }
    )
    return build_feature_frame(prepared)


def _trend_score(row: pd.Series, _: pd.Series | None = None) -> float:
    return float(
        np.clip(
            float(row.get("donchian_breakout_score", 0.0)) * 0.70
            + float(row.get("ema_trend_score", 0.0)) * 0.30,
            -1.0,
            1.0,
        )
    )


def _volume_obv_score(row: pd.Series, _: pd.Series | None = None) -> float:
    return float(
        np.clip(
            float(row.get("obv_slope_5", 0.0)) * min(float(row.get("volume_surge_ratio", 0.0)) / 3.0, 1.0),
            -1.0,
            1.0,
        )
    )


def _vwap_score(row: pd.Series, _: pd.Series | None = None) -> float:
    return float(
        np.clip(
            float(row.get("vwap_distance", 0.0)) * 4.0 + float(row.get("vwap_cross_score", 0.0)) * 0.30,
            -1.0,
            1.0,
        )
    )


def _opening_range_score(row: pd.Series, _: pd.Series | None = None) -> float:
    return float(np.clip(float(row.get("opening_range_score", 0.0)), -1.0, 1.0))


def _rsi_reversal_score(row: pd.Series, _: pd.Series | None = None) -> float:
    return float(np.clip(float(row.get("rsi_reversal_score", 0.0)), -1.0, 1.0))


def _volatility_score(row: pd.Series, _: pd.Series | None = None) -> float:
    return float(
        np.clip(
            float(row.get("volatility_expansion_score", 0.0)) * np.sign(float(row.get("return_5", 0.0))),
            -1.0,
            1.0,
        )
    )


def _trend_volume_score(row: pd.Series, _: pd.Series | None = None) -> float:
    trend = _trend_score(row)
    volume = _volume_obv_score(row)
    confirmed_volume = volume if np.sign(trend) == np.sign(volume) else 0.0
    return float(np.clip(trend * 0.72 + confirmed_volume * 0.28, -1.0, 1.0))


def _trend_vwap_score(row: pd.Series, _: pd.Series | None = None) -> float:
    return float(
        np.clip(
            _trend_score(row) * 0.55 + _vwap_score(row) * 0.25 + _opening_range_score(row) * 0.20,
            -1.0,
            1.0,
        )
    )


def _reversal_volume_score(row: pd.Series, _: pd.Series | None = None) -> float:
    reversal = _rsi_reversal_score(row)
    volume = _volume_obv_score(row)
    confirmed_volume = volume if np.sign(reversal) == np.sign(volume) else 0.0
    return float(np.clip(reversal * 0.75 + confirmed_volume * 0.25, -1.0, 1.0))


def _volatility_breakout_score(row: pd.Series, _: pd.Series | None = None) -> float:
    return float(
        np.clip(
            _volatility_score(row) * 0.45 + _trend_score(row) * 0.35 + _opening_range_score(row) * 0.20,
            -1.0,
            1.0,
        )
    )


def _same_sign_consensus(values: list[float], *, min_votes: int = 2) -> float:
    if not values:
        return 0.0
    pos_values = [value for value in values if value > 0]
    neg_values = [abs(value) for value in values if value < 0]
    if len(pos_values) >= min_votes and len(pos_values) >= len(neg_values):
        return float(np.clip(sum(pos_values) / len(values), 0.0, 1.0))
    if len(neg_values) >= min_votes and len(neg_values) > len(pos_values):
        return float(np.clip(-sum(neg_values) / len(values), -1.0, 0.0))
    return 0.0


def _trend_consensus_score(row: pd.Series, _: pd.Series | None = None) -> float:
    return _same_sign_consensus(
        [
            _trend_score(row),
            _trend_volume_score(row),
            _trend_vwap_score(row),
        ]
    )


def _breakout_consensus_score(row: pd.Series, _: pd.Series | None = None) -> float:
    return _same_sign_consensus(
        [
            _trend_score(row),
            _opening_range_score(row),
            _volatility_breakout_score(row),
        ]
    )


def _reversal_consensus_score(row: pd.Series, _: pd.Series | None = None) -> float:
    return _same_sign_consensus(
        [
            _rsi_reversal_score(row),
            _reversal_volume_score(row),
            -_trend_score(row),
        ]
    )


def _gap_continuation_score(signal_row: pd.Series, trade_row: pd.Series | None = None) -> float:
    if trade_row is None:
        return 0.0
    previous_close = float(signal_row.get("close", 0.0))
    trade_open = float(trade_row.get("open", 0.0))
    atr_pct = max(float(signal_row.get("atr_pct", 0.0)), 0.003)
    if previous_close <= 0 or trade_open <= 0:
        return 0.0
    gap_pct = (trade_open / previous_close) - 1.0
    return float(np.clip(gap_pct / max(atr_pct, 0.003), -1.0, 1.0))


def _gap_reversion_score(signal_row: pd.Series, trade_row: pd.Series | None = None) -> float:
    return -_gap_continuation_score(signal_row, trade_row)


SCORE_FUNCTIONS: dict[str, ScoreFunction] = {
    "composite": lambda row, trade_row=None: _composite_score(row, trade_row),
    "trend": _trend_score,
    "volume_obv": _volume_obv_score,
    "vwap": _vwap_score,
    "opening_range": _opening_range_score,
    "rsi_reversal": _rsi_reversal_score,
    "volatility": _volatility_score,
    "trend_volume": _trend_volume_score,
    "trend_vwap": _trend_vwap_score,
    "reversal_volume": _reversal_volume_score,
    "volatility_breakout": _volatility_breakout_score,
    "trend_consensus": _trend_consensus_score,
    "breakout_consensus": _breakout_consensus_score,
    "reversal_consensus": _reversal_consensus_score,
    "gap_continuation": _gap_continuation_score,
    "gap_reversion": _gap_reversion_score,
}


def _same_sign_consensus_vector(values: list[np.ndarray], *, min_votes: int = 2) -> np.ndarray:
    if not values:
        return np.array([], dtype=float)
    matrix = np.vstack(values).astype(float)
    pos = np.where(matrix > 0, matrix, 0.0)
    neg = np.where(matrix < 0, -matrix, 0.0)
    pos_votes = (matrix > 0).sum(axis=0)
    neg_votes = (matrix < 0).sum(axis=0)
    pos_score = pos.sum(axis=0) / matrix.shape[0]
    neg_score = neg.sum(axis=0) / matrix.shape[0]
    consensus = np.zeros(matrix.shape[1], dtype=float)
    pos_mask = (pos_votes >= min_votes) & (pos_votes >= neg_votes)
    neg_mask = (neg_votes >= min_votes) & (neg_votes > pos_votes)
    consensus[pos_mask] = pos_score[pos_mask]
    consensus[neg_mask] = -neg_score[neg_mask]
    return np.clip(consensus, -1.0, 1.0)


def _score_vector(score_name: str, frame: pd.DataFrame) -> np.ndarray:
    if score_name == "trend":
        return np.clip(
            frame["donchian_breakout_score"].astype(float).to_numpy() * 0.70
            + frame["ema_trend_score"].astype(float).to_numpy() * 0.30,
            -1.0,
            1.0,
        )
    if score_name == "volume_obv":
        return np.clip(
            frame["obv_slope_5"].astype(float).to_numpy()
            * np.minimum(frame["volume_surge_ratio"].astype(float).to_numpy() / 3.0, 1.0),
            -1.0,
            1.0,
        )
    if score_name == "vwap":
        return np.clip(
            frame["vwap_distance"].astype(float).to_numpy() * 4.0
            + frame["vwap_cross_score"].astype(float).to_numpy() * 0.30,
            -1.0,
            1.0,
        )
    if score_name == "opening_range":
        return np.clip(frame["opening_range_score"].astype(float).to_numpy(), -1.0, 1.0)
    if score_name == "rsi_reversal":
        return np.clip(frame["rsi_reversal_score"].astype(float).to_numpy(), -1.0, 1.0)
    if score_name == "volatility":
        return np.clip(
            frame["volatility_expansion_score"].astype(float).to_numpy()
            * np.sign(frame["return_5"].astype(float).to_numpy()),
            -1.0,
            1.0,
        )
    if score_name == "trend_volume":
        trend = _score_vector("trend", frame)
        volume = _score_vector("volume_obv", frame)
        confirmed_volume = np.where(np.sign(trend) == np.sign(volume), volume, 0.0)
        return np.clip(trend * 0.72 + confirmed_volume * 0.28, -1.0, 1.0)
    if score_name == "trend_vwap":
        return np.clip(
            _score_vector("trend", frame) * 0.55
            + _score_vector("vwap", frame) * 0.25
            + _score_vector("opening_range", frame) * 0.20,
            -1.0,
            1.0,
        )
    if score_name == "reversal_volume":
        reversal = _score_vector("rsi_reversal", frame)
        volume = _score_vector("volume_obv", frame)
        confirmed_volume = np.where(np.sign(reversal) == np.sign(volume), volume, 0.0)
        return np.clip(reversal * 0.75 + confirmed_volume * 0.25, -1.0, 1.0)
    if score_name == "volatility_breakout":
        return np.clip(
            _score_vector("volatility", frame) * 0.45
            + _score_vector("trend", frame) * 0.35
            + _score_vector("opening_range", frame) * 0.20,
            -1.0,
            1.0,
        )
    if score_name == "trend_consensus":
        return _same_sign_consensus_vector(
            [
                _score_vector("trend", frame),
                _score_vector("trend_volume", frame),
                _score_vector("trend_vwap", frame),
            ]
        )
    if score_name == "breakout_consensus":
        return _same_sign_consensus_vector(
            [
                _score_vector("trend", frame),
                _score_vector("opening_range", frame),
                _score_vector("volatility_breakout", frame),
            ]
        )
    if score_name == "reversal_consensus":
        return _same_sign_consensus_vector(
            [
                _score_vector("rsi_reversal", frame),
                _score_vector("reversal_volume", frame),
                -_score_vector("trend", frame),
            ]
        )

    close = frame["close"].astype(float)
    next_open = frame["open"].astype(float).shift(-1)
    atr = frame["atr_pct"].astype(float).clip(lower=0.003)
    gap = ((next_open / close.replace(0, np.nan)) - 1.0) / atr
    gap_score = np.clip(gap.replace([np.inf, -np.inf], np.nan).fillna(0.0).to_numpy(), -1.0, 1.0)
    if score_name == "gap_continuation":
        return gap_score
    if score_name == "gap_reversion":
        return -gap_score
    if score_name == "composite":
        return np.clip(
            frame["donchian_breakout_score"].astype(float).to_numpy() * 0.38
            + frame["ema_trend_score"].astype(float).to_numpy() * 0.26
            + _score_vector("volume_obv", frame) * 0.18
            + _score_vector("vwap", frame) * 0.16
            + _score_vector("opening_range", frame) * 0.14
            + _score_vector("rsi_reversal", frame) * 0.12
            + _score_vector("volatility", frame) * 0.12
            + gap_score * 0.10,
            -1.0,
            1.0,
        )
    raise ValueError(f"unknown 0DTE score '{score_name}'")


def _composite_score(row: pd.Series, trade_row: pd.Series | None = None) -> float:
    trend = float(row.get("donchian_breakout_score", 0.0)) * 0.38 + float(row.get("ema_trend_score", 0.0)) * 0.26
    volume = float(row.get("obv_slope_5", 0.0)) * min(float(row.get("volume_surge_ratio", 0.0)) / 3.0, 1.0) * 0.18
    vwap = (float(row.get("vwap_distance", 0.0)) * 4.0 + float(row.get("vwap_cross_score", 0.0)) * 0.30) * 0.16
    opening_range = float(row.get("opening_range_score", 0.0)) * 0.14
    reversal = float(row.get("rsi_reversal_score", 0.0)) * 0.12
    volatility = float(row.get("volatility_expansion_score", 0.0)) * np.sign(float(row.get("return_5", 0.0))) * 0.12
    gap = _gap_continuation_score(row, trade_row) * 0.10 if trade_row is not None else 0.0
    return float(np.clip(trend + volume + vwap + opening_range + reversal + volatility + gap, -1.0, 1.0))


def _option_proxy_return(
    *,
    direction: Direction,
    open_price: float,
    high: float,
    low: float,
    close: float,
    premium_pct: float,
    strike_offset_pct: float,
) -> float:
    if direction == "CALL":
        strike = open_price * (1.0 + strike_offset_pct)
        intrinsic = max(close - strike, 0.0)
    elif direction == "PUT":
        strike = open_price * (1.0 - strike_offset_pct)
        intrinsic = max(strike - close, 0.0)
    else:
        return 0.0
    premium = max(open_price * premium_pct, 0.01)
    return (intrinsic - premium) / premium


def _session_path_return(
    *,
    direction: Direction,
    open_price: float,
    high: float,
    low: float,
    close: float,
) -> dict[str, float]:
    if direction == "CALL":
        return {
            "underlying_return": (close / open_price) - 1.0,
            "max_favorable": (high / open_price) - 1.0,
            "max_adverse": (low / open_price) - 1.0,
        }
    if direction == "PUT":
        return {
            "underlying_return": (open_price / close) - 1.0,
            "max_favorable": (open_price / low) - 1.0 if low > 0 else 0.0,
            "max_adverse": (open_price / high) - 1.0 if high > 0 else 0.0,
        }
    return {"underlying_return": 0.0, "max_favorable": 0.0, "max_adverse": 0.0}


def build_open_backtest(
    daily: pd.DataFrame,
    *,
    threshold: float,
    strike_offset_pct: float,
    score_name: str = "composite",
    prepared_daily: pd.DataFrame | None = None,
    score_values: np.ndarray | None = None,
    exit_profile: str = "close",
    target_return: float | None = None,
    stop_return: float | None = None,
    recent_window_bars: int = 252,
) -> tuple[StrategyResult, pd.DataFrame]:
    score_fn = SCORE_FUNCTIONS.get(score_name)
    if score_fn is None:
        raise ValueError(f"unknown 0DTE score '{score_name}'")
    name = (
        f"prior-close-open-0dte-{score_name}-th{threshold:.2f}-"
        f"otm{strike_offset_pct:.3f}-exit{exit_profile}"
    )
    merged = prepared_daily.copy() if prepared_daily is not None else _prepare_daily_with_features(daily)
    if len(merged) < 90:
        return (
            StrategyResult(
                name=name,
                direction="NO_TRADE",
                score=0.0,
                metrics=BacktestMetrics(),
                latest_signal={"reason": "insufficient_daily_rows"},
            ),
            pd.DataFrame(),
        )

    abs_oc = (merged["close"] / merged["open"] - 1.0).abs().rolling(20, min_periods=10).mean()
    atr_pct = ((merged["high"] - merged["low"]) / merged["close"].replace(0, np.nan)).rolling(20, min_periods=10).mean()

    if score_values is not None:
        scores = np.asarray(score_values, dtype=float)
        if len(scores) != len(merged):
            raise ValueError("score_values length must match prepared daily frame")
    else:
        scores = _score_vector(score_name, merged)
    idx = np.arange(60, len(merged) - 1)
    idx = idx[np.abs(scores[idx]) >= threshold]
    trade = merged.iloc[idx + 1].reset_index(drop=True)
    signal_scores = scores[idx]
    valid = (trade["open"].astype(float).to_numpy() > 0) & (trade["close"].astype(float).to_numpy() > 0)
    if len(idx) and valid.any():
        idx = idx[valid]
        trade = trade.loc[valid].reset_index(drop=True)
        signal_scores = signal_scores[valid]
        directions = np.where(signal_scores > 0, "CALL", "PUT")
        open_price = trade["open"].astype(float).to_numpy()
        close = trade["close"].astype(float).to_numpy()
        high = trade["high"].astype(float).to_numpy()
        low = trade["low"].astype(float).to_numpy()
        premium_pct = np.maximum.reduce(
            [
                abs_oc.iloc[idx].fillna(0.0).to_numpy(dtype=float) * 0.55,
                atr_pct.iloc[idx].fillna(0.0).to_numpy(dtype=float) * 0.22,
                np.full(len(idx), 0.0025, dtype=float),
            ]
        )
        call_strike = open_price * (1.0 + strike_offset_pct)
        put_strike = open_price * (1.0 - strike_offset_pct)
        close_intrinsic = np.where(
            directions == "CALL",
            np.maximum(close - call_strike, 0.0),
            np.maximum(put_strike - close, 0.0),
        )
        premium = np.maximum(open_price * premium_pct, 0.01)
        option_return_close = (close_intrinsic - premium) / premium
        favorable_intrinsic = np.where(
            directions == "CALL",
            np.maximum(high - call_strike, 0.0),
            np.maximum(put_strike - low, 0.0),
        )
        adverse_intrinsic = np.where(
            directions == "CALL",
            np.maximum(low - call_strike, 0.0),
            np.maximum(put_strike - high, 0.0),
        )
        max_favorable_option_return = (favorable_intrinsic - premium) / premium
        max_adverse_option_return = (adverse_intrinsic - premium) / premium
        if target_return is None and stop_return is None:
            option_return = option_return_close
            exit_reasons = np.full(len(option_return), "close")
        else:
            hit_target = (
                max_favorable_option_return >= target_return
                if target_return is not None
                else np.full(len(option_return_close), False)
            )
            hit_stop = (
                max_adverse_option_return <= stop_return
                if stop_return is not None
                else np.full(len(option_return_close), False)
            )
            option_return = np.where(
                hit_stop,
                stop_return if stop_return is not None else option_return_close,
                np.where(hit_target, target_return if target_return is not None else option_return_close, option_return_close),
            )
            exit_reasons = np.where(hit_stop, "stop", np.where(hit_target, "target", "close"))
        underlying_return = np.where(
            directions == "CALL",
            (close / open_price) - 1.0,
            (open_price / close) - 1.0,
        )
        max_favorable = np.where(
            directions == "CALL",
            (high / open_price) - 1.0,
            np.where(low > 0, (open_price / low) - 1.0, 0.0),
        )
        max_adverse = np.where(
            directions == "CALL",
            (low / open_price) - 1.0,
            np.where(high > 0, (open_price / high) - 1.0, 0.0),
        )
        trades = pd.DataFrame(
            {
                "signal_idx": idx,
                "trade_idx": idx + 1,
                "timestamp": trade["timestamp"],
                "score": signal_scores,
                "direction": directions,
                "open": open_price,
                "high": high,
                "low": low,
                "close": close,
                "premium_pct": premium_pct,
                "option_return": option_return,
                "option_return_close": option_return_close,
                "max_favorable_option_return": max_favorable_option_return,
                "max_adverse_option_return": max_adverse_option_return,
                "exit_profile": exit_profile,
                "exit_reason": exit_reasons,
                "underlying_return": underlying_return,
                "max_favorable": max_favorable,
                "max_adverse": max_adverse,
            }
        )
    else:
        trades = pd.DataFrame()
    metrics = _metrics_from_returns(trades["option_return"].to_numpy() if not trades.empty else np.array([]))
    recent_cutoff = max(60, len(merged) - recent_window_bars)
    recent_trades = trades[trades["trade_idx"] >= recent_cutoff] if not trades.empty else pd.DataFrame()
    recent_metrics = _metrics_from_returns(
        recent_trades["option_return"].to_numpy() if not recent_trades.empty else np.array([])
    )
    latest = merged.iloc[-1]
    latest_score = float(scores[-1])
    direction = "CALL" if latest_score >= threshold else "PUT" if latest_score <= -threshold else "NO_TRADE"
    requires_open_print = score_name.startswith("gap_")
    if requires_open_print:
        direction = "NO_TRADE"
    return (
        StrategyResult(
            name=name,
            direction=direction,
            score=latest_score,
            metrics=metrics,
            latest_signal={
                "timestamp": str(latest["timestamp"]),
                "threshold": threshold,
                "strike_offset_pct": strike_offset_pct,
                "score_name": score_name,
                "exit_profile": exit_profile,
                "target_return": target_return,
                "stop_return": stop_return,
                "requires_open_print": requires_open_print,
                "last_close": float(latest["close"]),
                "atr_pct_20": float(atr_pct.iloc[-1]) if pd.notna(atr_pct.iloc[-1]) else None,
                "mean_abs_open_close_20": float(abs_oc.iloc[-1]) if pd.notna(abs_oc.iloc[-1]) else None,
                "recent_window_bars": recent_window_bars,
                "recent_trades": recent_metrics.trades,
                "recent_win_rate": recent_metrics.win_rate,
                "recent_expectancy": recent_metrics.expectancy,
                "recent_profit_factor": recent_metrics.profit_factor,
                "recent_p95_loss": recent_metrics.p95_loss,
            },
        ),
        trades,
    )


def _prepare_daily_with_features(daily: pd.DataFrame) -> pd.DataFrame:
    if daily.empty:
        return daily.copy()
    features = _feature_ready_frame(daily)
    merged = daily.copy().reset_index(drop=True)
    for col in features.columns:
        if col not in merged.columns:
            merged[col] = features[col].to_numpy()
    return merged


def _rolling_metric_state(returns: np.ndarray) -> dict[str, np.ndarray]:
    returns = np.asarray(returns, dtype=float)
    wins = np.where(returns > 0, 1.0, 0.0)
    gross_profit = np.where(returns > 0, returns, 0.0)
    gross_loss = np.where(returns <= 0, -returns, 0.0)
    return {
        "sum": np.concatenate([[0.0], np.cumsum(returns)]),
        "sum_sq": np.concatenate([[0.0], np.cumsum(np.square(np.clip(returns, -1.0, 10.0)))]),
        "clipped_sum": np.concatenate([[0.0], np.cumsum(np.clip(returns, -1.0, 10.0))]),
        "wins": np.concatenate([[0.0], np.cumsum(wins)]),
        "gross_profit": np.concatenate([[0.0], np.cumsum(gross_profit)]),
        "gross_loss": np.concatenate([[0.0], np.cumsum(gross_loss)]),
    }


def _metrics_from_cumulative(state: dict[str, np.ndarray], start: int, end: int) -> BacktestMetrics:
    count = max(0, end - start)
    if count == 0:
        return BacktestMetrics()
    total = float(state["sum"][end] - state["sum"][start])
    clipped_total = float(state["clipped_sum"][end] - state["clipped_sum"][start])
    sum_sq = float(state["sum_sq"][end] - state["sum_sq"][start])
    wins = float(state["wins"][end] - state["wins"][start])
    gross_profit = float(state["gross_profit"][end] - state["gross_profit"][start])
    gross_loss = float(state["gross_loss"][end] - state["gross_loss"][start])
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else (gross_profit if gross_profit > 0 else 0.0)
    stability_mean = clipped_total / count
    variance = max((sum_sq - (clipped_total * clipped_total / count)) / (count - 1), 0.0) if count > 1 else 0.0
    return_std = math.sqrt(variance)
    std_error = return_std / math.sqrt(count) if return_std > 0 else 0.0
    zscore = stability_mean / std_error if std_error > 0 else 0.0
    confidence = 0.5 * (1.0 + math.erf(zscore / math.sqrt(2.0))) if std_error > 0 else (1.0 if stability_mean > 0 else 0.0)
    return BacktestMetrics(
        trades=count,
        win_rate=wins / count,
        expectancy=total / count,
        profit_factor=float(profit_factor),
        return_std=float(return_std),
        expectancy_std_error=float(std_error),
        expectancy_zscore=float(zscore),
        positive_expectancy_confidence=float(confidence),
    )


def _walk_forward_reject_reason(
    metrics: BacktestMetrics,
    *,
    min_train_trades: int,
    min_train_win_rate: float,
    min_train_profit_factor: float,
) -> str | None:
    if metrics.trades < min_train_trades:
        return "insufficient_train_trades"
    if metrics.expectancy <= 0:
        return "negative_train_expectancy"
    if metrics.profit_factor < min_train_profit_factor:
        return "low_train_profit_factor"
    if metrics.win_rate < min_train_win_rate:
        return "low_train_win_rate"
    return None


def build_walk_forward_selector(
    daily: pd.DataFrame,
    *,
    thresholds: list[float],
    score_names: list[str],
    strike_offsets: tuple[float, ...] = (0.0, 0.0025, 0.005, 0.01),
    exit_profiles: tuple[ExitProfile, ...] = EXIT_PROFILES,
    train_window_bars: int = 504,
    min_train_trades: int = 30,
    min_train_win_rate: float = 0.38,
    min_train_profit_factor: float = 1.05,
) -> tuple[StrategyResult, pd.DataFrame]:
    prepared = _prepare_daily_with_features(daily)
    name = "walk-forward-open-0dte-selector"
    if len(prepared) < train_window_bars + 90:
        return (
            StrategyResult(
                name=name,
                direction="NO_TRADE",
                score=0.0,
                metrics=BacktestMetrics(),
                latest_signal={"reason": "insufficient_daily_rows_for_walk_forward"},
            ),
            pd.DataFrame(),
        )

    variant_trades: dict[str, pd.DataFrame] = {}
    variant_results: dict[str, StrategyResult] = {}
    variant_states: dict[str, dict[str, np.ndarray]] = {}
    score_cache = {score_name: _score_vector(score_name, prepared) for score_name in score_names}
    for score_name in score_names:
        if score_name.startswith("gap_"):
            continue
        for threshold in thresholds:
            for strike_offset in strike_offsets:
                for exit_profile, target_return, stop_return in exit_profiles:
                    result, trades = build_open_backtest(
                        daily,
                        threshold=threshold,
                        strike_offset_pct=strike_offset,
                        score_name=score_name,
                        prepared_daily=prepared,
                        score_values=score_cache[score_name],
                        exit_profile=exit_profile,
                        target_return=target_return,
                        stop_return=stop_return,
                    )
                    if not trades.empty:
                        variant_trades[result.name] = trades.sort_values("trade_idx").reset_index(drop=True)
                        variant_results[result.name] = result

    candidates_by_trade_idx: dict[int, list[tuple[tuple[float, float, float, float], str, pd.Series, BacktestMetrics]]] = {}
    for variant_name, trades in variant_trades.items():
        trade_indexes = trades["trade_idx"].to_numpy(dtype=int)
        returns = trades["option_return"].to_numpy(dtype=float)
        cumulative = _rolling_metric_state(returns)
        variant_states[variant_name] = cumulative
        for row_pos, trade_idx in enumerate(trade_indexes):
            if trade_idx < 60 + train_window_bars:
                continue
            start_pos = int(np.searchsorted(trade_indexes, trade_idx - train_window_bars, side="left"))
            metrics = _metrics_from_cumulative(cumulative, start_pos, row_pos)
            if _walk_forward_reject_reason(
                metrics,
                min_train_trades=min_train_trades,
                min_train_win_rate=min_train_win_rate,
                min_train_profit_factor=min_train_profit_factor,
            ):
                continue
            trade = trades.iloc[row_pos]
            rank = (metrics.expectancy, metrics.profit_factor, metrics.win_rate, abs(float(trade["score"])))
            candidates_by_trade_idx.setdefault(int(trade_idx), []).append((rank, variant_name, trade, metrics))

    records: list[dict[str, Any]] = []
    for trade_idx in sorted(candidates_by_trade_idx):
        candidates = candidates_by_trade_idx[trade_idx]
        if not candidates:
            continue
        _, variant_name, trade, train_metrics = max(candidates, key=lambda item: item[0])
        records.append(
            {
                "timestamp": trade["timestamp"],
                "trade_idx": int(trade["trade_idx"]),
                "variant": variant_name,
                "direction": str(trade["direction"]),
                "score": float(trade["score"]),
                "option_return": float(trade["option_return"]),
                "train_trades": train_metrics.trades,
                "train_win_rate": train_metrics.win_rate,
                "train_expectancy": train_metrics.expectancy,
                "train_profit_factor": train_metrics.profit_factor,
                "train_expectancy_zscore": train_metrics.expectancy_zscore,
                "train_positive_expectancy_confidence": train_metrics.positive_expectancy_confidence,
            }
        )

    selected = pd.DataFrame(records)
    metrics = _metrics_from_returns(selected["option_return"].to_numpy() if not selected.empty else np.array([]))
    latest_candidates: list[tuple[tuple[float, float, float, float], StrategyResult, BacktestMetrics]] = []
    rejection_counts = {
        "no_active_signal": 0,
        "insufficient_train_trades": 0,
        "negative_train_expectancy": 0,
        "low_train_profit_factor": 0,
        "low_train_win_rate": 0,
    }
    latest_rejections: list[dict[str, Any]] = []
    latest_idx = len(prepared) - 1
    for variant_name, result in variant_results.items():
        if result.direction == "NO_TRADE":
            rejection_counts["no_active_signal"] += 1
            continue
        trades = variant_trades[variant_name]
        trade_indexes = trades["trade_idx"].to_numpy(dtype=int)
        end_pos = int(np.searchsorted(trade_indexes, latest_idx + 1, side="left"))
        start_pos = int(np.searchsorted(trade_indexes, latest_idx - train_window_bars, side="left"))
        train_metrics = _metrics_from_cumulative(variant_states[variant_name], start_pos, end_pos)
        reject_reason = _walk_forward_reject_reason(
            train_metrics,
            min_train_trades=min_train_trades,
            min_train_win_rate=min_train_win_rate,
            min_train_profit_factor=min_train_profit_factor,
        )
        if reject_reason:
            rejection_counts[reject_reason] += 1
            latest_rejections.append(
                {
                    "variant": variant_name,
                    "direction": result.direction,
                    "score": result.score,
                    "reason": reject_reason,
                    "train_trades": train_metrics.trades,
                    "train_win_rate": train_metrics.win_rate,
                    "train_expectancy": train_metrics.expectancy,
                    "train_profit_factor": train_metrics.profit_factor,
                    "train_expectancy_zscore": train_metrics.expectancy_zscore,
                    "train_positive_expectancy_confidence": train_metrics.positive_expectancy_confidence,
                }
            )
            continue
        rank = (
            train_metrics.expectancy,
            train_metrics.profit_factor,
            train_metrics.win_rate,
            abs(result.score),
        )
        latest_candidates.append((rank, result, train_metrics))

    direction: Direction = "NO_TRADE"
    latest_signal: dict[str, Any] = {
        "train_window_bars": train_window_bars,
        "min_train_trades": min_train_trades,
        "min_train_win_rate": min_train_win_rate,
        "min_train_profit_factor": min_train_profit_factor,
        "exit_profiles": [profile for profile, _, _ in exit_profiles],
        "evaluated_variants": len(variant_results),
        "latest_active_variants": len(variant_results) - rejection_counts["no_active_signal"],
        "latest_passed_training_filter": len(latest_candidates),
        "latest_rejection_counts": rejection_counts,
    }
    score = 0.0
    if latest_candidates:
        _, latest_result, latest_metrics = max(latest_candidates, key=lambda item: item[0])
        direction = latest_result.direction
        score = latest_result.score
        latest_signal.update(
            {
                "selected_variant": latest_result.name,
                "selected_train_trades": latest_metrics.trades,
                "selected_train_win_rate": latest_metrics.win_rate,
                "selected_train_expectancy": latest_metrics.expectancy,
                "selected_train_profit_factor": latest_metrics.profit_factor,
                "selected_train_expectancy_zscore": latest_metrics.expectancy_zscore,
                "selected_train_positive_expectancy_confidence": latest_metrics.positive_expectancy_confidence,
            }
        )
    else:
        latest_signal["reason"] = "no_active_variant_passed_walk_forward_training_filter"
        latest_signal["top_rejected_latest_variants"] = sorted(
            latest_rejections,
            key=lambda item: (
                item["train_expectancy"],
                item["train_profit_factor"],
                item["train_win_rate"],
                abs(float(item["score"])),
            ),
            reverse=True,
        )[:10]

    return (
        StrategyResult(
            name=name,
            direction=direction,
            score=score,
            metrics=metrics,
            latest_signal=latest_signal,
        ),
        selected,
    )


def build_first_bar_backtest(intraday: pd.DataFrame, *, threshold: float = 0.0015) -> StrategyResult:
    if intraday.empty or len(intraday) < 80:
        return StrategyResult(
            name="first-15m-continuation",
            direction="NO_TRADE",
            score=0.0,
            metrics=BacktestMetrics(),
            latest_signal={"reason": "insufficient_intraday_rows"},
        )
    df = intraday.copy()
    df["session"] = df["timestamp"].dt.tz_localize(None).dt.date
    records: list[dict[str, Any]] = []
    for _, session in df.groupby("session", sort=True):
        if len(session) < 6:
            continue
        first = session.iloc[0]
        last = session.iloc[-1]
        session_open = float(first["open"])
        first_close = float(first["close"])
        if session_open <= 0:
            continue
        first_return = (first_close / session_open) - 1.0
        if abs(first_return) < threshold:
            continue
        direction: Direction = "CALL" if first_return > 0 else "PUT"
        path = _session_path_return(
            direction=direction,
            open_price=first_close,
            high=float(session.iloc[1:]["high"].max()),
            low=float(session.iloc[1:]["low"].min()),
            close=float(last["close"]),
        )
        records.append(
            {
                "timestamp": last["timestamp"],
                "direction": direction,
                "score": first_return,
                "underlying_return": path["underlying_return"],
            }
        )
    trades = pd.DataFrame(records)
    metrics = _metrics_from_returns(trades["underlying_return"].to_numpy() if not trades.empty else np.array([]))
    latest_session = df[df["session"] == df["session"].max()]
    latest_score = 0.0
    latest_direction: Direction = "NO_TRADE"
    if not latest_session.empty:
        first = latest_session.iloc[0]
        if float(first["open"]) > 0:
            latest_score = (float(first["close"]) / float(first["open"])) - 1.0
            latest_direction = "CALL" if latest_score >= threshold else "PUT" if latest_score <= -threshold else "NO_TRADE"
    return StrategyResult(
        name="first-15m-continuation",
        direction=latest_direction,
        score=latest_score,
        metrics=metrics,
        latest_signal={"threshold": threshold, "note": "requires waiting for first 15m candle"},
    )


def build_intraday_open_window_backtest(
    daily: pd.DataFrame,
    intraday: pd.DataFrame,
    *,
    threshold: float,
    score_name: str = "composite",
    window_minutes: int = 60,
    strike_offset_pct: float = 0.0,
    prepared_daily: pd.DataFrame | None = None,
    score_values: np.ndarray | None = None,
) -> StrategyResult:
    name = f"intraday-open-0dte-{score_name}-th{threshold:.2f}-otm{strike_offset_pct:.3f}-win{window_minutes}m"
    if intraday.empty or len(intraday) < 40:
        return StrategyResult(
            name=name,
            direction="NO_TRADE",
            score=0.0,
            metrics=BacktestMetrics(),
            latest_signal={"reason": "insufficient_intraday_rows"},
        )
    prepared = prepared_daily.copy() if prepared_daily is not None else _prepare_daily_with_features(daily)
    if len(prepared) < 90:
        return StrategyResult(
            name=name,
            direction="NO_TRADE",
            score=0.0,
            metrics=BacktestMetrics(),
            latest_signal={"reason": "insufficient_daily_rows"},
        )
    if score_values is not None:
        scores = np.asarray(score_values, dtype=float)
        if len(scores) != len(prepared):
            raise ValueError("score_values length must match prepared daily frame")
    else:
        scores = _score_vector(score_name, prepared)
    if score_name.startswith("gap_"):
        return StrategyResult(
            name=name,
            direction="NO_TRADE",
            score=0.0,
            metrics=BacktestMetrics(),
            latest_signal={"reason": "score_requires_open_print"},
        )

    daily_dates = pd.to_datetime(prepared["timestamp"], errors="coerce").dt.tz_localize(None).dt.date.to_numpy()
    if len(daily_dates) == 0:
        return StrategyResult(
            name=name,
            direction="NO_TRADE",
            score=0.0,
            metrics=BacktestMetrics(),
            latest_signal={"reason": "missing_daily_dates"},
        )
    abs_oc = (prepared["close"] / prepared["open"] - 1.0).abs().rolling(20, min_periods=10).mean()
    atr_pct = ((prepared["high"] - prepared["low"]) / prepared["close"].replace(0, np.nan)).rolling(20, min_periods=10).mean()

    df = intraday.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    df = df.dropna(subset=["timestamp", "open", "high", "low", "close"]).sort_values("timestamp")
    df["session"] = df["timestamp"].dt.tz_localize(None).dt.date
    window_bars = max(1, int(math.ceil(window_minutes / 15.0)))
    records: list[dict[str, Any]] = []
    for session_date, session in df.groupby("session", sort=True):
        if len(session) < window_bars:
            continue
        signal_idx = int(np.searchsorted(daily_dates, session_date, side="left") - 1)
        if signal_idx < 60:
            continue
        score = float(scores[signal_idx])
        if abs(score) < threshold:
            continue
        direction: Direction = "CALL" if score > 0 else "PUT"
        window = session.iloc[:window_bars]
        open_price = float(window.iloc[0]["open"])
        close_price = float(window.iloc[-1]["close"])
        high_price = float(window["high"].max())
        low_price = float(window["low"].min())
        if open_price <= 0 or close_price <= 0:
            continue
        premium_pct = max(
            float(abs_oc.iloc[signal_idx]) * 0.55 if pd.notna(abs_oc.iloc[signal_idx]) else 0.0,
            float(atr_pct.iloc[signal_idx]) * 0.22 if pd.notna(atr_pct.iloc[signal_idx]) else 0.0,
            0.0025,
        )
        strike = open_price * (1.0 + strike_offset_pct) if direction == "CALL" else open_price * (1.0 - strike_offset_pct)
        premium = max(open_price * premium_pct, 0.01)
        if direction == "CALL":
            close_intrinsic = max(close_price - strike, 0.0)
            favorable_intrinsic = max(high_price - strike, 0.0)
            adverse_intrinsic = max(low_price - strike, 0.0)
            underlying_return = (close_price / open_price) - 1.0
        else:
            close_intrinsic = max(strike - close_price, 0.0)
            favorable_intrinsic = max(strike - low_price, 0.0)
            adverse_intrinsic = max(strike - high_price, 0.0)
            underlying_return = (open_price / close_price) - 1.0
        records.append(
            {
                "timestamp": window.iloc[-1]["timestamp"],
                "session": str(session_date),
                "signal_idx": signal_idx,
                "score": score,
                "direction": direction,
                "open": open_price,
                "close": close_price,
                "premium_pct": premium_pct,
                "option_return": (close_intrinsic - premium) / premium,
                "max_favorable_option_return": (favorable_intrinsic - premium) / premium,
                "max_adverse_option_return": (adverse_intrinsic - premium) / premium,
                "underlying_return": underlying_return,
            }
        )
    trades = pd.DataFrame(records)
    metrics = _metrics_from_returns(trades["option_return"].to_numpy() if not trades.empty else np.array([]))
    latest_score = float(scores[-1])
    direction = "CALL" if latest_score >= threshold else "PUT" if latest_score <= -threshold else "NO_TRADE"
    return StrategyResult(
        name=name,
        direction=direction,
        score=latest_score,
        metrics=metrics,
        latest_signal={
            "threshold": threshold,
            "score_name": score_name,
            "strike_offset_pct": strike_offset_pct,
            "window_minutes": window_minutes,
            "window_bars": window_bars,
            "source": "recent_intraday_15m_open_window",
        },
    )


def _metrics_from_returns(returns: np.ndarray) -> BacktestMetrics:
    returns = np.asarray(returns, dtype=float)
    returns = returns[np.isfinite(returns)]
    if len(returns) == 0:
        return BacktestMetrics()
    wins = returns[returns > 0]
    losses = returns[returns <= 0]
    gross_profit = float(wins.sum())
    gross_loss = abs(float(losses.sum()))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else (gross_profit if gross_profit > 0 else 0.0)
    clipped_returns = np.clip(returns, -1.0, 10.0)
    return_std = float(np.std(clipped_returns, ddof=1)) if len(clipped_returns) > 1 else 0.0
    std_error = return_std / math.sqrt(len(clipped_returns)) if return_std > 0 else 0.0
    stability_mean = float(np.mean(clipped_returns))
    zscore = stability_mean / std_error if std_error > 0 else 0.0
    confidence = 0.5 * (1.0 + math.erf(zscore / math.sqrt(2.0))) if std_error > 0 else (1.0 if stability_mean > 0 else 0.0)
    equity = np.cumprod(1.0 + clipped_returns)
    peaks = np.maximum.accumulate(equity)
    drawdowns = np.zeros_like(equity)
    np.divide(peaks - equity, peaks, out=drawdowns, where=peaks > 0)
    sized_returns = clipped_returns * POSITION_FRACTION
    sized_equity = np.cumprod(1.0 + sized_returns)
    sized_peaks = np.maximum.accumulate(sized_equity)
    sized_drawdowns = np.zeros_like(sized_equity)
    np.divide(sized_peaks - sized_equity, sized_peaks, out=sized_drawdowns, where=sized_peaks > 0)
    return BacktestMetrics(
        trades=int(len(returns)),
        win_rate=float(len(wins) / len(returns)),
        expectancy=float(np.mean(returns)),
        median_return=float(np.median(returns)),
        profit_factor=float(profit_factor),
        avg_win=float(np.mean(wins)) if len(wins) else 0.0,
        avg_loss=abs(float(np.mean(losses))) if len(losses) else 0.0,
        max_drawdown_pct=float(np.max(drawdowns) * 100.0) if len(drawdowns) else 0.0,
        total_return_pct=float((equity[-1] - 1.0) * 100.0),
        p95_loss=abs(float(np.quantile(returns, 0.05))) if len(returns) else 0.0,
        return_std=return_std,
        expectancy_std_error=std_error,
        expectancy_zscore=float(zscore),
        positive_expectancy_confidence=float(confidence),
        position_fraction=POSITION_FRACTION,
        position_sized_expectancy=float(np.mean(sized_returns)),
        position_sized_total_return_pct=float((sized_equity[-1] - 1.0) * 100.0),
        position_sized_max_drawdown_pct=float(np.max(sized_drawdowns) * 100.0) if len(sized_drawdowns) else 0.0,
        position_sized_p95_loss=abs(float(np.quantile(sized_returns, 0.05))) if len(sized_returns) else 0.0,
    )


def choose_best_result(results: list[StrategyResult], *, min_trades: int = 20) -> StrategyResult | None:
    candidates = [
        result
        for result in results
        if result.direction != "NO_TRADE"
        and result.metrics.trades >= min_trades
        and result.metrics.expectancy > 0
        and result.metrics.profit_factor > 1.0
        and result.metrics.win_rate >= 0.38
    ]
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda item: (
            item.metrics.expectancy,
            item.metrics.profit_factor,
            item.metrics.win_rate,
            abs(item.score),
        ),
    )


def choose_shadow_result(results: list[StrategyResult], *, min_trades: int = 50) -> StrategyResult | None:
    candidates: list[StrategyResult] = []
    for result in results:
        latest = result.latest_signal if isinstance(result.latest_signal, dict) else {}
        if not result.name.startswith("prior-close-open-0dte-"):
            continue
        if result.direction == "NO_TRADE":
            continue
        if result.metrics.trades < min_trades:
            continue
        if result.metrics.expectancy <= 0 or result.metrics.profit_factor <= 1.0 or result.metrics.win_rate < 0.38:
            continue
        if int(latest.get("recent_trades") or 0) < 20:
            continue
        if float(latest.get("recent_expectancy") or 0.0) <= 0:
            continue
        if float(latest.get("recent_profit_factor") or 0.0) <= 1.0:
            continue
        if float(latest.get("recent_win_rate") or 0.0) < 0.38:
            continue
        if result.metrics.position_sized_total_return_pct <= 0:
            continue
        if result.metrics.position_sized_max_drawdown_pct <= 0 or result.metrics.position_sized_max_drawdown_pct > 35.0:
            continue
        candidates.append(result)
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda item: (
            float(item.latest_signal.get("recent_expectancy") or 0.0),
            item.metrics.position_sized_total_return_pct,
            item.metrics.expectancy,
            item.metrics.profit_factor,
            abs(item.score),
        ),
    )


def candidate_from_chain(
    *,
    ticker: str,
    chain: Any,
    side: Direction,
    spot: float,
    expiration: str,
    max_otm_pct: float = 0.008,
) -> ContractCandidate | None:
    candidate, _ = candidate_from_chain_with_audit(
        ticker=ticker,
        chain=chain,
        side=side,
        spot=spot,
        expiration=expiration,
        max_otm_pct=max_otm_pct,
    )
    return candidate


def candidate_from_chain_with_audit(
    *,
    ticker: str,
    chain: Any,
    side: Direction,
    spot: float,
    expiration: str,
    max_otm_pct: float = 0.008,
) -> tuple[ContractCandidate | None, dict[str, Any]]:
    audit: dict[str, Any] = {
        "ticker": ticker.upper(),
        "expiration": expiration,
        "side": side,
        "spot": spot,
        "status": "FAIL",
        "reason": "",
        "rows": 0,
        "preferred_rows": 0,
        "viable_rows": 0,
    }
    if side not in {"CALL", "PUT"}:
        audit["reason"] = "invalid_side"
        return None, audit
    rows = getattr(chain, "calls" if side == "CALL" else "puts")
    if rows is None or rows.empty:
        audit["reason"] = "empty_option_chain_side"
        return None, audit
    df = rows.copy()
    audit["rows"] = int(len(df))
    for col in ["strike", "bid", "ask", "volume", "openInterest", "impliedVolatility"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    if side == "CALL":
        df["moneyness_pct"] = (df["strike"] / spot) - 1.0
        preferred = df[(df["moneyness_pct"] >= -0.002) & (df["moneyness_pct"] <= max_otm_pct)].copy()
    else:
        df["moneyness_pct"] = 1.0 - (df["strike"] / spot)
        preferred = df[(df["moneyness_pct"] >= -0.002) & (df["moneyness_pct"] <= max_otm_pct)].copy()
    if preferred.empty:
        preferred = df.iloc[(df["strike"] - spot).abs().argsort()[:8]].copy()
    preferred["mid"] = (preferred.get("bid", np.nan) + preferred.get("ask", np.nan)) / 2.0
    preferred["spread"] = preferred.get("ask", np.nan) - preferred.get("bid", np.nan)
    preferred["liquidity_score"] = preferred.get("volume", 0).fillna(0) + preferred.get("openInterest", 0).fillna(0) * 0.15
    preferred["cost_penalty"] = np.where(preferred["mid"] > 0, preferred["spread"] / preferred["mid"], 9.0)
    audit["preferred_rows"] = int(len(preferred))
    viable = preferred[(preferred["mid"] > 0.05) & (preferred["ask"] > 0) & (preferred["cost_penalty"] <= 0.30)].copy()
    audit["viable_rows"] = int(len(viable))
    if viable.empty:
        audit["reason"] = "no_viable_quote_after_spread_filters"
        if not preferred.empty:
            closest = preferred.sort_values(["cost_penalty", "liquidity_score"], ascending=[True, False]).iloc[0]
            audit["closest_rejected"] = _contract_row_snapshot(closest)
        return None, audit
    chosen = viable.sort_values(["liquidity_score", "cost_penalty"], ascending=[False, True]).iloc[0]
    bid = _optional_float(chosen.get("bid"))
    ask = _optional_float(chosen.get("ask"))
    mid = ((bid + ask) / 2.0) if bid is not None and ask is not None else _optional_float(chosen.get("lastPrice"))
    candidate = ContractCandidate(
        ticker=ticker.upper(),
        expiration=expiration,
        side=side,
        contract_symbol=str(chosen.get("contractSymbol") or ""),
        strike=float(chosen.get("strike")),
        bid=bid,
        ask=ask,
        mid=mid,
        volume=_optional_int(chosen.get("volume")),
        open_interest=_optional_int(chosen.get("openInterest")),
        implied_volatility=_optional_float(chosen.get("impliedVolatility")),
        moneyness_pct=_optional_float(chosen.get("moneyness_pct")),
        reason="Closest liquid same-day contract within the model side and near-ATM/low-OTM band.",
    )
    audit.update(
        {
            "status": "PASS",
            "reason": "valid_contract_candidate",
            "candidate": asdict(candidate),
            "chosen_quote": _contract_row_snapshot(chosen),
        }
    )
    return candidate, audit


def _contract_row_snapshot(row: pd.Series) -> dict[str, Any]:
    return {
        "contract_symbol": str(row.get("contractSymbol") or ""),
        "strike": _optional_float(row.get("strike")),
        "bid": _optional_float(row.get("bid")),
        "ask": _optional_float(row.get("ask")),
        "mid": _optional_float(row.get("mid")),
        "volume": _optional_int(row.get("volume")),
        "open_interest": _optional_int(row.get("openInterest")),
        "implied_volatility": _optional_float(row.get("impliedVolatility")),
        "moneyness_pct": _optional_float(row.get("moneyness_pct")),
        "cost_penalty": _optional_float(row.get("cost_penalty")),
    }


def _optional_float(value: Any) -> float | None:
    try:
        if value is None or pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _optional_int(value: Any) -> int | None:
    try:
        if value is None or pd.isna(value):
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


def build_contract_audit(
    *,
    ticker: str,
    best: StrategyResult | None,
    chain: Any,
    expiration: str | None,
    target_expiration: str,
    spot: float | None,
    errors: list[str],
) -> tuple[ContractCandidate | None, dict[str, Any]]:
    audit: dict[str, Any] = {
        "ticker": ticker.upper(),
        "target_expiration": target_expiration,
        "expiration": expiration,
        "spot": spot,
        "model_edge_passed": best is not None,
        "status": "FAIL",
        "reason": "",
        "option_errors": [error for error in errors if error.startswith("options:")],
    }
    if best is None:
        audit["reason"] = "no_walk_forward_edge"
        return None, audit
    audit.update(
        {
            "side": best.direction,
            "walk_forward_trades": best.metrics.trades,
            "walk_forward_win_rate": best.metrics.win_rate,
            "walk_forward_expectancy": best.metrics.expectancy,
            "walk_forward_profit_factor": best.metrics.profit_factor,
        }
    )
    if spot is None or spot <= 0:
        audit["reason"] = "missing_spot"
        return None, audit
    if not expiration:
        audit["reason"] = "no_matching_0dte_expiration"
        return None, audit
    if chain is None:
        audit["reason"] = "missing_option_chain"
        return None, audit
    candidate, quote_audit = candidate_from_chain_with_audit(
        ticker=ticker,
        chain=chain,
        side=best.direction,
        spot=spot,
        expiration=expiration,
    )
    audit.update(quote_audit)
    audit["model_edge_passed"] = True
    audit["target_expiration"] = target_expiration
    return candidate, audit


def build_shadow_contract_audit(
    *,
    ticker: str,
    setup: StrategyResult | None,
    chain: Any,
    expiration: str | None,
    target_expiration: str,
    spot: float | None,
    errors: list[str],
) -> tuple[ContractCandidate | None, dict[str, Any]]:
    audit: dict[str, Any] = {
        "ticker": ticker.upper(),
        "target_expiration": target_expiration,
        "expiration": expiration,
        "spot": spot,
        "status": "FAIL",
        "reason": "",
        "shadow": True,
        "shadow_edge_passed": setup is not None,
        "option_errors": [error for error in errors if error.startswith("options:")],
    }
    if setup is None:
        audit["reason"] = "no_position_sized_robust_setup"
        return None, audit
    latest = setup.latest_signal if isinstance(setup.latest_signal, dict) else {}
    audit.update(
        {
            "side": setup.direction,
            "setup": setup.name,
            "setup_score": setup.score,
            "setup_trades": setup.metrics.trades,
            "setup_win_rate": setup.metrics.win_rate,
            "setup_expectancy": setup.metrics.expectancy,
            "setup_profit_factor": setup.metrics.profit_factor,
            "setup_position_sized_total_return_pct": setup.metrics.position_sized_total_return_pct,
            "setup_position_sized_max_drawdown_pct": setup.metrics.position_sized_max_drawdown_pct,
            "setup_recent_trades": int(latest.get("recent_trades") or 0),
            "setup_recent_win_rate": float(latest.get("recent_win_rate") or 0.0),
            "setup_recent_expectancy": float(latest.get("recent_expectancy") or 0.0),
            "setup_recent_profit_factor": float(latest.get("recent_profit_factor") or 0.0),
        }
    )
    if spot is None or spot <= 0:
        audit["reason"] = "missing_spot"
        return None, audit
    if not expiration:
        audit["reason"] = "no_matching_0dte_expiration"
        return None, audit
    if chain is None:
        audit["reason"] = "missing_option_chain"
        return None, audit
    candidate, quote_audit = candidate_from_chain_with_audit(
        ticker=ticker,
        chain=chain,
        side=setup.direction,
        spot=spot,
        expiration=expiration,
    )
    audit.update(quote_audit)
    audit["target_expiration"] = target_expiration
    audit["shadow"] = True
    audit["shadow_edge_passed"] = True
    return candidate, audit


def build_rolling_contract_audit(
    *,
    ticker: str,
    walk_result: StrategyResult | None,
    chain: Any,
    expiration: str | None,
    target_expiration: str,
    spot: float | None,
    errors: list[str],
) -> tuple[ContractCandidate | None, dict[str, Any]]:
    latest = walk_result.latest_signal if walk_result is not None and isinstance(walk_result.latest_signal, dict) else {}
    audit: dict[str, Any] = {
        "ticker": ticker.upper(),
        "target_expiration": target_expiration,
        "expiration": expiration,
        "spot": spot,
        "status": "FAIL",
        "reason": "",
        "rolling": True,
        "rolling_edge_passed": False,
        "option_errors": [error for error in errors if error.startswith("options:")],
    }
    selected_variant = str(latest.get("selected_variant") or "")
    if walk_result is None or walk_result.direction == "NO_TRADE" or not selected_variant:
        audit["reason"] = "no_latest_rolling_training_edge"
        return None, audit
    audit.update(
        {
            "side": walk_result.direction,
            "setup": selected_variant,
            "setup_score": walk_result.score,
            "latest_passed_training_filter": int(latest.get("latest_passed_training_filter") or 0),
            "selected_train_trades": int(latest.get("selected_train_trades") or 0),
            "selected_train_win_rate": float(latest.get("selected_train_win_rate") or 0.0),
            "selected_train_expectancy": float(latest.get("selected_train_expectancy") or 0.0),
            "selected_train_profit_factor": float(latest.get("selected_train_profit_factor") or 0.0),
            "selected_train_expectancy_zscore": float(latest.get("selected_train_expectancy_zscore") or 0.0),
            "selected_train_positive_expectancy_confidence": float(
                latest.get("selected_train_positive_expectancy_confidence") or 0.0
            ),
            "walk_forward_trades": walk_result.metrics.trades,
            "walk_forward_win_rate": walk_result.metrics.win_rate,
            "walk_forward_expectancy": walk_result.metrics.expectancy,
            "walk_forward_profit_factor": walk_result.metrics.profit_factor,
            "walk_forward_position_sized_total_return_pct": walk_result.metrics.position_sized_total_return_pct,
            "walk_forward_position_sized_max_drawdown_pct": walk_result.metrics.position_sized_max_drawdown_pct,
        }
    )
    if spot is None or spot <= 0:
        audit["reason"] = "missing_spot"
        return None, audit
    if not expiration:
        audit["reason"] = "no_matching_0dte_expiration"
        return None, audit
    if chain is None:
        audit["reason"] = "missing_option_chain"
        return None, audit
    candidate, quote_audit = candidate_from_chain_with_audit(
        ticker=ticker,
        chain=chain,
        side=walk_result.direction,
        spot=spot,
        expiration=expiration,
    )
    audit.update(quote_audit)
    audit["target_expiration"] = target_expiration
    audit["rolling"] = True
    audit["rolling_edge_passed"] = True
    return candidate, audit


def serialize_report(report: ResearchReport) -> dict[str, Any]:
    return asdict(report)


def _fetch_yfinance(
    ticker: str,
    *,
    daily_period: str,
    intraday_period: str,
    target_expiration: str,
) -> tuple[pd.DataFrame, pd.DataFrame, Any, str | None, list[str]]:
    import yfinance as yf

    errors: list[str] = []
    tk = yf.Ticker(ticker)
    daily = pd.DataFrame()
    intraday = pd.DataFrame()
    chain = None
    expiration = None
    try:
        daily = normalize_ohlcv(tk.history(period=daily_period, interval="1d", auto_adjust=False))
    except Exception as exc:  # pragma: no cover - network defensive path
        errors.append(f"daily:{type(exc).__name__}:{str(exc)[:180]}")
    try:
        intraday = normalize_ohlcv(tk.history(period=intraday_period, interval="15m", auto_adjust=False))
    except Exception as exc:  # pragma: no cover - network defensive path
        errors.append(f"intraday:{type(exc).__name__}:{str(exc)[:180]}")
    try:
        expirations = list(tk.options or [])
        expiration = target_expiration if target_expiration in expirations else None
        if expiration:
            chain = tk.option_chain(expiration)
        else:
            errors.append(f"options:no_matching_0dte_expiration:{target_expiration}")
    except Exception as exc:  # pragma: no cover - network defensive path
        errors.append(f"options:{type(exc).__name__}:{str(exc)[:180]}")
    return daily, intraday, chain, expiration, errors


def run_research(
    tickers: list[str],
    *,
    daily_period: str = "5y",
    intraday_period: str = "60d",
    thresholds: list[float] | None = None,
    score_names: list[str] | None = None,
    exit_profiles: tuple[ExitProfile, ...] = EXIT_PROFILES,
    target_date: date | None = None,
) -> ResearchReport:
    thresholds = thresholds or [0.10, 0.15, 0.20, 0.25, 0.30]
    score_names = score_names or list(SCORE_FUNCTIONS)
    unknown_scores = [name for name in score_names if name not in SCORE_FUNCTIONS]
    if unknown_scores:
        raise ValueError(f"unknown score names: {', '.join(unknown_scores)}")
    requested_target = target_date or date.today()
    market_open, calendar_note, trade_date = calendar_note_for_target(requested_target)
    if not market_open or trade_date is None:
        return ResearchReport(
            generated_at=datetime.now().isoformat(timespec="seconds"),
            requested_target_date=requested_target.isoformat(),
            target_trade_date=None,
            market_open_available=False,
            calendar_note=calendar_note,
            target_expiration=None,
            tickers=[],
            notes=[
                "Calendar blocked: no 0DTE contract can be opened at a regular equity market open on the requested target date.",
            ],
        )
    output: list[TickerResearch] = []
    target_expiration: str | None = None
    for ticker in tickers:
        daily, intraday, chain, expiration, errors = _fetch_yfinance(
            ticker,
            daily_period=daily_period,
            intraday_period=intraday_period,
            target_expiration=trade_date.isoformat(),
        )
        if expiration and target_expiration is None:
            target_expiration = expiration
        results: list[StrategyResult] = []
        prepared_daily = _prepare_daily_with_features(daily)
        score_cache = {
            score_name: _score_vector(score_name, prepared_daily)
            for score_name in score_names
            if not prepared_daily.empty
        }
        for score_name in score_names:
            for threshold in thresholds:
                for strike_offset in (0.0, 0.0025, 0.005, 0.01):
                    for exit_profile, target_return, stop_return in exit_profiles:
                        result, _ = build_open_backtest(
                            daily,
                            threshold=threshold,
                            strike_offset_pct=strike_offset,
                            score_name=score_name,
                            prepared_daily=prepared_daily,
                            score_values=score_cache.get(score_name),
                            exit_profile=exit_profile,
                            target_return=target_return,
                            stop_return=stop_return,
                        )
                        results.append(result)
        walk_result, _ = build_walk_forward_selector(
            daily,
            thresholds=thresholds,
            score_names=score_names,
            exit_profiles=exit_profiles,
        )
        results.append(walk_result)
        intraday_score_names = [score_name for score_name in score_names if not score_name.startswith("gap_")]
        for score_name in intraday_score_names:
            for threshold in thresholds:
                for window_minutes in (30, 60, 120):
                    results.append(
                        build_intraday_open_window_backtest(
                            daily,
                            intraday,
                            threshold=threshold,
                            score_name=score_name,
                            window_minutes=window_minutes,
                            strike_offset_pct=0.0,
                            prepared_daily=prepared_daily,
                            score_values=score_cache.get(score_name),
                        )
                    )
        results.append(build_first_bar_backtest(intraday))
        features = _feature_ready_frame(daily) if not daily.empty else pd.DataFrame()
        factors = latest_factor_contributions(features)
        if (
            walk_result.direction != "NO_TRADE"
            and walk_result.metrics.trades >= 20
            and walk_result.metrics.expectancy > 0
            and walk_result.metrics.profit_factor > 1.0
            and walk_result.metrics.win_rate >= 0.38
        ):
            best = walk_result
        else:
            best = None
        last_close = float(daily.iloc[-1]["close"]) if not daily.empty else None
        shadow_setup = choose_shadow_result(results)
        shadow_candidate, shadow_contract_audit = build_shadow_contract_audit(
            ticker=ticker,
            setup=shadow_setup,
            chain=chain,
            expiration=expiration,
            target_expiration=trade_date.isoformat(),
            spot=last_close,
            errors=errors,
        )
        rolling_candidate, rolling_contract_audit = build_rolling_contract_audit(
            ticker=ticker,
            walk_result=walk_result,
            chain=chain,
            expiration=expiration,
            target_expiration=trade_date.isoformat(),
            spot=last_close,
            errors=errors,
        )
        candidate, contract_audit = build_contract_audit(
            ticker=ticker,
            best=best,
            chain=chain,
            expiration=expiration,
            target_expiration=trade_date.isoformat(),
            spot=last_close,
            errors=errors,
        )
        output.append(
            TickerResearch(
                ticker=ticker.upper(),
                last_close=last_close,
                last_daily_bar=str(daily.iloc[-1]["timestamp"]) if not daily.empty else None,
                results=results,
                factors=factors,
                candidate=candidate,
                contract_audit=contract_audit,
                shadow_candidate=shadow_candidate,
                shadow_contract_audit=shadow_contract_audit,
                rolling_candidate=rolling_candidate,
                rolling_contract_audit=rolling_contract_audit,
                errors=errors,
            )
        )
    notes = [
        "Option returns are a proxy that estimates same-day premium from recent realized movement; they are not historical options prints.",
        "Opening-bell candidates use information available through the latest completed daily bar. The first-15m track is informational because it requires waiting after the open.",
        "NO_TRADE is valid when a ticker lacks enough trades, positive expectancy, or a live same-day contract.",
    ]
    return ResearchReport(
        generated_at=datetime.now().isoformat(timespec="seconds"),
        requested_target_date=requested_target.isoformat(),
        target_trade_date=trade_date.isoformat(),
        market_open_available=True,
        calendar_note=calendar_note,
        target_expiration=target_expiration,
        tickers=sorted(output, key=_ticker_sort_key, reverse=True),
        notes=notes,
    )


def _ticker_sort_key(item: TickerResearch) -> tuple[float, float, float, float]:
    best = _contract_candidate_result(item)
    if best is None:
        return (-999.0, 0.0, 0.0, abs(item.results[0].score) if item.results else 0.0)
    return (
        best.metrics.expectancy,
        best.metrics.profit_factor,
        best.metrics.win_rate,
        abs(best.score),
    )


def _contract_candidate_result(item: TickerResearch) -> StrategyResult | None:
    walk = next((result for result in item.results if result.name == "walk-forward-open-0dte-selector"), None)
    if (
        walk is not None
        and walk.direction != "NO_TRADE"
        and walk.metrics.trades >= 20
        and walk.metrics.expectancy > 0
        and walk.metrics.profit_factor > 1.0
        and walk.metrics.win_rate >= 0.38
    ):
        return walk
    return None


def summarize_report(report: ResearchReport, *, limit: int = 8) -> str:
    lines = [
        f"generated_at={report.generated_at}",
        f"requested_target_date={report.requested_target_date}",
        f"target_trade_date={report.target_trade_date}",
        f"market_open_available={report.market_open_available}",
        f"calendar_note={report.calendar_note}",
        f"target_expiration={report.target_expiration}",
        "",
        "top_opening_bell_candidates:",
    ]
    ranked = [item for item in report.tickers if item.candidate is not None]
    for item in ranked[:limit]:
        best = _contract_candidate_result(item)
        if best is None or item.candidate is None:
            continue
        c = item.candidate
        lines.append(
            (
                f"{item.ticker} {c.side} {c.expiration} strike={c.strike:g} symbol={c.contract_symbol} "
                f"mid={_fmt(c.mid)} bid={_fmt(c.bid)} ask={_fmt(c.ask)} "
                f"score={best.score:.3f} trades={best.metrics.trades} win_rate={best.metrics.win_rate:.1%} "
                f"expectancy={best.metrics.expectancy:.2%} pf={best.metrics.profit_factor:.2f}"
            )
        )
    lines.extend(["", "all_ticker_best_open_tests:"])
    for item in report.tickers[:limit]:
        walk = next((result for result in item.results if result.name == "walk-forward-open-0dte-selector"), None)
        best = _contract_candidate_result(item)
        if best is None:
            if walk is not None:
                lines.append(
                    f"{item.ticker} NO_TRADE walk_forward_trades={walk.metrics.trades} "
                    f"walk_forward_win_rate={walk.metrics.win_rate:.1%} "
                    f"walk_forward_expectancy={walk.metrics.expectancy:.2%} "
                    f"walk_forward_pf={walk.metrics.profit_factor:.2f} "
                    f"reason={walk.latest_signal.get('reason', 'walk_forward_filter_failed')}"
                )
                continue
            top = max(
                [result for result in item.results if result.name.startswith("prior-close-open")],
                key=lambda result: result.metrics.expectancy,
                default=None,
            )
            if top is None:
                lines.append(f"{item.ticker} no usable open test")
            else:
                lines.append(
                    f"{item.ticker} NO_TRADE best_expectancy={top.metrics.expectancy:.2%} "
                    f"trades={top.metrics.trades} score={top.score:.3f} errors={';'.join(item.errors)}"
                )
            continue
        lines.append(
            f"{item.ticker} {best.direction} {best.name} score={best.score:.3f} trades={best.metrics.trades} "
            f"win_rate={best.metrics.win_rate:.1%} expectancy={best.metrics.expectancy:.2%} "
            f"pf={best.metrics.profit_factor:.2f} p95_loss={best.metrics.p95_loss:.2%}"
        )
    return "\n".join(lines)


def build_decision_markdown(report: dict[str, Any], *, source: str = "") -> str:
    payload = build_decision_payload(report, source=source)
    tickers = list(report.get("tickers") or [])
    rows = _flatten_opening_results(tickers)
    intraday_rows = _flatten_intraday_open_results(tickers)
    intraday_active = [row for row in intraday_rows if row["direction"] != "NO_TRADE"]
    intraday_positive = [
        row
        for row in intraday_active
        if row["trades"] >= 10
        and row["expectancy"] > 0
        and row["profit_factor"] > 1.0
        and row["win_rate"] >= 0.38
    ]
    intraday_position_sized = [row for row in intraday_positive if _position_sized_edge_passes(row, max_drawdown_pct=35.0)]
    active = [row for row in rows if row["direction"] != "NO_TRADE"]
    positive = [
        row
        for row in active
        if row["trades"] >= 50 and row["expectancy"] > 0 and row["profit_factor"] > 1.0
    ]
    accurate = [row for row in positive if row["win_rate"] >= 0.38]
    robust = [row for row in accurate if _recent_edge_passes(row)]
    position_sized_robust = [row for row in robust if _position_sized_edge_passes(row, max_drawdown_pct=35.0)]
    stability_robust = [row for row in position_sized_robust if _stability_edge_passes(row)]
    unique_accurate = _unique_setup_rows(accurate)
    unique_robust = _unique_setup_rows(robust)
    unique_position_sized = _unique_setup_rows(position_sized_robust)
    unique_stability = _unique_setup_rows(stability_robust)
    candidates = [ticker for ticker in tickers if ticker.get("candidate")]
    walk_rows = _walk_forward_rows(tickers)
    walk_diagnostics = _walk_forward_diagnostics(tickers)
    contract_audits = _contract_audit_rows(tickers)
    shadow_contract_audits = _shadow_contract_audit_rows(tickers)
    shadow_candidates = [row for row in shadow_contract_audits if row["status"] == "PASS" and row.get("candidate")]
    rolling_contract_audits = _rolling_contract_audit_rows(tickers)
    rolling_candidates = [row for row in rolling_contract_audits if row["status"] == "PASS" and row.get("candidate")]
    decision = payload["decision"]
    reason = payload["reason"]

    lines = [
        "# 0DTE Decision Summary",
        "",
        f"- Source: {source or 'in-memory report'}",
        f"- Generated: {report.get('generated_at', '')}",
        f"- Requested target date: {report.get('requested_target_date', '')}",
        f"- Target trade date: {report.get('target_trade_date', '')}",
        f"- Market open available: {report.get('market_open_available', '')}",
        f"- Target expiration: {report.get('target_expiration', '')}",
        f"- Calendar note: {report.get('calendar_note', '')}",
        "",
        f"Decision: {decision}",
        "",
        reason,
        "",
        "Evidence counts:",
        f"- Tickers: {len(tickers)}",
        f"- Opening-bell variants: {len(rows)}",
        f"- Active directional variants: {len(active)}",
        f"- Positive expectancy variants: {len(positive)}",
        f"- Accuracy-gated variants: {len(accurate)}",
        f"- Recent-robust variants: {len(robust)}",
        f"- Unique recent-robust setups: {len(unique_robust)}",
        f"- Position-sized robust setups: {len(unique_position_sized)}",
        f"- Stability-gated robust setups: {len(unique_stability)}",
        f"- Intraday open-window variants: {len(intraday_rows)}",
        f"- Intraday positive variants: {len(intraday_positive)}",
        f"- Intraday position-sized variants: {len(intraday_position_sized)}",
        f"- Valid contract candidates: {len(candidates)}",
        f"- Shadow contract candidates: {len(shadow_candidates)}",
        f"- Rolling-training contract candidates: {len(rolling_candidates)}",
        "",
        "Contract gate audit:",
    ]
    for gate in payload["gates"]:
        lines.append(f"- {gate['name']}: {gate['status']} - {gate['detail']}")

    lines.extend([
        "",
        "Top walk-forward results:",
    ])
    if walk_rows:
        for row in sorted(walk_rows, key=lambda item: item["expectancy"], reverse=True)[:10]:
            lines.append(
                "- "
                f"{row['ticker']} {row['direction']} trades={row['trades']} "
                f"win_rate={row['win_rate']:.1%} expectancy={row['expectancy']:.2%} "
                f"pf={row['profit_factor']:.2f} selected={row['selected_variant'] or 'none'}"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Walk-forward rejection diagnostics:"])
    totals = walk_diagnostics["rejection_counts"]
    lines.append(
        "- "
        f"evaluated={walk_diagnostics['evaluated_variants']} active={walk_diagnostics['latest_active_variants']} "
        f"passed={walk_diagnostics['latest_passed_training_filter']} "
        f"no_active={totals['no_active_signal']} insufficient_trades={totals['insufficient_train_trades']} "
        f"negative_expectancy={totals['negative_train_expectancy']} low_pf={totals['low_train_profit_factor']} "
        f"low_win_rate={totals['low_train_win_rate']}"
    )
    rejected = walk_diagnostics["top_rejected_latest_variants"]
    if rejected:
        for row in rejected[:8]:
            lines.append(
                "- "
                f"{row['ticker']} {row['direction']} {row['reason']} {row['variant']} "
                f"train_trades={row['train_trades']} train_win_rate={row['train_win_rate']:.1%} "
                f"train_expectancy={row['train_expectancy']:.2%} train_pf={row['train_profit_factor']:.2f}"
            )

    lines.extend(["", "Intraday open-window variants:"])
    if intraday_positive:
        for row in sorted(
            intraday_positive,
            key=lambda item: (item["expectancy"], item["profit_factor"], item["win_rate"]),
            reverse=True,
        )[:10]:
            lines.append(
                "- "
                f"{row['ticker']} {row['direction']} {row['family']} window={row['window_minutes']}m "
                f"trades={row['trades']} win_rate={row['win_rate']:.1%} "
                f"expectancy={row['expectancy']:.2%} pf={row['profit_factor']:.2f}"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Contract audit by ticker:"])
    if contract_audits:
        for row in contract_audits[:12]:
            side = f" {row['side']}" if row.get("side") else ""
            lines.append(
                "- "
                f"{row['ticker']}{side} {row['status']} reason={row['reason']} "
                f"model_edge={row['model_edge_passed']} expiration={row.get('expiration') or 'none'} "
                f"viable_quotes={row.get('viable_rows', 0)}"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Shadow contract audit:"])
    if shadow_contract_audits:
        for row in shadow_contract_audits[:10]:
            side = f" {row['side']}" if row.get("side") else ""
            contract = row.get("candidate") if isinstance(row.get("candidate"), dict) else {}
            symbol = f" contract={contract.get('contract_symbol')}" if contract else ""
            lines.append(
                "- "
                f"{row['ticker']}{side} {row['status']} reason={row['reason']} "
                f"setup={row.get('setup') or 'none'} expiration={row.get('expiration') or 'none'}"
                f"{symbol}"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Latest rolling-training contract audit:"])
    if rolling_contract_audits:
        for row in rolling_contract_audits[:10]:
            side = f" {row['side']}" if row.get("side") else ""
            contract = row.get("candidate") if isinstance(row.get("candidate"), dict) else {}
            symbol = f" contract={contract.get('contract_symbol')}" if contract else ""
            lines.append(
                "- "
                f"{row['ticker']}{side} {row['status']} reason={row['reason']} "
                f"setup={row.get('setup') or 'none'} train_trades={row['selected_train_trades']} "
                f"train_expectancy={row['selected_train_expectancy']:.2%} train_pf={row['selected_train_profit_factor']:.2f}"
                f"{symbol}"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Most useful in-sample variants:"])
    if positive:
        for row in sorted(positive, key=lambda item: (item["expectancy"], item["profit_factor"]), reverse=True)[:10]:
            lines.append(
                "- "
                f"{row['ticker']} {row['direction']} {row['family']} {row['exit_profile']} "
                f"trades={row['trades']} win_rate={row['win_rate']:.1%} "
                f"expectancy={row['expectancy']:.2%} pf={row['profit_factor']:.2f}"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Indicator family aggregate:"])
    family_rows = _aggregate_rows(rows, "family")
    if family_rows:
        for row in family_rows[:10]:
            lines.append(
                "- "
                f"{row['key']} variants={row['variants']} positive={row['positive']} "
                f"accurate={row['accurate']} recent_robust={row['recent_robust']} "
                f"avg_expectancy={row['avg_expectancy']:.2%} "
                f"avg_recent_expectancy={row['avg_recent_expectancy']:.2%} "
                f"avg_win_rate={row['avg_win_rate']:.1%} avg_pf={row['avg_profit_factor']:.2f}"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Exit profile aggregate:"])
    exit_rows = _aggregate_rows(rows, "exit_profile")
    if exit_rows:
        for row in exit_rows:
            lines.append(
                "- "
                f"{row['key']} variants={row['variants']} positive={row['positive']} "
                f"accurate={row['accurate']} recent_robust={row['recent_robust']} "
                f"avg_expectancy={row['avg_expectancy']:.2%} "
                f"avg_recent_expectancy={row['avg_recent_expectancy']:.2%} "
                f"avg_win_rate={row['avg_win_rate']:.1%} avg_pf={row['avg_profit_factor']:.2f}"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Latest factor pressure:"])
    factor_rows = _latest_factor_rows(tickers)
    if factor_rows:
        for row in factor_rows[:12]:
            lines.append(
                "- "
                f"{row['ticker']} {row['name']} {row['direction']} "
                f"score={row['score']:.2f} value={row['value']:.4g}"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Recent-robust variants:"])
    if robust:
        for row in sorted(robust, key=lambda item: (item["recent_expectancy"], item["expectancy"]), reverse=True)[:10]:
            lines.append(
                "- "
                f"{row['ticker']} {row['direction']} {row['family']} {row['exit_profile']} "
                f"trades={row['trades']} recent_trades={row['recent_trades']} "
                f"recent_win_rate={row['recent_win_rate']:.1%} "
                f"recent_expectancy={row['recent_expectancy']:.2%} recent_pf={row['recent_profit_factor']:.2f}"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Consolidated robust setups:"])
    if unique_robust:
        for row in unique_robust[:10]:
            lines.append(
                "- "
                f"{row['ticker']} {row['direction']} {row['family']} {row['exit_profile']} "
                f"otm={row['strike_offset_pct']:.3f} duplicates={row['duplicate_variants']} "
                f"threshold={row['threshold']:.2f} recent_trades={row['recent_trades']} "
                f"recent_win_rate={row['recent_win_rate']:.1%} "
                f"recent_expectancy={row['recent_expectancy']:.2%} recent_pf={row['recent_profit_factor']:.2f}"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Position-sized robust setups:"])
    if unique_position_sized:
        for row in unique_position_sized[:10]:
            lines.append(
                "- "
                f"{row['ticker']} {row['direction']} {row['family']} {row['exit_profile']} "
                f"otm={row['strike_offset_pct']:.3f} duplicates={row['duplicate_variants']} "
                f"threshold={row['threshold']:.2f} recent_trades={row['recent_trades']} "
                f"recent_expectancy={row['recent_expectancy']:.2%} "
                f"sized_total={row['position_sized_total_return_pct']:.1f}% "
                f"sized_max_dd={row['position_sized_max_drawdown_pct']:.1f}%"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Stability-gated robust setups:"])
    if unique_stability:
        for row in unique_stability[:10]:
            lines.append(
                "- "
                f"{row['ticker']} {row['direction']} {row['family']} {row['exit_profile']} "
                f"otm={row['strike_offset_pct']:.3f} duplicates={row['duplicate_variants']} "
                f"confidence={row['positive_expectancy_confidence']:.1%} "
                f"z={row['expectancy_zscore']:.2f} recent_expectancy={row['recent_expectancy']:.2%} "
                f"sized_total={row['position_sized_total_return_pct']:.1f}%"
            )
    else:
        lines.append("- None")

    lines.extend(["", "Accuracy-gated in-sample variants:"])
    if accurate:
        for row in sorted(accurate, key=lambda item: (item["expectancy"], item["profit_factor"]), reverse=True)[:10]:
            lines.append(
                "- "
                f"{row['ticker']} {row['direction']} {row['family']} {row['exit_profile']} "
                f"trades={row['trades']} win_rate={row['win_rate']:.1%} "
                f"expectancy={row['expectancy']:.2%} pf={row['profit_factor']:.2f}"
            )
    else:
        lines.append("- None")
    lines.append("")
    return "\n".join(lines)


def build_decision_payload(report: dict[str, Any], *, source: str = "") -> dict[str, Any]:
    tickers = list(report.get("tickers") or [])
    rows = _flatten_opening_results(tickers)
    intraday_rows = _flatten_intraday_open_results(tickers)
    intraday_active = [row for row in intraday_rows if row["direction"] != "NO_TRADE"]
    intraday_positive = [
        row
        for row in intraday_active
        if row["trades"] >= 10
        and row["expectancy"] > 0
        and row["profit_factor"] > 1.0
        and row["win_rate"] >= 0.38
    ]
    intraday_position_sized = [row for row in intraday_positive if _position_sized_edge_passes(row, max_drawdown_pct=35.0)]
    intraday_stability = [row for row in intraday_position_sized if _stability_edge_passes(row)]
    active = [row for row in rows if row["direction"] != "NO_TRADE"]
    positive = [
        row
        for row in active
        if row["trades"] >= 50 and row["expectancy"] > 0 and row["profit_factor"] > 1.0
    ]
    accurate = [row for row in positive if row["win_rate"] >= 0.38]
    robust = [row for row in accurate if _recent_edge_passes(row)]
    position_sized_robust = [row for row in robust if _position_sized_edge_passes(row, max_drawdown_pct=35.0)]
    stability_robust = [row for row in position_sized_robust if _stability_edge_passes(row)]
    unique_accurate = _unique_setup_rows(accurate)
    unique_robust = _unique_setup_rows(robust)
    unique_position_sized = _unique_setup_rows(position_sized_robust)
    unique_stability = _unique_setup_rows(stability_robust)
    candidates = [ticker for ticker in tickers if ticker.get("candidate")]
    walk_rows = _walk_forward_rows(tickers)
    walk_diagnostics = _walk_forward_diagnostics(tickers)
    contract_audits = _contract_audit_rows(tickers)
    shadow_contract_audits = _shadow_contract_audit_rows(tickers)
    shadow_candidates = [row for row in shadow_contract_audits if row["status"] == "PASS" and row.get("candidate")]
    rolling_contract_audits = _rolling_contract_audit_rows(tickers)
    rolling_candidates = [row for row in rolling_contract_audits if row["status"] == "PASS" and row.get("candidate")]
    gates = _contract_gate_rows(report, walk_rows, candidates)
    decision = "NO_TRADE"
    reason = "No walk-forward contract candidate with a valid live option quote cleared the gate."
    if not bool(report.get("market_open_available", True)):
        reason = str(report.get("calendar_note") or "Requested target date is not a regular market session.")
    elif candidates and all(gate["status"] == "PASS" for gate in gates):
        decision = "CONTRACT_CANDIDATE"
        reason = "At least one walk-forward candidate has a valid same-day option quote."
    return {
        "source": source,
        "generated_at": report.get("generated_at"),
        "requested_target_date": report.get("requested_target_date"),
        "target_trade_date": report.get("target_trade_date"),
        "target_expiration": report.get("target_expiration"),
        "market_open_available": bool(report.get("market_open_available", True)),
        "decision": decision,
        "reason": reason,
        "counts": {
            "tickers": len(tickers),
            "opening_bell_variants": len(rows),
            "active_directional_variants": len(active),
            "positive_expectancy_variants": len(positive),
            "accuracy_gated_variants": len(accurate),
            "recent_robust_variants": len(robust),
            "unique_accuracy_gated_setups": len(unique_accurate),
            "unique_recent_robust_setups": len(unique_robust),
            "position_sized_robust_variants": len(position_sized_robust),
            "unique_position_sized_robust_setups": len(unique_position_sized),
            "stability_gated_robust_variants": len(stability_robust),
            "unique_stability_gated_setups": len(unique_stability),
            "intraday_open_window_variants": len(intraday_rows),
            "intraday_active_variants": len(intraday_active),
            "intraday_positive_variants": len(intraday_positive),
            "intraday_position_sized_variants": len(intraday_position_sized),
            "intraday_stability_gated_variants": len(intraday_stability),
            "valid_contract_candidates": len(candidates),
            "shadow_contract_candidates": len(shadow_candidates),
            "rolling_contract_candidates": len(rolling_candidates),
        },
        "gates": gates,
        "contract": candidates[0].get("candidate") if candidates else None,
        "contract_audits": contract_audits,
        "contract_audit_reasons": _contract_audit_reason_counts(contract_audits),
        "shadow_contract": shadow_candidates[0].get("candidate") if shadow_candidates else None,
        "shadow_contract_audits": shadow_contract_audits,
        "shadow_contract_audit_reasons": _contract_audit_reason_counts(shadow_contract_audits),
        "top_shadow_contract_candidates": shadow_candidates[:10],
        "rolling_contract": rolling_candidates[0].get("candidate") if rolling_candidates else None,
        "rolling_contract_audits": rolling_contract_audits,
        "rolling_contract_audit_reasons": _contract_audit_reason_counts(rolling_contract_audits),
        "top_rolling_contract_candidates": rolling_candidates[:10],
        "top_walk_forward": sorted(walk_rows, key=lambda item: item["expectancy"], reverse=True)[:10],
        "top_positive_variants": sorted(
            positive,
            key=lambda item: (item["expectancy"], item["profit_factor"]),
            reverse=True,
        )[:10],
        "top_accuracy_gated_variants": sorted(
            accurate,
            key=lambda item: (item["expectancy"], item["profit_factor"]),
            reverse=True,
        )[:10],
        "top_recent_robust_variants": sorted(
            robust,
            key=lambda item: (item["recent_expectancy"], item["expectancy"], item["profit_factor"]),
            reverse=True,
        )[:10],
        "top_unique_accuracy_gated_setups": unique_accurate[:10],
        "top_unique_recent_robust_setups": unique_robust[:10],
        "top_unique_position_sized_robust_setups": unique_position_sized[:10],
        "top_unique_stability_gated_setups": unique_stability[:10],
        "top_intraday_open_window_variants": sorted(
            intraday_positive,
            key=lambda item: (item["expectancy"], item["profit_factor"], item["win_rate"]),
            reverse=True,
        )[:10],
        "top_intraday_position_sized_variants": sorted(
            intraday_position_sized,
            key=lambda item: (
                item["position_sized_total_return_pct"],
                -item["position_sized_max_drawdown_pct"],
                item["expectancy"],
            ),
            reverse=True,
        )[:10],
        "top_intraday_stability_gated_variants": sorted(
            intraday_stability,
            key=lambda item: (
                item["positive_expectancy_confidence"],
                item["position_sized_total_return_pct"],
                -item["position_sized_max_drawdown_pct"],
            ),
            reverse=True,
        )[:10],
        "indicator_family_aggregate": _aggregate_rows(rows, "family"),
        "exit_profile_aggregate": _aggregate_rows(rows, "exit_profile"),
        "intraday_open_window_aggregate": _aggregate_intraday_rows(intraday_rows, "window_minutes"),
        "latest_factor_pressure": _latest_factor_rows(tickers)[:12],
        "walk_forward_diagnostics": walk_diagnostics,
    }


def _flatten_opening_results(tickers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ticker in tickers:
        symbol = str(ticker.get("ticker") or "")
        for result in list(ticker.get("results") or []):
            name = str(result.get("name") or "")
            if not name.startswith("prior-close-open-0dte-"):
                continue
            metrics = result.get("metrics") if isinstance(result.get("metrics"), dict) else {}
            latest = result.get("latest_signal") if isinstance(result.get("latest_signal"), dict) else {}
            rows.append(
                {
                    "ticker": symbol,
                    "name": name,
                    "family": str(latest.get("score_name") or _family_from_name(name)),
                    "exit_profile": str(latest.get("exit_profile") or _exit_from_name(name)),
                    "threshold": float(latest.get("threshold") or 0.0),
                    "strike_offset_pct": float(latest.get("strike_offset_pct") or 0.0),
                    "direction": str(result.get("direction") or "NO_TRADE"),
                    "score": float(result.get("score") or 0.0),
                    "trades": int(metrics.get("trades") or 0),
                    "win_rate": float(metrics.get("win_rate") or 0.0),
                    "expectancy": float(metrics.get("expectancy") or 0.0),
                    "profit_factor": float(metrics.get("profit_factor") or 0.0),
                    "return_std": float(metrics.get("return_std") or 0.0),
                    "expectancy_std_error": float(metrics.get("expectancy_std_error") or 0.0),
                    "expectancy_zscore": float(metrics.get("expectancy_zscore") or 0.0),
                    "positive_expectancy_confidence": float(metrics.get("positive_expectancy_confidence") or 0.0),
                    "recent_trades": int(latest.get("recent_trades") or 0),
                    "recent_win_rate": float(latest.get("recent_win_rate") or 0.0),
                    "recent_expectancy": float(latest.get("recent_expectancy") or 0.0),
                    "recent_profit_factor": float(latest.get("recent_profit_factor") or 0.0),
                    "recent_p95_loss": float(latest.get("recent_p95_loss") or 0.0),
                    "position_fraction": float(metrics.get("position_fraction") or POSITION_FRACTION),
                    "position_sized_expectancy": float(metrics.get("position_sized_expectancy") or 0.0),
                    "position_sized_total_return_pct": float(metrics.get("position_sized_total_return_pct") or 0.0),
                    "position_sized_max_drawdown_pct": float(metrics.get("position_sized_max_drawdown_pct") or 0.0),
                    "position_sized_p95_loss": float(metrics.get("position_sized_p95_loss") or 0.0),
                }
            )
    return rows


def _flatten_intraday_open_results(tickers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ticker in tickers:
        symbol = str(ticker.get("ticker") or "")
        for result in list(ticker.get("results") or []):
            name = str(result.get("name") or "")
            if not name.startswith("intraday-open-0dte-"):
                continue
            metrics = result.get("metrics") if isinstance(result.get("metrics"), dict) else {}
            latest = result.get("latest_signal") if isinstance(result.get("latest_signal"), dict) else {}
            rows.append(
                {
                    "ticker": symbol,
                    "name": name,
                    "family": str(latest.get("score_name") or _intraday_family_from_name(name)),
                    "threshold": float(latest.get("threshold") or 0.0),
                    "strike_offset_pct": float(latest.get("strike_offset_pct") or 0.0),
                    "window_minutes": int(latest.get("window_minutes") or _window_from_intraday_name(name)),
                    "direction": str(result.get("direction") or "NO_TRADE"),
                    "score": float(result.get("score") or 0.0),
                    "trades": int(metrics.get("trades") or 0),
                    "win_rate": float(metrics.get("win_rate") or 0.0),
                    "expectancy": float(metrics.get("expectancy") or 0.0),
                    "profit_factor": float(metrics.get("profit_factor") or 0.0),
                    "return_std": float(metrics.get("return_std") or 0.0),
                    "expectancy_std_error": float(metrics.get("expectancy_std_error") or 0.0),
                    "expectancy_zscore": float(metrics.get("expectancy_zscore") or 0.0),
                    "positive_expectancy_confidence": float(metrics.get("positive_expectancy_confidence") or 0.0),
                    "median_return": float(metrics.get("median_return") or 0.0),
                    "p95_loss": float(metrics.get("p95_loss") or 0.0),
                    "total_return_pct": float(metrics.get("total_return_pct") or 0.0),
                    "position_fraction": float(metrics.get("position_fraction") or POSITION_FRACTION),
                    "position_sized_expectancy": float(metrics.get("position_sized_expectancy") or 0.0),
                    "position_sized_total_return_pct": float(metrics.get("position_sized_total_return_pct") or 0.0),
                    "position_sized_max_drawdown_pct": float(metrics.get("position_sized_max_drawdown_pct") or 0.0),
                    "position_sized_p95_loss": float(metrics.get("position_sized_p95_loss") or 0.0),
                    "source": str(latest.get("source") or ""),
                }
            )
    return rows


def _walk_forward_rows(tickers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ticker in tickers:
        symbol = str(ticker.get("ticker") or "")
        for result in list(ticker.get("results") or []):
            if result.get("name") != "walk-forward-open-0dte-selector":
                continue
            metrics = result.get("metrics") if isinstance(result.get("metrics"), dict) else {}
            latest = result.get("latest_signal") if isinstance(result.get("latest_signal"), dict) else {}
            rows.append(
                {
                    "ticker": symbol,
                    "direction": str(result.get("direction") or "NO_TRADE"),
                    "trades": int(metrics.get("trades") or 0),
                    "win_rate": float(metrics.get("win_rate") or 0.0),
                    "expectancy": float(metrics.get("expectancy") or 0.0),
                    "profit_factor": float(metrics.get("profit_factor") or 0.0),
                    "selected_variant": str(latest.get("selected_variant") or ""),
                }
            )
    return rows


def _walk_forward_diagnostics(tickers: list[dict[str, Any]]) -> dict[str, Any]:
    totals = {
        "no_active_signal": 0,
        "insufficient_train_trades": 0,
        "negative_train_expectancy": 0,
        "low_train_profit_factor": 0,
        "low_train_win_rate": 0,
    }
    evaluated = 0
    active = 0
    passed = 0
    rejected: list[dict[str, Any]] = []
    for ticker in tickers:
        symbol = str(ticker.get("ticker") or "")
        for result in list(ticker.get("results") or []):
            if result.get("name") != "walk-forward-open-0dte-selector":
                continue
            latest = result.get("latest_signal") if isinstance(result.get("latest_signal"), dict) else {}
            evaluated += int(latest.get("evaluated_variants") or 0)
            active += int(latest.get("latest_active_variants") or 0)
            passed += int(latest.get("latest_passed_training_filter") or 0)
            counts = latest.get("latest_rejection_counts") if isinstance(latest.get("latest_rejection_counts"), dict) else {}
            for key in totals:
                totals[key] += int(counts.get(key) or 0)
            for row in list(latest.get("top_rejected_latest_variants") or []):
                if not isinstance(row, dict):
                    continue
                rejected.append(
                    {
                        "ticker": symbol,
                        "variant": str(row.get("variant") or ""),
                        "direction": str(row.get("direction") or ""),
                        "score": float(row.get("score") or 0.0),
                        "reason": str(row.get("reason") or ""),
                        "train_trades": int(row.get("train_trades") or 0),
                        "train_win_rate": float(row.get("train_win_rate") or 0.0),
                        "train_expectancy": float(row.get("train_expectancy") or 0.0),
                        "train_profit_factor": float(row.get("train_profit_factor") or 0.0),
                    }
                )
    return {
        "evaluated_variants": evaluated,
        "latest_active_variants": active,
        "latest_passed_training_filter": passed,
        "rejection_counts": totals,
        "top_rejected_latest_variants": sorted(
            rejected,
            key=lambda item: (
                item["train_expectancy"],
                item["train_profit_factor"],
                item["train_win_rate"],
                abs(float(item["score"])),
            ),
            reverse=True,
        )[:10],
    }


def _contract_audit_rows(tickers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ticker in tickers:
        audit = ticker.get("contract_audit") if isinstance(ticker, dict) else None
        if not isinstance(audit, dict):
            continue
        rows.append(
            {
                "ticker": str(audit.get("ticker") or ticker.get("ticker") or ""),
                "status": str(audit.get("status") or "FAIL"),
                "reason": str(audit.get("reason") or ""),
                "model_edge_passed": bool(audit.get("model_edge_passed")),
                "side": str(audit.get("side") or ""),
                "target_expiration": audit.get("target_expiration"),
                "expiration": audit.get("expiration"),
                "spot": audit.get("spot"),
                "rows": int(audit.get("rows") or 0),
                "preferred_rows": int(audit.get("preferred_rows") or 0),
                "viable_rows": int(audit.get("viable_rows") or 0),
                "option_errors": list(audit.get("option_errors") or []),
                "candidate": audit.get("candidate"),
                "closest_rejected": audit.get("closest_rejected"),
            }
        )
    return sorted(rows, key=lambda row: (row["status"] == "PASS", row["model_edge_passed"], row["viable_rows"]), reverse=True)


def _shadow_contract_audit_rows(tickers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ticker in tickers:
        audit = ticker.get("shadow_contract_audit") if isinstance(ticker, dict) else None
        if not isinstance(audit, dict):
            continue
        rows.append(
            {
                "ticker": str(audit.get("ticker") or ticker.get("ticker") or ""),
                "status": str(audit.get("status") or "FAIL"),
                "reason": str(audit.get("reason") or ""),
                "shadow": bool(audit.get("shadow")),
                "shadow_edge_passed": bool(audit.get("shadow_edge_passed")),
                "side": str(audit.get("side") or ""),
                "setup": str(audit.get("setup") or ""),
                "setup_score": float(audit.get("setup_score") or 0.0),
                "setup_trades": int(audit.get("setup_trades") or 0),
                "setup_win_rate": float(audit.get("setup_win_rate") or 0.0),
                "setup_expectancy": float(audit.get("setup_expectancy") or 0.0),
                "setup_profit_factor": float(audit.get("setup_profit_factor") or 0.0),
                "setup_position_sized_total_return_pct": float(
                    audit.get("setup_position_sized_total_return_pct") or 0.0
                ),
                "setup_position_sized_max_drawdown_pct": float(
                    audit.get("setup_position_sized_max_drawdown_pct") or 0.0
                ),
                "setup_recent_trades": int(audit.get("setup_recent_trades") or 0),
                "setup_recent_win_rate": float(audit.get("setup_recent_win_rate") or 0.0),
                "setup_recent_expectancy": float(audit.get("setup_recent_expectancy") or 0.0),
                "setup_recent_profit_factor": float(audit.get("setup_recent_profit_factor") or 0.0),
                "target_expiration": audit.get("target_expiration"),
                "expiration": audit.get("expiration"),
                "spot": audit.get("spot"),
                "rows": int(audit.get("rows") or 0),
                "preferred_rows": int(audit.get("preferred_rows") or 0),
                "viable_rows": int(audit.get("viable_rows") or 0),
                "option_errors": list(audit.get("option_errors") or []),
                "candidate": audit.get("candidate"),
                "closest_rejected": audit.get("closest_rejected"),
            }
        )
    return sorted(
        rows,
        key=lambda row: (
            row["status"] == "PASS",
            row["shadow_edge_passed"],
            row["setup_recent_expectancy"],
            row["setup_position_sized_total_return_pct"],
            row["viable_rows"],
        ),
        reverse=True,
    )


def _rolling_contract_audit_rows(tickers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ticker in tickers:
        audit = ticker.get("rolling_contract_audit") if isinstance(ticker, dict) else None
        if not isinstance(audit, dict):
            continue
        rows.append(
            {
                "ticker": str(audit.get("ticker") or ticker.get("ticker") or ""),
                "status": str(audit.get("status") or "FAIL"),
                "reason": str(audit.get("reason") or ""),
                "rolling": bool(audit.get("rolling")),
                "rolling_edge_passed": bool(audit.get("rolling_edge_passed")),
                "side": str(audit.get("side") or ""),
                "setup": str(audit.get("setup") or ""),
                "setup_score": float(audit.get("setup_score") or 0.0),
                "latest_passed_training_filter": int(audit.get("latest_passed_training_filter") or 0),
                "selected_train_trades": int(audit.get("selected_train_trades") or 0),
                "selected_train_win_rate": float(audit.get("selected_train_win_rate") or 0.0),
                "selected_train_expectancy": float(audit.get("selected_train_expectancy") or 0.0),
                "selected_train_profit_factor": float(audit.get("selected_train_profit_factor") or 0.0),
                "selected_train_expectancy_zscore": float(audit.get("selected_train_expectancy_zscore") or 0.0),
                "selected_train_positive_expectancy_confidence": float(
                    audit.get("selected_train_positive_expectancy_confidence") or 0.0
                ),
                "walk_forward_trades": int(audit.get("walk_forward_trades") or 0),
                "walk_forward_win_rate": float(audit.get("walk_forward_win_rate") or 0.0),
                "walk_forward_expectancy": float(audit.get("walk_forward_expectancy") or 0.0),
                "walk_forward_profit_factor": float(audit.get("walk_forward_profit_factor") or 0.0),
                "walk_forward_position_sized_total_return_pct": float(
                    audit.get("walk_forward_position_sized_total_return_pct") or 0.0
                ),
                "walk_forward_position_sized_max_drawdown_pct": float(
                    audit.get("walk_forward_position_sized_max_drawdown_pct") or 0.0
                ),
                "target_expiration": audit.get("target_expiration"),
                "expiration": audit.get("expiration"),
                "spot": audit.get("spot"),
                "rows": int(audit.get("rows") or 0),
                "preferred_rows": int(audit.get("preferred_rows") or 0),
                "viable_rows": int(audit.get("viable_rows") or 0),
                "option_errors": list(audit.get("option_errors") or []),
                "candidate": audit.get("candidate"),
                "closest_rejected": audit.get("closest_rejected"),
            }
        )
    return sorted(
        rows,
        key=lambda row: (
            row["status"] == "PASS",
            row["rolling_edge_passed"],
            row["selected_train_expectancy"],
            row["selected_train_profit_factor"],
            row["viable_rows"],
        ),
        reverse=True,
    )


def _contract_audit_reason_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        reason = str(row.get("reason") or "unknown")
        counts[reason] = counts.get(reason, 0) + 1
    return dict(sorted(counts.items()))


def _contract_gate_rows(
    report: dict[str, Any],
    walk_rows: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
) -> list[dict[str, str]]:
    market_open = bool(report.get("market_open_available", True))
    tickers = list(report.get("tickers") or [])
    diagnostics = _walk_forward_diagnostics(tickers)
    edge_rows = [
        row
        for row in walk_rows
        if row["direction"] != "NO_TRADE"
        and row["trades"] >= 20
        and row["expectancy"] > 0
        and row["profit_factor"] > 1.0
        and row["win_rate"] >= 0.38
    ]
    quote_count = len(candidates)
    return [
        {
            "name": "Calendar",
            "status": "PASS" if market_open else "FAIL",
            "detail": str(report.get("calendar_note") or "No calendar note supplied."),
        },
        {
            "name": "Walk-forward edge",
            "status": "PASS" if edge_rows else "FAIL",
            "detail": (
                f"{len(edge_rows)} ticker setup(s) cleared full walk-forward validation. "
                f"{diagnostics['latest_passed_training_filter']} latest variant(s) passed the rolling training filter."
            ),
        },
        {
            "name": "Live 0DTE quote",
            "status": "PASS" if quote_count else "FAIL",
            "detail": f"{quote_count} setup(s) had a valid same-day option chain quote after spread and zero-quote filters.",
        },
        {
            "name": "Final contract",
            "status": "PASS" if market_open and edge_rows and quote_count else "FAIL",
            "detail": "A contract requires all previous gates to pass.",
        },
    ]


def _recent_edge_passes(row: dict[str, Any]) -> bool:
    return (
        int(row.get("recent_trades") or 0) >= 20
        and float(row.get("recent_expectancy") or 0.0) > 0
        and float(row.get("recent_profit_factor") or 0.0) > 1.0
        and float(row.get("recent_win_rate") or 0.0) >= 0.38
    )


def _position_sized_edge_passes(row: dict[str, Any], *, max_drawdown_pct: float) -> bool:
    return (
        float(row.get("position_sized_total_return_pct") or 0.0) > 0
        and 0.0 < float(row.get("position_sized_max_drawdown_pct") or 0.0) <= max_drawdown_pct
        and float(row.get("position_sized_expectancy") or 0.0) > 0
    )


def _stability_edge_passes(row: dict[str, Any], *, min_confidence: float = 0.60) -> bool:
    return (
        float(row.get("positive_expectancy_confidence") or 0.0) >= min_confidence
        and float(row.get("expectancy_zscore") or 0.0) > 0.0
    )


def _unique_setup_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, str, float], list[dict[str, Any]]] = {}
    for row in rows:
        key = (
            str(row.get("ticker") or ""),
            str(row.get("direction") or ""),
            str(row.get("family") or ""),
            str(row.get("exit_profile") or ""),
            round(float(row.get("strike_offset_pct") or 0.0), 4),
        )
        grouped.setdefault(key, []).append(row)

    output: list[dict[str, Any]] = []
    for key, group_rows in grouped.items():
        best = max(
            group_rows,
            key=lambda item: (
                float(item.get("recent_expectancy") or 0.0),
                float(item.get("expectancy") or 0.0),
                float(item.get("profit_factor") or 0.0),
                float(item.get("win_rate") or 0.0),
            ),
        )
        row = dict(best)
        row["duplicate_variants"] = len(group_rows)
        row["thresholds"] = sorted({float(item.get("threshold") or 0.0) for item in group_rows})
        output.append(row)

    return sorted(
        output,
        key=lambda item: (
            float(item.get("recent_expectancy") or 0.0),
            float(item.get("expectancy") or 0.0),
            float(item.get("profit_factor") or 0.0),
            float(item.get("win_rate") or 0.0),
        ),
        reverse=True,
    )


def _aggregate_rows(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row["trades"] < 50:
            continue
        buckets.setdefault(str(row.get(key) or "unknown"), []).append(row)
    output: list[dict[str, Any]] = []
    for bucket_key, bucket_rows in buckets.items():
        if not bucket_rows:
            continue
        positive = [
            row
            for row in bucket_rows
            if row["expectancy"] > 0 and row["profit_factor"] > 1.0
        ]
        accurate = [row for row in positive if row["win_rate"] >= 0.38]
        robust = [row for row in accurate if _recent_edge_passes(row)]
        output.append(
            {
                "key": bucket_key,
                "variants": len(bucket_rows),
                "positive": len(positive),
                "accurate": len(accurate),
                "recent_robust": len(robust),
                "avg_expectancy": sum(row["expectancy"] for row in bucket_rows) / len(bucket_rows),
                "avg_win_rate": sum(row["win_rate"] for row in bucket_rows) / len(bucket_rows),
                "avg_profit_factor": sum(row["profit_factor"] for row in bucket_rows) / len(bucket_rows),
                "avg_recent_expectancy": sum(row["recent_expectancy"] for row in bucket_rows) / len(bucket_rows),
                "avg_recent_win_rate": sum(row["recent_win_rate"] for row in bucket_rows) / len(bucket_rows),
                "avg_recent_profit_factor": sum(row["recent_profit_factor"] for row in bucket_rows) / len(bucket_rows),
            }
        )
    return sorted(
        output,
        key=lambda row: (row["recent_robust"], row["accurate"], row["positive"], row["avg_expectancy"]),
        reverse=True,
    )


def _aggregate_intraday_rows(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row["trades"] < 10:
            continue
        buckets.setdefault(str(row.get(key) or "unknown"), []).append(row)
    output: list[dict[str, Any]] = []
    for bucket_key, bucket_rows in buckets.items():
        active = [row for row in bucket_rows if row["direction"] != "NO_TRADE"]
        positive = [
            row
            for row in active
            if row["expectancy"] > 0 and row["profit_factor"] > 1.0 and row["win_rate"] >= 0.38
        ]
        output.append(
            {
                "key": bucket_key,
                "variants": len(bucket_rows),
                "active": len(active),
                "positive": len(positive),
                "avg_expectancy": sum(row["expectancy"] for row in bucket_rows) / len(bucket_rows),
                "avg_win_rate": sum(row["win_rate"] for row in bucket_rows) / len(bucket_rows),
                "avg_profit_factor": sum(row["profit_factor"] for row in bucket_rows) / len(bucket_rows),
            }
        )
    return sorted(
        output,
        key=lambda row: (row["positive"], row["avg_expectancy"], row["avg_profit_factor"]),
        reverse=True,
    )


def _latest_factor_rows(tickers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ticker in tickers:
        symbol = str(ticker.get("ticker") or "")
        for factor in list(ticker.get("factors") or []):
            if not isinstance(factor, dict):
                continue
            rows.append(
                {
                    "ticker": symbol,
                    "name": str(factor.get("name") or ""),
                    "direction": str(factor.get("direction") or ""),
                    "score": float(factor.get("score") or 0.0),
                    "value": float(factor.get("value") or 0.0),
                }
            )
    return sorted(rows, key=lambda row: abs(row["score"]), reverse=True)


def _family_from_name(name: str) -> str:
    prefix = "prior-close-open-0dte-"
    body = name[len(prefix) :] if name.startswith(prefix) else name
    return body.split("-th", 1)[0]


def _intraday_family_from_name(name: str) -> str:
    prefix = "intraday-open-0dte-"
    body = name[len(prefix) :] if name.startswith(prefix) else name
    return body.split("-th", 1)[0]


def _window_from_intraday_name(name: str) -> int:
    marker = "-win"
    if marker not in name:
        return 0
    body = name.rsplit(marker, 1)[-1]
    try:
        return int(body.rstrip("m") or 0)
    except ValueError:
        return 0


def _exit_from_name(name: str) -> str:
    marker = "-exit"
    if marker not in name:
        return "unknown"
    return name.rsplit(marker, 1)[-1]


def _fmt(value: float | None) -> str:
    if value is None or not math.isfinite(value):
        return "n/a"
    return f"{value:.2f}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.research.zero_dte")
    parser.add_argument("--tickers", nargs="*", default=LIQUID_UNIVERSE)
    parser.add_argument("--daily-period", default="5y")
    parser.add_argument("--intraday-period", default="60d")
    parser.add_argument("--thresholds", nargs="*", type=float, default=[0.10, 0.15, 0.20, 0.25, 0.30])
    parser.add_argument("--scores", nargs="*", default=list(SCORE_FUNCTIONS))
    parser.add_argument("--target-date", default=date.today().isoformat(), help="YYYY-MM-DD target 0DTE date")
    parser.add_argument("--input-report", default="", help="Existing JSON report to summarize")
    parser.add_argument("--summary-output", default="", help="Write a Markdown decision summary")
    parser.add_argument("--decision-output", default="", help="Write a machine-readable JSON decision payload")
    parser.add_argument("--output", default="")
    args = parser.parse_args(argv)

    if args.input_report:
        input_path = Path(args.input_report)
        report_data = json.loads(input_path.read_text(encoding="utf-8"))
        markdown = build_decision_markdown(report_data, source=str(input_path))
        print(markdown)
        if args.summary_output:
            summary_path = Path(args.summary_output)
            summary_path.parent.mkdir(parents=True, exist_ok=True)
            summary_path.write_text(markdown, encoding="utf-8")
            print(f"wrote_summary={summary_path}")
        if args.decision_output:
            decision_path = Path(args.decision_output)
            decision_path.parent.mkdir(parents=True, exist_ok=True)
            decision_path.write_text(
                json.dumps(build_decision_payload(report_data, source=str(input_path)), indent=2),
                encoding="utf-8",
            )
            print(f"wrote_decision={decision_path}")
        return 0

    report = run_research(
        [ticker.upper() for ticker in args.tickers],
        daily_period=args.daily_period,
        intraday_period=args.intraday_period,
        thresholds=args.thresholds,
        score_names=args.scores,
        target_date=parse_target_date(args.target_date),
    )
    summary = summarize_report(report, limit=12)
    print(summary)
    if args.output:
        path = Path(args.output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(serialize_report(report), indent=2), encoding="utf-8")
        print(f"\nwrote={path}")
    if args.summary_output:
        summary_path = Path(args.summary_output)
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(build_decision_markdown(serialize_report(report), source=args.output), encoding="utf-8")
        print(f"wrote_summary={summary_path}")
    if args.decision_output:
        decision_path = Path(args.decision_output)
        decision_path.parent.mkdir(parents=True, exist_ok=True)
        decision_path.write_text(
            json.dumps(build_decision_payload(serialize_report(report), source=args.output), indent=2),
            encoding="utf-8",
        )
        print(f"wrote_decision={decision_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
