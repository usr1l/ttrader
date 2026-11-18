"""Snapshot count provenance survives SQLite migrations and archive compaction."""
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app import config, database
from app.data import history_cache
from app.models.db import OptionsHistory, UnusualOption
from app.models.schemas import OptionContract, OptionsChain
from app.options import snapshotter
from app.options.history_store import IVBaseline
from app.options.unusual import detect


@pytest.mark.asyncio
async def test_contract_count_provenance_round_trip(monkeypatch, tmp_path):
    from app.main import app

    monkeypatch.setenv("HISTORY_DATA_DIR", str(tmp_path / "archive"))
    config.get_settings.cache_clear()
    day = datetime(2025, 1, 3, 18)
    chain = OptionsChain(
        ticker="TEST", expiration="2025-01-10",
        calls=[OptionContract(contract_symbol="ABSENT", strike=150, implied_volatility=0.8),
               OptionContract(contract_symbol="ZERO", strike=145, volume=0, open_interest=0)],
        puts=[OptionContract(contract_symbol="LARGE", strike=145, volume=2**53 + 1)],
    )
    rows = snapshotter._chain_to_rows(chain, 141.5, day)
    assert [(r["volume"], r["open_interest"]) for r in rows] == [(None, None), (0, 0), (2**53 + 1, None)]
    with database.SessionLocal() as db:
        assert snapshotter._persist_options_history(db, rows) == 3
        frame = pa.Table.from_pylist([{
            key: value for key, value in row.items() if key != "raw_json"
        } for row in rows]).to_pandas(types_mapper=pd.ArrowDtype)
        result = detect(frame, avg_volume_by_contract={"ABSENT": 100}, iv_baseline=IVBaseline(
            ticker="TEST", mean=0.3, std=0.02, days_observed=40, have_baseline=True))
        assert result.reasons_counts == {"iv_spike": 1}
        assert snapshotter._persist_unusual_hits(db, "TEST", day, result.flagged) == 1
        hit = db.query(UnusualOption).one()
        assert hit.volume is None and hit.open_interest is None
        db.add(UnusualOption(ticker="TEST", as_of=day, contract_symbol="LEGACY",
                             strike=145, expiration=chain.expiration, side="call",
                             volume=0, open_interest=42, legacy_counts=True, vol_oi_ratio=0.0))
        db.commit()

    path = history_cache._partition_path("options_chain", "TEST", 2025, 1)
    # A partition written before the migration carried neither count provenance
    # nor raw metadata. Do not assume those historical zeroes were reported.
    legacy = dict(rows[1], contract_symbol="LEGACY", open_interest=42)
    legacy.pop("raw_json")
    pq.write_table(pa.Table.from_pylist([legacy]), path)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        from app.api.routes import options
        monkeypatch.setattr(options, "utc_now", lambda: day + timedelta(days=1))
        hits = await client.get("/api/options/TEST/unusual")
        assert hits.status_code == 200
        by_contract = {r["contract_symbol"]: r for r in hits.json()}
        assert by_contract["ABSENT"]["volume_status"] == "missing"
        assert by_contract["LEGACY"]["volume_status"] == "legacy_ambiguous_zero"
        assert by_contract["LEGACY"]["volume"] is None and by_contract["LEGACY"]["vol_oi_ratio"] is None

        async def read_counts():
            response = await client.get("/api/options/TEST/history?start=2025-01-01&end=2025-02-01")
            assert response.status_code == 200
            return {r["contract_symbol"]: (r["volume"], r["volume_status"], r["open_interest"],
                                           r["open_interest_status"]) for r in response.json()["rows"]}
        expected = {"ABSENT": (None, "missing", None, "missing"),
                    "ZERO": (0, "reported", 0, "reported"),
                    "LARGE": (2**53 + 1, "reported", None, "missing"),
                    "LEGACY": (None, "legacy_ambiguous_zero", 42, "reported")}
        assert await read_counts() == expected
        with database.SessionLocal() as db:
            assert history_cache.compact_options_history(db, cutoff=day + timedelta(days=1)).rows_moved == 3
        assert await read_counts() == expected


def test_ambiguous_zeros_and_future_volume_excluded_from_detection():
    day = datetime(2025, 1, 3, 18)
    with database.SessionLocal() as db:
        for offset, volume, legacy in [(-4, 0, True), (-3, None, False), (-2, 0, False),
                                        (-1, 60, False), (0, 4000, False), (1, 10, False)]:
            db.add(OptionsHistory(ticker="TEST", contract_symbol="TESTC", expiration="2025-01-10",
                                  snapshot_date=day + timedelta(days=offset), side="call", strike=7,
                                  volume=volume, legacy_counts=legacy))
        db.commit()
        assert snapshotter._avg_volume_lookup(db, "TEST", day) == {"TESTC": 30.0}
    frame = pd.DataFrame([
        dict(ticker="TEST", contract_symbol="C", side="call", volume=1000, open_interest=10000,
             legacy_counts=False),
        dict(ticker="TEST", contract_symbol="P", side="put", volume=0, open_interest=100,
             legacy_counts=True),
    ])
    assert detect(frame).flagged.empty
    frame.loc[1, "legacy_counts"] = False
    assert detect(frame).reasons_counts == {"pc_skew": 2}


def test_upgrade_populated_legacy_options_preserves_provenance(monkeypatch, tmp_path):
    db_url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    config.get_settings.cache_clear()
    root = Path(__file__).resolve().parents[1]
    alembic = Config(str(root / "alembic.ini"))
    alembic.set_main_option("script_location", str(root / "migrations"))
    command.upgrade(alembic, "b72e4d0396a1")
    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO options_history
                (ticker, snapshot_date, contract_symbol, expiration, strike, side, volume, open_interest, raw_json)
            VALUES ('TEST','2024-02-01','C','2024-02-21',3,'call',0,12,'{}')
        """))
    command.upgrade(alembic, "c617a84d23e9")
    with engine.connect() as conn:
        result = conn.execute(text("SELECT volume, open_interest, legacy_counts FROM options_history")).one()
        assert tuple(result) == (0, 12, 1)
        for table in ("options_history", "unusual_options"):
            cols = {c["name"]: c for c in inspect(conn).get_columns(table)}
            assert cols["volume"]["nullable"] and cols["open_interest"]["nullable"]
    with engine.begin() as conn:
        conn.execute(text("UPDATE options_history SET legacy_counts = false"))
    with pytest.raises(ValueError, match="cannot preserve"):
        command.downgrade(alembic, "b72e4d0396a1")
    with engine.begin() as conn:
        conn.execute(text("UPDATE options_history SET legacy_counts = true"))
    command.downgrade(alembic, "b72e4d0396a1")
    with engine.connect() as conn:
        assert tuple(conn.execute(text("SELECT volume, open_interest FROM options_history")).one()) == (0, 12)
    engine.dispose()


@pytest.mark.asyncio
async def test_snapshot_retains_partial_expirations_and_skips_incomplete_aggregate(monkeypatch):
    from types import SimpleNamespace

    class PartialProvider:
        async def get_quote(self, ticker):
            return SimpleNamespace(price=20)

        async def get_option_expirations(self, ticker):
            return ["2025-01-10", "2025-01-17"]

        async def get_options_chain(self, ticker, expiration):
            if expiration == "2025-01-17":
                raise TimeoutError("fixture")
            return OptionsChain(ticker=ticker, expiration=expiration, calls=[
                OptionContract(contract_symbol="C", strike=19, volume=2**53 + 1, open_interest=20),
            ], puts=[OptionContract(contract_symbol="P", strike=19, volume=0)])

    monkeypatch.setattr(snapshotter, "get_data_provider", PartialProvider)
    with database.SessionLocal() as db:
        result = await snapshotter.run_nightly_snapshot(db, tickers=["TEST"])
        assert (result.contracts_written, result.flagged_inserted, result.errors) == (2, 1, 1)
        assert "2025-01-17" in result.per_ticker[0].error
        hit = db.query(UnusualOption).one()
        assert hit.unusual_reasons_json["reasons"] == ["sweep_vol_oi"]
        assert hit.volume == 2**53 + 1
        put = db.query(OptionsHistory).filter_by(contract_symbol="P").one()
        assert (put.volume, put.open_interest) == (0, None)
