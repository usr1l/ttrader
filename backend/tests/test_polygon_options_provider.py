from __future__ import annotations

from datetime import datetime

import httpx
import pytest

from app import database
from app.models.db import OptionContractReference, OptionsOHLCV
from app.training.polygon import (
    PolygonOptionsHistoryProvider,
    parse_agg_bar,
    parse_contract_reference,
    parse_snapshot_fields,
    persist_contract_references,
    persist_option_bars,
)


def test_parse_polygon_contract_reference() -> None:
    raw = {
        "ticker": "O:AAPL260116C00190000",
        "expiration_date": "2026-01-16",
        "strike_price": 190,
        "contract_type": "call",
        "shares_per_contract": 100,
        "active": True,
    }

    parsed = parse_contract_reference(raw, "aapl")

    assert parsed["ticker"] == "AAPL"
    assert parsed["contract_symbol"] == "O:AAPL260116C00190000"
    assert parsed["expiration"] == "2026-01-16"
    assert parsed["strike"] == 190.0
    assert parsed["side"] == "call"


def test_parse_polygon_bar_with_snapshot_fields() -> None:
    bar = {"t": 1_777_660_800_000, "o": 1.1, "h": 1.4, "l": 1.0, "c": 1.3, "v": 250, "vw": 1.22, "n": 12}
    snapshot = {
        "open_interest": 1200,
        "implied_volatility": 0.42,
        "greeks": {"delta": 0.52, "gamma": 0.02, "theta": -0.01, "vega": 0.08},
    }

    parsed = parse_agg_bar(bar, ticker="AAPL", contract_symbol="O:AAPL260116C00190000", snapshot=snapshot)

    assert parsed["ticker"] == "AAPL"
    assert parsed["timestamp"] == datetime(2026, 5, 1, 18, 40)
    assert parsed["open"] == 1.1
    assert all(parsed[field] is None for field in ("open_interest", "iv", "delta", "gamma", "theta", "vega"))
    assert parsed["raw_json"]["undated_snapshot"] == snapshot


@pytest.mark.parametrize("field", ["t", "o", "h", "l", "c", "v"])
def test_missing_aggregate_fields_fail_closed(field):
    bar = dict(t=1000, o=1, h=1, l=1, c=1, v=0)
    assert parse_agg_bar(bar, ticker="ABC", contract_symbol="O:ABC")["volume"] == 0
    del bar[field]
    with pytest.raises(ValueError, match="incomplete Polygon aggregate"):
        parse_agg_bar(bar, ticker="ABC", contract_symbol="O:ABC")


@pytest.mark.asyncio
async def test_pagination_preserves_cursor_and_restricts_credentials(monkeypatch):
    from app.training import polygon

    requests = []
    def handler(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(200, json={"results": [{"ticker": "A"}],
                "next_url": "https://api.polygon.io/next?cursor=a%2Bb&apiKey=fixture"})
        return httpx.Response(200, json={"results": [{"ticker": "B"}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        monkeypatch.setattr(polygon, "get_http_client", lambda: client)
        provider = PolygonOptionsHistoryProvider("fixture")
        rows = await provider.fetch_contracts("ABC", expiration_gte="2025-01-01",
                                             expiration_lte="2026-01-01", include_expired=False)
        assert [r["ticker"] for r in rows] == ["A", "B"]
        assert requests[1].url.params["cursor"] == "a+b"
        assert all("apiKey" not in r.url.params and r.headers["authorization"] == "Bearer fixture" for r in requests)
        with pytest.raises(ValueError, match="origin"):
            await provider._get("https://other.example/next")
        assert len(requests) == 2


def test_parse_snapshot_fields_tolerates_missing_values() -> None:
    fields = parse_snapshot_fields({"greeks": {"delta": "bad"}})

    assert fields["open_interest"] is None
    assert fields["iv"] is None
    assert fields["delta"] is None


def test_persist_polygon_reference_and_ohlcv_rows() -> None:
    contract = {
        "ticker": "O:MSFT260116P00400000",
        "expiration_date": "2026-01-16",
        "strike_price": 400,
        "contract_type": "put",
    }
    row = parse_agg_bar(
        {"t": 1_777_660_800_000, "o": 2.0, "h": 2.4, "l": 1.8, "c": 2.2, "v": 100},
        ticker="MSFT",
        contract_symbol="O:MSFT260116P00400000",
    )

    with database.SessionLocal() as db:
        assert persist_contract_references(db, "MSFT", [contract]) == 1
        assert persist_option_bars(db, [row]) == 1
        assert persist_option_bars(db, [row]) == 0
        assert db.query(OptionContractReference).count() == 1
        assert db.query(OptionsOHLCV).count() == 1


def test_migration_preserves_raw_bars_and_cleans_legacy_training_errors(tmp_path, monkeypatch):
    import json
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from app.config import get_settings

    url = f"sqlite:///{tmp_path / 'previous.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "migrations"))
    command.upgrade(config, "0118e9150de4")
    engine = create_engine(url)
    raw = {"bar": {"c": 7}, "snapshot": {"open_interest": 999}}
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO options_ohlcv
            (ticker,contract_symbol,timestamp,timeframe,open,high,low,close,volume,open_interest,raw_json)
            VALUES ('ABC','ABC1','2024-01-01','1d',7,7,7,7,1,999,:raw)"""), {"raw": json.dumps(raw)})
        conn.execute(text("""INSERT INTO training_runs
            (ticker,status,years,provider,missing_data_json,metrics_json,error_message,created_at,updated_at)
            VALUES ('ABC','failed',1,'polygon','{}',:metrics,:error,'2024-01-01','2024-01-01')"""),
            {"metrics": json.dumps({"message": "https://api.polygon.io/?apiKey=fixture&limit=4"}),
             "error": "GET https://api.polygon.io/?apiKey=fixture"})
    command.upgrade(config, "0119a0010001")
    with engine.connect() as conn:
        close, oi, raw_json = conn.execute(text("SELECT close,open_interest,raw_json FROM options_ohlcv")).one()
        assert close == 7 and oi is None and json.loads(raw_json) == raw
        error, metrics = conn.execute(text("SELECT error_message,metrics_json FROM training_runs")).one()
        assert error.endswith("apiKey=[redacted]")
        assert json.loads(metrics)["message"].endswith("apiKey=[redacted]&limit=4")
    engine.dispose()
