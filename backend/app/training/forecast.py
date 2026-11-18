from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.data.factory import get_data_provider
from app.data.history_cache import read_equity_ohlcv
from app.models.db import TrainedModel, TrainingRun
from app.models.schemas import (
    ForecastFactor,
    ForecastLine,
    ForecastModelStatus,
    ForecastTradeSetup,
    StockForecastResponse,
)
from app.training.features import build_feature_frame, latest_factor_contributions
from app.training.trainer import load_artifact, predict_from_artifact


async def build_stock_forecast(db: Session, ticker: str) -> StockForecastResponse:
    symbol = ticker.upper()
    model = (
        db.query(TrainedModel)
        .filter(TrainedModel.ticker == symbol, TrainedModel.selected.is_(True))
        .order_by(TrainedModel.created_at.desc())
        .first()
    )
    history = await _load_forecast_history(db, symbol)
    feature_frame = build_feature_frame(history)
    factors = [ForecastFactor(**item) for item in latest_factor_contributions(feature_frame)]
    if model is None:
        return StockForecastResponse(
            ticker=symbol,
            as_of=utc_now(),
            model_status=ForecastModelStatus(
                status="no_model",
                ticker=symbol,
                message="Train the opened ticker before publishing forecast lines.",
            ),
            factors=factors,
        )

    training_run = (
        db.query(TrainingRun)
        .filter(TrainingRun.id == model.run_id)
        .one_or_none()
        if model.run_id
        else None
    )
    missing_data = _missing_data_from_run(training_run)
    if feature_frame.empty:
        return StockForecastResponse(
            ticker=symbol,
            as_of=utc_now(),
            model_status=ForecastModelStatus(
                status="blocked",
                model_id=model.id,
                ticker=symbol,
                trained_at=model.created_at,
                provider=training_run.provider if training_run else None,
                metrics=model.metrics_json or {},
                missing_data=[*missing_data, "no_equity_history"],
                message="Forecast is blocked because no equity history is available.",
            ),
            factors=[],
        )

    artifact_path = Path(model.artifact_path)
    if not artifact_path.exists():
        return StockForecastResponse(
            ticker=symbol,
            as_of=utc_now(),
            model_status=ForecastModelStatus(
                status="error",
                model_id=model.id,
                ticker=symbol,
                trained_at=model.created_at,
                provider=training_run.provider if training_run else None,
                metrics=model.metrics_json or {},
                missing_data=missing_data,
                message="Model artifact is missing from local history storage.",
            ),
            factors=factors,
        )

    artifact = load_artifact(artifact_path)
    predicted_return, predicted_high, predicted_low = predict_from_artifact(artifact, feature_frame)
    latest = feature_frame.iloc[-1]
    current_price = float(latest["close"])
    atr_pct = max(float(latest.get("atr_pct", 0.0)), 0.003)
    expected_close = current_price * (1.0 + predicted_return)
    expected_high = current_price * (1.0 + max(predicted_high, abs(predicted_return), atr_pct * 0.5))
    expected_low = current_price * (1.0 + min(predicted_low, -atr_pct * 0.5))
    direction = _direction_from_prediction(predicted_return, atr_pct)
    trade_setup = _trade_setup(
        direction=direction,
        current_price=current_price,
        expected_close=expected_close,
        expected_high=expected_high,
        expected_low=expected_low,
        atr_pct=atr_pct,
        metrics=model.metrics_json or {},
    )
    lines = _forecast_lines(
        expected_close=expected_close,
        expected_high=expected_high,
        expected_low=expected_low,
        trade_setup=trade_setup,
    )
    status = "ready" if trade_setup is not None else "stale"
    message = "Forecast is an estimate from out-of-sample selected model output."
    if trade_setup is None:
        message = "Model is ready, but current output does not pass a directional threshold."
    return StockForecastResponse(
        ticker=symbol,
        as_of=utc_now(),
        model_status=ForecastModelStatus(
            status=status,
            model_id=model.id,
            ticker=symbol,
            trained_at=model.created_at,
            provider=training_run.provider if training_run else None,
            metrics=model.metrics_json or {},
            missing_data=missing_data,
            message=message,
        ),
        lines=lines,
        trade_setup=trade_setup,
        factors=factors,
    )


async def _load_forecast_history(db: Session, ticker: str) -> pd.DataFrame:
    end = utc_now()
    start = end - timedelta(days=365 * 3)
    result = read_equity_ohlcv(db, ticker, start, end, timeframe="1d")
    if len(result.df) >= 80:
        return result.df
    provider = get_data_provider()
    fetched = await provider.get_history(ticker=ticker, period="1y", interval="1d")
    return fetched if fetched is not None and not fetched.empty else result.df


def _missing_data_from_run(run: TrainingRun | None) -> list[str]:
    if run is None or not isinstance(run.missing_data_json, dict):
        return []
    raw = run.missing_data_json.get("items", [])
    return [str(item) for item in raw] if isinstance(raw, list) else []


def _direction_from_prediction(predicted_return: float, atr_pct: float) -> str:
    threshold = max(0.0025, atr_pct * 0.15)
    if predicted_return >= threshold:
        return "LONG"
    if predicted_return <= -threshold:
        return "SHORT"
    return "NEUTRAL"


def _trade_setup(
    *,
    direction: str,
    current_price: float,
    expected_close: float,
    expected_high: float,
    expected_low: float,
    atr_pct: float,
    metrics: dict[str, Any],
) -> ForecastTradeSetup | None:
    if direction == "NEUTRAL":
        return None
    atr_value = current_price * atr_pct
    if direction == "LONG":
        entry = current_price
        buy_low = min(current_price, current_price - atr_value * 0.25)
        buy_high = current_price + atr_value * 0.20
        target = max(expected_high, current_price + atr_value)
        stop = min(expected_low, current_price - atr_value * 1.15)
    else:
        entry = current_price
        buy_low = current_price - atr_value * 0.20
        buy_high = max(current_price, current_price + atr_value * 0.25)
        target = min(expected_low, current_price - atr_value)
        stop = max(expected_high, current_price + atr_value * 1.15)
    risk = abs(entry - stop)
    reward = abs(target - entry)
    reward_risk = reward / risk if risk > 0 else 0.0
    confidence = _confidence_from_metrics(metrics, reward_risk)
    if reward_risk < 1.05:
        return None
    return ForecastTradeSetup(
        direction=direction,  # type: ignore[arg-type]
        entry_price=entry,
        buy_zone_low=min(buy_low, buy_high),
        buy_zone_high=max(buy_low, buy_high),
        target_price=target,
        stop_loss=stop,
        exit_price=expected_close,
        reward_risk=float(reward_risk),
        confidence=confidence,
        position_size_note="Use position sizing from account risk and stop distance.",
    )


def _confidence_from_metrics(metrics: dict[str, Any], reward_risk: float) -> float:
    win_rate = float(metrics.get("win_rate", 0.0) or 0.0)
    profit_factor = float(metrics.get("profit_factor", 0.0) or 0.0)
    expectancy = float(metrics.get("expectancy", 0.0) or 0.0)
    raw = 0.42 + win_rate * 0.25 + min(profit_factor, 3.0) * 0.06 + min(reward_risk, 4.0) * 0.04
    raw += max(-0.08, min(0.12, expectancy * 2.0))
    return max(0.0, min(1.0, raw))


def _forecast_lines(
    *,
    expected_close: float,
    expected_high: float,
    expected_low: float,
    trade_setup: ForecastTradeSetup | None,
) -> list[ForecastLine]:
    lines = [
        ForecastLine(
            key="expected_close",
            label="Expected close",
            price=expected_close,
            color="#2962ff",
            style="solid",
            description="Model estimate for the selected horizon close.",
        ),
        ForecastLine(
            key="expected_high",
            label="Expected high",
            price=expected_high,
            color="#787b86",
            style="dotted",
            description="Estimated upper range.",
        ),
        ForecastLine(
            key="expected_low",
            label="Expected low",
            price=expected_low,
            color="#787b86",
            style="dotted",
            description="Estimated lower range.",
        ),
    ]
    if trade_setup is None:
        return lines
    lines.extend(
        [
            ForecastLine(
                key="buy_zone_low",
                label="Buy zone low",
                price=trade_setup.buy_zone_low,
                color="#26a69a",
                style="dashed",
                description="Lower edge of entry zone.",
            ),
            ForecastLine(
                key="buy_zone_high",
                label="Buy zone high",
                price=trade_setup.buy_zone_high,
                color="#26a69a",
                style="dashed",
                description="Upper edge of entry zone.",
            ),
            ForecastLine(
                key="target",
                label="Target",
                price=trade_setup.target_price,
                color="#26a69a" if trade_setup.direction == "LONG" else "#ef5350",
                style="solid",
                description="Estimated target if reward-to-risk passes.",
            ),
            ForecastLine(
                key="stop",
                label="Stop",
                price=trade_setup.stop_loss,
                color="#ef5350",
                style="solid",
                description="Invalidation line based on forecast range and ATR.",
            ),
            ForecastLine(
                key="exit",
                label="Exit",
                price=trade_setup.exit_price,
                color="#ffb74d",
                style="dashed",
                description="Expected exit line.",
            ),
        ]
    )
    return lines
