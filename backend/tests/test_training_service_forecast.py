from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.common.time import utc_now


def test_training_run_read_shape() -> None:
    from app import database
    from app.models.db import TrainingRun
    from app.training.service import create_training_run, get_training_run_read

    with database.SessionLocal() as db:
        run = create_training_run(db, ticker=" aapl ", years=1, provider="polygon")
        row = db.query(TrainingRun).filter(TrainingRun.id == run.id).one()
        row.status = "completed"
        row.started_at = utc_now()
        row.finished_at = utc_now()
        row.updated_at = utc_now()
        row.metrics_json = {
            "provider_status": {
                "provider": "polygon",
                "configured": True,
                "options_history_available": True,
                "entitlement_status": "available",
                "messages": [],
            }
        }
        db.add(row)
        db.commit()

        read = get_training_run_read(db, run.id)

    assert read is not None
    assert read.ticker == "AAPL"
    assert read.status == "completed"
    assert read.provider_status is not None
    assert read.provider_status.provider == "polygon"


@pytest.mark.asyncio
async def test_forecast_returns_no_model_shape(monkeypatch, tmp_path) -> None:
    from app import database
    from app.models.db import PriceHistory
    from app.training.forecast import build_stock_forecast
    from app import config as cfg

    monkeypatch.setenv("HISTORY_DATA_DIR", str(tmp_path / "history"))
    cfg.get_settings.cache_clear()

    base = datetime(2026, 1, 1)
    with database.SessionLocal() as db:
        for i in range(100):
            price = 100.0 + i * 0.25
            db.add(
                PriceHistory(
                    ticker="MSFT",
                    timestamp=base + timedelta(days=i),
                    open=price - 0.5,
                    high=price + 1.0,
                    low=price - 1.0,
                    close=price,
                    volume=1_000_000,
                    timeframe="1d",
                )
            )
        db.commit()
        forecast = await build_stock_forecast(db, "MSFT")

    assert forecast.ticker == "MSFT"
    assert forecast.model_status.status == "no_model"
    assert len(forecast.factors) == 6
