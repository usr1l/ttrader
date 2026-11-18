from __future__ import annotations

import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.config import get_settings
from app.training.features import FEATURE_COLUMNS, SupervisedFrame, build_supervised_frame


@dataclass
class CandidateModel:
    model_key: str
    model_kind: str
    horizon: int
    feature_columns: list[str]
    metrics: dict[str, Any]
    artifact: dict[str, Any]


@dataclass
class TrainingSelection:
    selected: CandidateModel | None
    candidates: list[CandidateModel]
    missing_data: list[str]
    supervised: SupervisedFrame


def walk_forward_splits(n_rows: int, *, n_splits: int = 5) -> list[tuple[np.ndarray, np.ndarray]]:
    if n_rows < 12:
        return []
    splits = max(2, min(n_splits, n_rows // 20 if n_rows >= 60 else 2))
    test_size = max(5, n_rows // (splits + 2))
    output: list[tuple[np.ndarray, np.ndarray]] = []
    for split_idx in range(splits):
        test_start = n_rows - (splits - split_idx) * test_size
        test_end = test_start + test_size
        if test_start <= 5 or test_end > n_rows:
            continue
        train_idx = np.arange(0, test_start)
        test_idx = np.arange(test_start, test_end)
        if len(train_idx) and len(test_idx):
            output.append((train_idx, test_idx))
    return output


def compute_trade_metrics(
    predicted_return: np.ndarray,
    actual_return: np.ndarray,
    *,
    min_trade_count: int,
    threshold: float = 0.0025,
) -> dict[str, Any]:
    predicted_return = np.asarray(predicted_return, dtype=float)
    actual_return = np.asarray(actual_return, dtype=float)
    direction = np.where(predicted_return >= threshold, 1, np.where(predicted_return <= -threshold, -1, 0))
    trade_returns = direction * actual_return
    trade_returns = trade_returns[direction != 0]
    trade_count = int(len(trade_returns))
    if trade_count == 0:
        return {
            "trades": 0,
            "expectancy": 0.0,
            "profit_factor": 0.0,
            "win_rate": 0.0,
            "max_drawdown_pct": 0.0,
            "score": -1.0,
            "passes_min_trades": False,
        }

    wins = trade_returns[trade_returns > 0]
    losses = trade_returns[trade_returns <= 0]
    gross_profit = float(wins.sum())
    gross_loss = abs(float(losses.sum()))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else (gross_profit if gross_profit > 0 else 0.0)
    expectancy = float(trade_returns.mean())
    equity = np.cumprod(1.0 + trade_returns)
    peaks = np.maximum.accumulate(equity)
    drawdowns = np.where(peaks > 0, (peaks - equity) / peaks, 0.0)
    max_drawdown = float(drawdowns.max()) if len(drawdowns) else 0.0
    win_rate = float(len(wins) / trade_count)
    passes_min_trades = trade_count >= min_trade_count
    score = (
        expectancy * 100.0
        + min(profit_factor, 4.0) * 0.15
        + min(trade_count / max(min_trade_count, 1), 2.0) * 0.05
        - max_drawdown * 0.75
    )
    if not passes_min_trades:
        score -= 0.5
    return {
        "trades": trade_count,
        "expectancy": expectancy,
        "profit_factor": float(profit_factor),
        "win_rate": win_rate,
        "max_drawdown_pct": max_drawdown * 100.0,
        "score": float(score),
        "passes_min_trades": passes_min_trades,
    }


def train_models(
    ticker: str,
    equity_history: pd.DataFrame,
    *,
    min_rows: int | None = None,
    min_trade_count: int | None = None,
) -> TrainingSelection:
    settings = get_settings()
    min_rows = min_rows or settings.training_min_rows
    min_trade_count = min_trade_count or settings.training_min_trades
    supervised = build_supervised_frame(equity_history)
    frame = supervised.frame.copy()
    missing: list[str] = []
    candidates: list[CandidateModel] = []

    usable = frame.dropna(subset=["y_return_1", "y_high_1", "y_low_1"])
    if len(usable) < min_rows:
        missing.append(f"insufficient_equity_rows:{len(usable)}/{min_rows}")
        return TrainingSelection(selected=None, candidates=[], missing_data=missing, supervised=supervised)

    for horizon in (1, 5):
        baseline = _train_baseline_candidate(ticker, frame, horizon, min_trade_count=min_trade_count)
        if baseline is not None:
            candidates.append(baseline)
        sklearn_candidate = _train_sklearn_candidate(ticker, frame, horizon, min_trade_count=min_trade_count)
        if sklearn_candidate is not None:
            candidates.append(sklearn_candidate)

    if not candidates:
        missing.append("no_candidate_models")
        return TrainingSelection(selected=None, candidates=[], missing_data=missing, supervised=supervised)

    eligible = [c for c in candidates if bool(c.metrics.get("passes_min_trades"))]
    selected_pool = eligible if eligible else candidates
    selected = max(
        selected_pool,
        key=lambda c: (
            float(c.metrics.get("score", -999.0)),
            float(c.metrics.get("profit_factor", 0.0)),
            int(c.metrics.get("trades", 0)),
        ),
    )
    if not eligible:
        missing.append("candidate_models_below_min_trade_count")
    return TrainingSelection(
        selected=selected,
        candidates=candidates,
        missing_data=missing,
        supervised=supervised,
    )


def _train_baseline_candidate(
    ticker: str,
    frame: pd.DataFrame,
    horizon: int,
    *,
    min_trade_count: int,
) -> CandidateModel | None:
    target = f"y_return_{horizon}"
    high_target = f"y_high_{horizon}"
    low_target = f"y_low_{horizon}"
    rows = frame.dropna(subset=[target, high_target, low_target]).reset_index(drop=True)
    if len(rows) < 20:
        return None

    preds: list[float] = []
    actual: list[float] = []
    splits = walk_forward_splits(len(rows))
    if not splits:
        return None
    for _, test_idx in splits:
        test = rows.iloc[test_idx]
        pred_return, _, _ = _predict_baseline_from_features(test)
        preds.extend(pred_return.tolist())
        actual.extend(test[target].astype(float).to_numpy().tolist())
    metrics = compute_trade_metrics(
        np.asarray(preds, dtype=float),
        np.asarray(actual, dtype=float),
        min_trade_count=min_trade_count,
    )
    return CandidateModel(
        model_key=f"{ticker.upper()}-technical-baseline-{horizon}d",
        model_kind="technical_baseline",
        horizon=horizon,
        feature_columns=FEATURE_COLUMNS.copy(),
        metrics={**metrics, "horizon": horizon},
        artifact={
            "model_kind": "technical_baseline",
            "horizon": horizon,
            "feature_columns": FEATURE_COLUMNS.copy(),
            "ticker": ticker.upper(),
        },
    )


def _train_sklearn_candidate(
    ticker: str,
    frame: pd.DataFrame,
    horizon: int,
    *,
    min_trade_count: int,
) -> CandidateModel | None:
    try:
        from sklearn.ensemble import HistGradientBoostingRegressor
        from sklearn.model_selection import TimeSeriesSplit
    except Exception:
        return None

    target = f"y_return_{horizon}"
    high_target = f"y_high_{horizon}"
    low_target = f"y_low_{horizon}"
    rows = frame.dropna(subset=[target, high_target, low_target]).reset_index(drop=True)
    if len(rows) < 60:
        return None

    x = rows[FEATURE_COLUMNS].astype(float)
    y = rows[target].astype(float)
    split_count = max(2, min(5, len(rows) // 40))
    splitter = TimeSeriesSplit(n_splits=split_count, gap=horizon)
    preds = np.full(len(rows), np.nan, dtype=float)
    for train_idx, test_idx in splitter.split(x):
        model = HistGradientBoostingRegressor(
            max_iter=120,
            learning_rate=0.05,
            max_leaf_nodes=15,
            l2_regularization=0.01,
            random_state=42,
        )
        model.fit(x.iloc[train_idx], y.iloc[train_idx])
        preds[test_idx] = model.predict(x.iloc[test_idx])

    mask = ~np.isnan(preds)
    if mask.sum() == 0:
        return None
    metrics = compute_trade_metrics(
        preds[mask],
        y.to_numpy()[mask],
        min_trade_count=min_trade_count,
    )

    return_model = HistGradientBoostingRegressor(
        max_iter=160,
        learning_rate=0.05,
        max_leaf_nodes=15,
        l2_regularization=0.01,
        random_state=42,
    )
    high_model = HistGradientBoostingRegressor(
        max_iter=120,
        learning_rate=0.05,
        max_leaf_nodes=15,
        l2_regularization=0.01,
        random_state=43,
    )
    low_model = HistGradientBoostingRegressor(
        max_iter=120,
        learning_rate=0.05,
        max_leaf_nodes=15,
        l2_regularization=0.01,
        random_state=44,
    )
    return_model.fit(x, y)
    high_model.fit(x, rows[high_target].astype(float))
    low_model.fit(x, rows[low_target].astype(float))

    return CandidateModel(
        model_key=f"{ticker.upper()}-hist-gradient-{horizon}d",
        model_kind="sklearn_hist_gradient",
        horizon=horizon,
        feature_columns=FEATURE_COLUMNS.copy(),
        metrics={**metrics, "horizon": horizon},
        artifact={
            "model_kind": "sklearn_hist_gradient",
            "horizon": horizon,
            "feature_columns": FEATURE_COLUMNS.copy(),
            "ticker": ticker.upper(),
            "return_model": return_model,
            "high_model": high_model,
            "low_model": low_model,
        },
    )


def _predict_baseline_from_features(rows: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    trend = rows["donchian_breakout_score"].astype(float) * 0.45 + rows["ema_trend_score"].astype(float) * 0.30
    mean_reversion = rows["rsi_reversal_score"].astype(float) * 0.25
    volume = rows["obv_slope_5"].astype(float) * np.minimum(rows["volume_surge_ratio"].astype(float) / 3.0, 1.0) * 0.20
    vwap = (rows["vwap_distance"].astype(float) * 4.0 + rows["vwap_cross_score"].astype(float) * 0.25) * 0.15
    opening_range = rows["opening_range_score"].astype(float) * 0.15
    raw_score = trend + mean_reversion + volume + vwap + opening_range
    predicted_return = np.clip(raw_score.to_numpy(dtype=float) * 0.012, -0.08, 0.08)
    atr = np.maximum(rows["atr_pct"].astype(float).to_numpy(), 0.003)
    high_return = np.maximum(np.abs(predicted_return) * 1.2, atr * 0.8)
    low_return = -np.maximum(np.abs(predicted_return) * 0.9, atr * 0.7)
    return predicted_return, high_return, low_return


def predict_from_artifact(
    artifact: dict[str, Any],
    latest_features: pd.DataFrame,
) -> tuple[float, float, float]:
    if latest_features.empty:
        return 0.0, 0.0, 0.0
    feature_columns = list(artifact.get("feature_columns") or FEATURE_COLUMNS)
    row = latest_features[feature_columns].tail(1).astype(float)
    kind = artifact.get("model_kind")
    if kind == "sklearn_hist_gradient":
        return_model = artifact["return_model"]
        high_model = artifact["high_model"]
        low_model = artifact["low_model"]
        return (
            float(return_model.predict(row)[0]),
            float(high_model.predict(row)[0]),
            float(low_model.predict(row)[0]),
        )
    pred_return, pred_high, pred_low = _predict_baseline_from_features(row)
    return float(pred_return[0]), float(pred_high[0]), float(pred_low[0])


def save_artifact(path: Path, artifact: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as fh:
        pickle.dump(artifact, fh)


def load_artifact(path: str | Path) -> dict[str, Any]:
    with Path(path).open("rb") as fh:
        loaded = pickle.load(fh)
    if not isinstance(loaded, dict):
        raise ValueError("invalid model artifact")
    return loaded


def artifact_path_for(ticker: str, model_key: str) -> Path:
    from app.market_structure.parsers import symbol

    if not model_key or Path(model_key).name != model_key or "\\" in model_key:
        raise ValueError("Invalid model artifact name")
    root = Path(get_settings().training_artifact_path).resolve()
    path = (root / symbol(ticker) / f"{model_key}.pkl").resolve()
    if not path.is_relative_to(root):
        raise ValueError("Invalid model artifact directory")
    return path
