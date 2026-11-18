"""Dev-only options backfill route and cache timestamp normalization."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest


def _app():
    from app.main import app

    return app


async def _post(path: str, json: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.post(path, json=json)


@pytest.mark.asyncio
async def test_backfill_run_normalizes_request_and_returns_totals(monkeypatch) -> None:
    from app.cli import backfill as backfill_module

    equity_calls: list[tuple[str, int]] = []
    option_calls: list[str] = []

    async def _fake_equity(ticker: str, years: int) -> tuple[int, str | None]:
        equity_calls.append((ticker, years))
        return years, None

    async def _fake_options(ticker: str) -> tuple[int, str | None]:
        option_calls.append(ticker)
        return 10, None

    monkeypatch.setattr(backfill_module, "_backfill_equity", _fake_equity)
    monkeypatch.setattr(backfill_module, "_backfill_options_today", _fake_options)

    resp = await _post(
        "/api/options/backfill/run",
        {"tickers": [" aapl ", "msft"], "years": 2, "options": True},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["tickers_run"] == 2
    assert body["equity_rows_total"] == 4
    assert body["options_rows_total"] == 20
    assert equity_calls == [("AAPL", 2), ("MSFT", 2)]
    assert option_calls == ["AAPL", "MSFT"]


@pytest.mark.asyncio
async def test_backfill_run_returns_clear_400_for_invalid_body() -> None:
    resp = await _post(
        "/api/options/backfill/run",
        {"tickers": ["   "], "years": 0, "options": "yes"},
    )

    assert resp.status_code == 400
    fields = {err["field"] for err in resp.json()["detail"]}
    assert {"tickers", "years", "options"}.issubset(fields)


@pytest.mark.asyncio
async def test_backfill_run_404_in_prod_before_body_validation(monkeypatch) -> None:
    monkeypatch.setenv("DEBUG", "false")
    from app import config as cfg

    cfg.get_settings.cache_clear()

    resp = await _post("/api/options/backfill/run", {"tickers": [], "years": 0})

    assert resp.status_code == 404


def test_backfill_timestamp_normalization_preserves_utc_instant() -> None:
    from app.cli.backfill import _normalize_timestamp_for_cache

    eastern = timezone(timedelta(hours=-4))
    aware = datetime(2026, 4, 17, 9, 30, tzinfo=eastern)

    normalized = _normalize_timestamp_for_cache(aware)

    assert normalized == datetime(2026, 4, 17, 13, 30)
    assert normalized.tzinfo is None
