from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.cli.backfill import _backfill_equity
from app.common.time import utc_now
from app.data.history_cache import read_equity_ohlcv
from app.database import SessionLocal
from app.models.db import Signal, TrainedModel, TrainingRun
from app.models.schemas import ProviderStatusRead, StockForecastResponse, TrainingRunRead
from app.training.forecast import build_stock_forecast
from app.training.polygon import (
    PolygonEntitlementError,
    PolygonOptionsHistoryProvider,
    parse_agg_bar,
    persist_contract_references,
    persist_option_bars,
    polygon_status,
)
from app.training.trainer import artifact_path_for, save_artifact, train_models


def create_training_run(db: Session, *, ticker: str, years: int, provider: str) -> TrainingRun:
    now = utc_now()
    run = TrainingRun(
        ticker=ticker.strip().upper(),
        status="queued",
        years=years,
        provider=provider,
        missing_data_json={"items": []},
        metrics_json={},
        created_at=now,
        updated_at=now,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


async def execute_training_run(
    run_id: int,
    *,
    include_options: bool,
    publish: bool,
) -> None:
    with SessionLocal() as db:
        run = db.query(TrainingRun).filter(TrainingRun.id == run_id).one_or_none()
        if run is None:
            return
        _mark_run(db, run, "running", started=True)
        try:
            await _execute_training_run(db, run, include_options=include_options, publish=publish)
        except Exception as exc:
            run.status = "failed"
            run.error_message = f"{type(exc).__name__}: {str(exc)[:420]}"
            run.finished_at = utc_now()
            run.updated_at = utc_now()
            db.add(run)
            db.commit()


async def _execute_training_run(
    db: Session,
    run: TrainingRun,
    *,
    include_options: bool,
    publish: bool,
) -> None:
    ticker = run.ticker.upper()
    missing_data: list[str] = []
    provider_status = polygon_status()

    equity_rows, equity_error = await _backfill_equity(ticker, run.years)
    if equity_error:
        missing_data.append(f"equity_backfill:{equity_error}")

    if include_options:
        option_rows, option_missing, provider_status = await _backfill_options_history(db, ticker, run.years)
        missing_data.extend(option_missing)
        if option_rows <= 0:
            missing_data.append("insufficient_historical_options_data")

    equity_history = _read_training_equity(db, ticker, run.years)
    selection = train_models(ticker, equity_history)
    missing_data.extend(selection.missing_data)
    metrics: dict[str, Any] = {
        "equity_rows_inserted": equity_rows,
        "equity_rows_available": int(len(equity_history)),
        "provider_status": provider_status.to_dict(),
        "candidates": [
            {
                "model_key": c.model_key,
                "model_kind": c.model_kind,
                "horizon": c.horizon,
                "metrics": c.metrics,
            }
            for c in selection.candidates
        ],
    }

    if selection.selected is None:
        run.status = "blocked"
        run.finished_at = utc_now()
        run.updated_at = utc_now()
        run.missing_data_json = {"items": sorted(set(missing_data))}
        run.metrics_json = metrics
        db.add(run)
        db.commit()
        return

    selected = selection.selected
    model_key = f"{selected.model_key}-run-{run.id}"
    artifact_path = artifact_path_for(ticker, model_key)
    save_artifact(artifact_path, selected.artifact)

    (
        db.query(TrainedModel)
        .filter(TrainedModel.ticker == ticker, TrainedModel.selected.is_(True))
        .update({"selected": False})
    )
    model = TrainedModel(
        ticker=ticker,
        run_id=run.id,
        model_key=model_key,
        model_kind=selected.model_kind,
        artifact_path=str(artifact_path),
        feature_columns_json={"columns": selected.feature_columns},
        metrics_json=selected.metrics,
        metadata_json={
            "missing_data": sorted(set(missing_data)),
            "provider_status": provider_status.to_dict(),
        },
        selected=True,
        created_at=utc_now(),
    )
    db.add(model)
    db.commit()
    db.refresh(model)

    metrics["selected_model"] = {
        "id": model.id,
        "model_key": model.model_key,
        "model_kind": model.model_kind,
        "horizon": selected.horizon,
        "metrics": selected.metrics,
    }
    run.status = "completed"
    run.selected_model_id = model.id
    run.finished_at = utc_now()
    run.updated_at = utc_now()
    run.missing_data_json = {"items": sorted(set(missing_data))}
    run.metrics_json = metrics
    db.add(run)
    db.commit()

    if publish:
        forecast = await build_stock_forecast(db, ticker)
        _publish_signal_if_setup_passes(db, forecast, model.id)


def get_training_run_read(db: Session, run_id: int) -> TrainingRunRead | None:
    run = db.query(TrainingRun).filter(TrainingRun.id == run_id).one_or_none()
    if run is None:
        return None
    return training_run_to_read(run)


def training_run_to_read(run: TrainingRun) -> TrainingRunRead:
    provider_status_raw = {}
    if isinstance(run.metrics_json, dict):
        provider_status_raw = run.metrics_json.get("provider_status") or {}
    provider_status = ProviderStatusRead(**provider_status_raw) if provider_status_raw else None
    missing_raw = run.missing_data_json.get("items", []) if isinstance(run.missing_data_json, dict) else []
    missing = [str(item) for item in missing_raw] if isinstance(missing_raw, list) else []
    return TrainingRunRead(
        id=run.id,
        ticker=run.ticker,
        status=run.status,  # type: ignore[arg-type]
        years=run.years,
        provider=run.provider,
        started_at=run.started_at,
        finished_at=run.finished_at,
        missing_data=missing,
        metrics=run.metrics_json or {},
        selected_model_id=run.selected_model_id,
        error_message=run.error_message,
        provider_status=provider_status,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


async def _backfill_options_history(
    db: Session,
    ticker: str,
    years: int,
) -> tuple[int, list[str], Any]:
    status = polygon_status()
    if not status.options_history_available:
        return 0, status.messages.copy(), status

    provider = PolygonOptionsHistoryProvider()
    end = utc_now()
    start = end - timedelta(days=365 * years)
    expiration_lte = (end + timedelta(days=365)).date().isoformat()
    try:
        contracts = await provider.fetch_contracts(
            ticker,
            expiration_gte=start.date().isoformat(),
            expiration_lte=expiration_lte,
        )
    except PolygonEntitlementError as exc:
        status.entitlement_status = "error"
        status.options_history_available = False
        status.messages.append(f"polygon_entitlement:{str(exc)[:160]}")
        return 0, status.messages.copy(), status

    references = persist_contract_references(db, ticker, contracts)
    selected = _select_contracts_for_backfill(contracts, _latest_close(db, ticker), limit=24)
    rows_to_persist: list[dict[str, Any]] = []
    for raw in selected:
        contract_symbol = str(raw.get("ticker") or raw.get("symbol") or "")
        if not contract_symbol:
            continue
        try:
            bars = await provider.fetch_option_bars(
                contract_symbol,
                start=start.date().isoformat(),
                end=end.date().isoformat(),
            )
            snapshot = await provider.fetch_snapshot(ticker, contract_symbol)
        except PolygonEntitlementError as exc:
            status.entitlement_status = "error"
            status.messages.append(f"polygon_entitlement:{str(exc)[:160]}")
            break
        for bar in bars:
            rows_to_persist.append(
                parse_agg_bar(
                    bar,
                    ticker=ticker,
                    contract_symbol=contract_symbol,
                    snapshot=snapshot,
                )
            )
    inserted = persist_option_bars(db, rows_to_persist)
    if inserted > 0:
        status.entitlement_status = "available"
        status.messages.append(f"contract_references:{references}")
        status.messages.append(f"option_bars:{inserted}")
    return inserted, [], status


def _select_contracts_for_backfill(
    contracts: list[dict[str, Any]],
    spot_price: float | None,
    *,
    limit: int,
) -> list[dict[str, Any]]:
    if not contracts:
        return []
    today = utc_now().date()

    def score(raw: dict[str, Any]) -> tuple[float, int]:
        strike = _float_or_none(raw.get("strike_price")) or 0.0
        distance = abs((strike / spot_price) - 1.0) if spot_price and strike else 9.0
        expiration = _parse_date(str(raw.get("expiration_date") or ""))
        days = abs((expiration.date() - today).days - 45) if expiration else 999
        return distance, days

    active = [raw for raw in contracts if bool(raw.get("active", True))]
    return sorted(active, key=score)[:limit]


def _read_training_equity(db: Session, ticker: str, years: int):
    end = utc_now()
    start = end - timedelta(days=365 * years + 14)
    result = read_equity_ohlcv(db, ticker, start, end, timeframe="1d")
    return result.df


def _latest_close(db: Session, ticker: str) -> float | None:
    result = read_equity_ohlcv(
        db,
        ticker,
        utc_now() - timedelta(days=30),
        utc_now(),
        timeframe="1d",
    )
    if result.df.empty:
        return None
    return float(result.df.iloc[-1]["close"])


def _float_or_none(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_date(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _mark_run(db: Session, run: TrainingRun, status: str, *, started: bool = False) -> None:
    run.status = status
    run.updated_at = utc_now()
    if started:
        run.started_at = utc_now()
    db.add(run)
    db.commit()


def _publish_signal_if_setup_passes(
    db: Session,
    forecast: StockForecastResponse,
    model_id: int,
) -> None:
    setup = forecast.trade_setup
    if setup is None:
        return
    if setup.reward_risk < 1.2 or setup.confidence < 0.55:
        return
    existing = (
        db.query(Signal)
        .filter(Signal.ticker == forecast.ticker, Signal.strategy_name == "forecast_model")
        .order_by(desc(Signal.created_at))
        .limit(20)
        .all()
    )
    for row in existing:
        metadata = row.metadata_json or {}
        if metadata.get("forecast_model_id") == model_id:
            return
    db.add(
        Signal(
            ticker=forecast.ticker,
            strategy_name="forecast_model",
            direction=setup.direction,
            confidence=setup.confidence,
            entry_price=setup.entry_price,
            target_price=setup.target_price,
            stop_loss=setup.stop_loss,
            timeframe="SHORT_TERM",
            metadata_json={
                "forecast_model_id": model_id,
                "reward_risk": setup.reward_risk,
                "position_sizing": setup.position_size_note,
            },
            created_at=utc_now(),
        )
    )
    db.commit()
