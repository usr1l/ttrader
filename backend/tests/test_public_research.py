from __future__ import annotations

import io
import zipfile
from datetime import date
from decimal import Decimal

import httpx
import pandas as pd
import pytest
import respx
from sqlalchemy import func, select

from app import database
from app.config import get_settings
from app.market_structure.analysis import analyze_fail_events
from app.market_structure.parsers import (
    FINRA_INTEREST, FINRA_VOLUME, discover_fails_files, fails_period,
    number, parse_fails, parse_fails_file, parse_short_interest, parse_short_volume,
)
from app.market_structure.service import refresh
from app.market_structure.store import fails, ingest, record_error, short_activity
from app.models.market_structure import FailBalance, ResearchImport, ShortInterest
from app.models.research_schemas import FailPoint, RefreshRequest
from app.models.schemas import OptionContract, OptionsChain
from app.options.activity import summarize

FTD_HEADER = "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE\n"
VOLUME_HEADER = "Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n"


@pytest.fixture
def db(_isolated_db_and_settings, monkeypatch, tmp_path):
    monkeypatch.setenv("HISTORY_DATA_DIR", str(tmp_path / "history"))
    get_settings.cache_clear()
    with database.SessionLocal() as session:
        yield session


def _interest(shares: int = 100, **extra) -> list[dict]:
    return [{"symbolCode": "GME", "settlementDate": "2026-10-15",
             "currentShortPositionQuantity": shares, "previousShortPositionQuantity": 80,
             "averageDailyVolumeQuantity": 50, "daysToCoverQuantity": 2, **extra}]


def _zip(text: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("cnsfails202610a.txt", text)
    return out.getvalue()


def test_fails_exact_security_and_missing_price():
    text = FTD_HEADER + "20261001|36467W109|GME|123|GAMESTOP CORP|.\n" + "20261001|36467W117|GME.WS|5000|WARRANT|2\n"
    rows = parse_fails(_zip(text), "cnsfails202610a.zip", "GME")
    assert len(rows) == 1 and rows[0]["quantity"] == 123
    assert rows[0]["cusip"] == "36467W109" and rows[0]["reference_price"] is None


@pytest.mark.parametrize("row", [
    "20261101|36467W109|GME|123|GAMESTOP|24\n",
    "20261001|36467W109|GME|1.5|GAMESTOP|24\n",
    "20261001|36467W109|GME|-1|GAMESTOP|24\n",
    "20261001|BAD|GME|1|GAMESTOP|24\n",
])
def test_reject_invalid_fails(row):
    with pytest.raises(ValueError):
        parse_fails((FTD_HEADER + row).encode(), "cnsfails202610a.txt", "GME")


def test_reject_duplicate_or_corrupt_sec_files():
    row = "20261001|36467W109|GME|123|GAMESTOP|24\n"
    with pytest.raises(ValueError, match="Duplicate"):
        parse_fails((FTD_HEADER + row * 2).encode(), "cnsfails202610a.txt", "GME")
    with pytest.raises(ValueError, match="ZIP"):
        parse_fails(b"not a zip", "cnsfails202610a.zip", "GME")
    with pytest.raises(ValueError):
        fails_period("../../cnsfails202610a.zip")


def test_only_discover_real_sec_downloads_not_stale_page_title():
    html = '<h1>September 2026</h1><a href="/files/data/other/fails-deliver-data/cnsfails202610a.zip">New</a>'
    html += '<a href="https://example.org/cnsfails202611a.zip">Fake</a>'
    assert discover_fails_files(html, 1) == ["https://www.sec.gov/files/data/other/fails-deliver-data/cnsfails202610a.zip"]


def test_sec_midmonth_overlap_uses_actual_file_coverage():
    text = FTD_HEADER + "20260615|36467W109|GME|123|GAMESTOP|24\n20260630|000000001|OTHER|1|OTHER|1\n"
    rows, coverage = parse_fails_file(text.encode(), "cnsfails202606b.txt", "GME")
    assert rows[0]["settlement_date"] == date(2026, 6, 15)
    assert coverage == (date(2026, 6, 15), date(2026, 6, 30))


def test_finra_fractional_volume_and_denominator(db):
    text = VOLUME_HEADER + "20261001|GME|150.25|10|300.5|B,Q,N\n20261001|GME.WS|999|0|999|Q\n2\n"
    rows = parse_short_volume(text, "GME", date(2026, 10, 1))
    assert rows[0]["short_volume"] == Decimal("150.25")
    ingest(db, "GME", "short_volume", "https://source", text.encode(), rows, (date(2026, 10, 1),) * 2)
    result = short_activity(db, "GME")
    assert result.short_volume[0].short_ratio == 0.5
    assert result.short_volume[0].short_volume == 150.25


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-2", "."])
def test_nonfinite_missing_and_negative_quantities_rejected(bad):
    with pytest.raises(ValueError):
        number(bad)


def test_ingest_idempotent_revisions_and_failure_preserves_data(db):
    rows = parse_short_interest(_interest(), "GME")
    ingest(db, "GME", "short_interest", FINRA_INTEREST, b"original", rows)
    first_seen = db.scalar(select(ResearchImport)).first_seen_at
    ingest(db, "GME", "short_interest", FINRA_INTEREST, b"original", rows)
    assert db.scalar(select(func.count()).select_from(ResearchImport)) == 1
    assert db.scalar(select(ResearchImport)).first_seen_at == first_seen
    revised = parse_short_interest(_interest(120, revisionFlag="R"), "GME")
    ingest(db, "GME", "short_interest", FINRA_INTEREST, b"revised", revised)
    assert db.scalar(select(func.count()).select_from(ShortInterest)) == 1
    assert db.scalar(select(ShortInterest)).shares_short == 120
    record_error(db, "GME", "short_interest", FINRA_INTEREST, "HTTP 403")
    result = short_activity(db, "GME")
    assert result.short_interest[0].shares_short == 120
    assert result.sources[0].status == "error"
    assert result.sources[0].published_at is None
    assert db.scalar(select(func.count()).select_from(ResearchImport)) == 3


def test_sec_replacement_can_remove_rows_without_zero_imputation(db):
    raw = (FTD_HEADER + "20261001|36467W109|GME|123|GAMESTOP|24\n").encode()
    ingest(db, "GME", "fails", "manual:cnsfails202610a.txt", raw,
           parse_fails(raw, "cnsfails202610a.txt", "GME"), fails_period("cnsfails202610a.txt"), manual=True)
    assert fails(db, "GME").records[0].quantity == 123
    assert fails(db, "GME", "OTHER").records == []
    empty = FTD_HEADER.encode()
    ingest(db, "GME", "fails", "manual:cnsfails202610a.txt", empty, [], fails_period("cnsfails202610a.txt"), manual=True)
    assert fails(db, "GME").records == []
    assert db.scalar(select(func.count()).select_from(ResearchImport)) == 2


def test_no_cross_cusip_summing(db):
    raw = (FTD_HEADER + "20261001|36467W109|GME|100|GAMESTOP|24\n20261001|000000001|GME|900|OTHER SECURITY|24\n").encode()
    ingest(db, "GME", "fails", "manual:cnsfails202610a.txt", raw,
           parse_fails(raw, "cnsfails202610a.txt", "GME"), fails_period("cnsfails202610a.txt"))
    result = fails(db, "GME", "36467W109")
    assert result.records[0].quantity == 100 and len(result.cusips) == 2


@pytest.mark.asyncio
async def test_refresh_partial_failure_retains_successful_import(db):
    with respx.mock:
        respx.post(FINRA_INTEREST).mock(return_value=httpx.Response(200, json=_interest()))
        respx.get(url__startswith=FINRA_VOLUME).mock(return_value=httpx.Response(403))
        result = await refresh(db, "GME", RefreshRequest(datasets=["short_interest", "short_volume"], short_volume_days=1))
    assert [x["status"] for x in result.results] == ["ok", "error"]
    assert short_activity(db, "GME").short_interest[0].shares_short == 100


def _history(dates, closes):
    return pd.DataFrame({"Date": pd.to_datetime(dates), "Close": closes, "Open": closes, "High": closes, "Low": closes, "Volume": 100})


def test_event_offsets_roll_weekend_and_exclude_incomplete_horizons():
    dates = ["2026-10-01", "2026-10-02", "2026-10-05", "2026-10-06", "2026-10-07"]
    equity = _history(dates, [100, 100, 110, 121, 121])
    spy = _history(dates, [100] * 5)
    point = FailPoint(settlement_date=date(2026, 10, 1), cusip="36467W109", quantity=100, change=None, percentile=100, reference_price=None)
    calendar = analyze_fail_events("GME", [point], equity, spy, offset=2, horizon=1)
    sessions = analyze_fail_events("GME", [point], equity, spy, offset=3, counting="sessions", horizon=1)
    assert calendar.events[0].anchor_date == date(2026, 10, 5)
    assert calendar.events[0].ticker_return_pct == pytest.approx(10)
    assert sessions.events[0].anchor_date == date(2026, 10, 6)
    assert not analyze_fail_events("GME", [point], equity, spy, offset=4, counting="sessions", horizon=1).events
    assert "not a forecast" in calendar.notes[0]


def test_options_unknown_volume_stays_null_and_snapshot_not_live():
    chain = OptionsChain(ticker="GME", expiration="2026-11-06", calls=[OptionContract(contract_symbol="GME-C", strike=25)], puts=[])
    result = summarize(chain, "test")
    assert result.call_volume is None and result.put_volume is None
    assert result.contracts_with_volume == 0
    assert result.is_live is False and result.open_interest_date is None


@pytest.mark.asyncio
async def test_import_and_read_routes(db):
    from app.main import app

    transport = httpx.ASGITransport(app=app)
    raw = _zip(FTD_HEADER + "20261001|36467W109|GME|123|GAMESTOP|24\n")
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/research/gme/fails/import?filename=cnsfails202610a.zip", content=raw)
        assert response.status_code == 200, response.text
        assert response.json()["results"][0]["rows"] == 1
        result = (await client.get("/api/research/GME/fails")).json()
        assert result["records"][0]["quantity"] == 123
        assert result["sources"][0]["status"] == "imported"
        assert result["sources"][0]["published_at"] is None
        invalid = await client.post("/api/research/GME/fails/import?filename=cnsfails202610a.zip", content=b"broken")
        assert invalid.status_code == 422
        assert db.scalar(select(func.count()).select_from(FailBalance)) == 1
        empty = await client.get("/api/research/UNKNOWN/fails")
        assert empty.json()["records"] == []


def test_source_scoped_withdrawals_replay_and_returns_to_earlier_bytes(db, monkeypatch):
    from datetime import UTC, datetime
    from app.market_structure import revisions
    from app.market_structure.store import row_versions
    from app.models.market_structure import ResearchRelease

    day = date(2026, 10, 15)
    clock = datetime(2026, 11, 1, 12)
    monkeypatch.setattr(revisions, "utc_now", lambda: clock)
    def load(part, amounts):
        filename = f"cnsfails202610{part}.txt"
        raw = (FTD_HEADER + "".join(
            f"{d}|36467W109|GME|{quantity}|GAMESTOP|24\n" for d, quantity in amounts)).encode()
        parsed, coverage = parse_fails_file(raw, filename, "GME")
        return ingest(db, "GME", "fails", "manual:" + filename, raw, parsed, coverage, manual=True)

    first = [("20261014", 120), ("20261015", 80)]
    load("a", first)
    original_id = fails(db, "GME").records[-1].version_id
    load("a", first)
    assert db.scalar(select(func.count()).select_from(ResearchRelease)) == 1
    clock = clock.replace(hour=13)
    load("b", [("20261015", 100)])
    assert fails(db, "GME").records[-1].quantity == 100
    clock = clock.replace(hour=14)
    load("a", [("20261014", 120)])  # shrunk coverage, withdraws only A's 15th
    assert fails(db, "GME").records[-1].quantity == 100
    clock = clock.replace(hour=15)
    load("b", [])
    assert [x.quantity for x in fails(db, "GME").records] == [120]
    clock = clock.replace(hour=16)
    load("a", first)
    record_error(db, "GME", "fails", "manual:cnsfails202610a.txt", "unavailable")
    assert [x.quantity for x in fails(db, "GME").records] == [120, 80]

    view = fails(db, "GME", cutoff=clock.replace(hour=12, tzinfo=UTC))
    assert [x.percentile for x in view.records] == [None, 0]
    assert [x.baseline_count for x in view.records] == [0, 1]
    assert view.records[-1].version_id == original_id
    assert all(s.retrieved_at.hour == 12 and s.error is None for s in view.sources)
    assert not fails(db, "GME", cutoff=clock.replace(hour=11, tzinfo=UTC)).records
    assert len(fails(db, "GME", cutoff=clock.replace(hour=15, tzinfo=UTC)).records) == 1
    history = row_versions(db, "GME", "fails", day, "36467W109", None)
    assert [x.status for x in history] == ["reported", "reported", "withdrawn", "withdrawn", "reported"]
    assert history[-1].checksum == history[0].checksum and history[-1].version_id != original_id
    assert history[0].values["quantity"] == 80 and history[2].values is None


def test_overlapping_source_falls_back_to_surviving_assertion(db):
    day = date(2026, 10, 15)
    first = dict(ticker="GME", settlement_date=day, cusip="36467W109", description="GME",
                 quantity=7, reference_price=None)
    ingest(db, "GME", "fails", "sourceA", b"A", [first])
    ingest(db, "GME", "fails", "sourceB", b"B", [dict(first, quantity=9)])
    ingest(db, "GME", "fails", "sourceB", b"replacement B", [], (day, day))
    assert db.scalar(select(FailBalance)).quantity == 7
    assert fails(db, "GME").records[0].quantity == 7


@pytest.mark.asyncio
async def test_official_absence_has_exact_day_identity_and_raw_provenance(db):
    from datetime import datetime
    from pathlib import Path
    from app.market_structure.parsers import SEC_INDEX
    from app.market_structure.store import balance_evidence

    filename = "cnsfails202610a.zip"
    url = f"https://www.sec.gov/files/data/other/fails-deliver-data/{filename}"
    link = f'<a href="{url}">download</a>'
    day = date(2026, 10, 1)
    other = "20261001|000000001|OTHER|1|OTHER|1\n"
    url_args = ("GME", day, "36467W109", None)
    request = RefreshRequest(datasets=["fails"], fails_months=1)
    def verified(text):
        entries = text.splitlines()[1:]
        trailer = (f"Trailer record count {len(entries)}\n"
                   f"Trailer total quantity of shares {sum(int(x.split('|')[3]) for x in entries)}\n")
        return _zip(text + trailer)
    async def refresh_zip(content):
        # Permit an immediate refresh for this fixture.
        from sqlalchemy import update
        db.execute(update(ResearchImport).values(retrieved_at=datetime(2020, 1, 1)))
        db.commit()
        with respx.mock:
            respx.get(SEC_INDEX).mock(return_value=httpx.Response(200, text=link))
            respx.get(url).mock(return_value=content)
            return (await refresh(db, "GME", request)).results[0]
    assert balance_evidence(db, *url_args).status == "unknown"
    assert (await refresh_zip(httpx.Response(200, content=verified(FTD_HEADER + other +
        "20261001|36467W109|GME|0|GAMESTOP|24\n"))))["status"] == "ok"
    confirmed = balance_evidence(db, *url_args)
    assert confirmed.status == "reported" and confirmed.quantity == 0
    await refresh_zip(httpx.Response(403))
    assert balance_evidence(db, *url_args).version_id == confirmed.version_id
    malformed = _zip(FTD_HEADER + "20261001|missing fields\n")
    assert (await refresh_zip(httpx.Response(200, content=malformed)))["status"] == "error"
    assert balance_evidence(db, *url_args).status == "reported"
    await refresh_zip(httpx.Response(200, content=verified(FTD_HEADER + other)))
    inferred = balance_evidence(db, *url_args)
    assert inferred.status == "inferred_zero" and inferred.quantity == 0
    assert inferred.version_id is None and inferred.identity_version_id == confirmed.version_id
    assert inferred.checksum and inferred.source_url == url
    assert db.scalar(select(func.count()).select_from(FailBalance)) == 0
    assert balance_evidence(db, "GME", date(2026, 10, 2), "36467W109", None).status == "unknown"
    assert balance_evidence(db, "GME", day, "000000002", None).status == "unknown"
    await refresh_zip(httpx.Response(200, content=verified(FTD_HEADER + other +
        "20261001|36467W109|NEW|12|NOW ANOTHER SYMBOL|24\n")))
    assert balance_evidence(db, *url_args).status == "unknown"
    await refresh_zip(httpx.Response(200, content=verified(FTD_HEADER + other)))
    item = db.scalar(select(ResearchImport).where(ResearchImport.checksum == balance_evidence(db, *url_args).checksum))
    Path(item.archive_path).write_bytes(b"corrupt fixture")
    assert balance_evidence(db, *url_args).status == "unknown"


@pytest.mark.asyncio
async def test_cutoff_and_revision_routes_do_not_leak_later_failures_or_values(db, monkeypatch):
    from datetime import datetime
    from app.main import app
    from app.market_structure import revisions
    clock = datetime(2026, 11, 1, 12)
    monkeypatch.setattr(revisions, "utc_now", lambda: clock)
    ingest(db, "GME", "short_interest", FINRA_INTEREST, b"first", parse_short_interest(_interest(), "GME"))
    clock = clock.replace(hour=20)
    ingest(db, "GME", "short_interest", FINRA_INTEREST, b"correction", parse_short_interest(_interest(300), "GME"))
    record_error(db, "GME", "short_interest", FINRA_INTEREST, "failed after correction")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        route = "/api/research/GME/short-activity"
        midday = {"public_by": "2026-11-01T07:00:00-05:00"}
        assert (await client.get(route, params={"public_by": "2026-11-01"})).status_code == 422
        response = (await client.get(route, params=midday)).json()
        assert response["short_interest"][0]["shares_short"] == 100
        assert response["sources"][0]["status"] == "ok"
        latest = (await client.get(route)).json()
        assert latest["short_interest"][0]["shares_short"] == 300
        assert latest["sources"][0]["status"] == "error"
        result = await client.get("/api/research/GME/versions", params={
            **midday, "dataset": "short_interest", "measurement_date": "2026-10-15"})
        assert len(result.json()) == 1 and result.json()[0]["version_id"] == response["short_interest"][0]["version_id"]
        retrospective = await client.get("/api/research/GME/fail-events", params=midday)
        assert retrospective.status_code == 422 and "latest price history" in retrospective.text


def test_same_source_concurrent_retries_and_corrupt_archive(db):
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path
    from threading import Barrier
    from app.models.market_structure import ResearchRowVersion
    barrier = Barrier(2)
    def import_one():
        with database.SessionLocal() as worker:
            barrier.wait(timeout=10)
            ingest(worker, "GME", "short_interest", FINRA_INTEREST, b"same", parse_short_interest(_interest(), "GME"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        for result in [pool.submit(import_one), pool.submit(import_one)]:
            result.result(timeout=15)
    assert db.scalar(select(func.count()).select_from(ResearchRowVersion)) == 1
    item = db.scalar(select(ResearchImport))
    Path(item.archive_path).write_bytes(b"truncated")
    with pytest.raises(ValueError, match="checksum mismatch"):
        ingest(db, "GME", "short_interest", FINRA_INTEREST, b"same", parse_short_interest(_interest(), "GME"))
    assert db.scalar(select(func.count()).select_from(ResearchRowVersion)) == 1


def test_revision_migration_pins_only_surviving_legacy_state(db, tmp_path, monkeypatch):
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session
    from app.market_structure.store import row_versions
    from app.models.market_structure import ResearchRowVersion

    backend = Path(__file__).resolve().parents[1]
    database_url = f"sqlite:///{tmp_path / 'upgrade.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    get_settings.cache_clear()
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "migrations"))
    command.upgrade(config, "e75a1dc80b42")
    engine = create_engine(database_url)
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO research_imports
            (id,ticker,dataset,source_url,checksum,status,first_seen_at,retrieved_at,row_count)
            VALUES (1,'GME','fails','legacy','abc','imported','2020-01-01','2020-01-01',1)"""))
        conn.execute(text("""INSERT INTO fail_balances
            (id,ticker,cusip,settlement_date,quantity,description,import_id)
            VALUES (1,'GME','36467W109','2019-01-02',125,'GME',1)"""))
    command.upgrade(config, "head")
    with Session(engine) as migrated:
        assert fails(migrated, "GME").records[0].quantity == 125
        versions = row_versions(migrated, "GME", "fails", date(2019, 1, 2), "36467W109", None)
        assert len(versions) == 1 and versions[0].legacy
        assert versions[0].available_at.year > 2020
        ingest(migrated, "GME", "fails", "legacy", b"empty replacement", [], manual=True)
        assert fails(migrated, "GME").records == []
        assert migrated.scalar(select(func.count()).select_from(ResearchRowVersion)) == 2
    engine.dispose()


def test_rank_excludes_corrections_to_prior_dates_received_after_target_release(db, monkeypatch):
    from datetime import UTC, datetime
    from app.market_structure import revisions
    clock = datetime(2026, 11, 1, 12)
    monkeypatch.setattr(revisions, "utc_now", lambda: clock)
    row = dict(ticker="GME", settlement_date=date(2026, 10, 14), cusip="36467W109",
               description="GME", quantity=100, reference_price=None)
    ingest(db, "GME", "fails", "A", b"original", [row])
    clock = clock.replace(hour=13)
    ingest(db, "GME", "fails", "B", b"event", [dict(row, settlement_date=date(2026, 10, 15), quantity=50)])
    clock = clock.replace(hour=14)
    ingest(db, "GME", "fails", "A", b"corrected", [dict(row, quantity=1)])
    points = fails(db, "GME", cutoff=clock.replace(tzinfo=UTC)).records
    assert [x.quantity for x in points] == [1, 50]
    assert (points[1].percentile, points[1].change, points[1].baseline_count) == (0, -50, 1)


def test_unchanged_recovery_restores_health_without_replacing_other_source_correction(db):
    from app.models.market_structure import ResearchRowVersion
    day = date(2026, 10, 15)
    row = dict(ticker="GME", settlement_date=day, cusip="36467W109", description="GME",
               quantity=10, reference_price=None)
    ingest(db, "GME", "fails", "A", b"original", [row])
    record_error(db, "GME", "fails", "A", "403")
    ingest(db, "GME", "fails", "B", b"correction", [dict(row, quantity=20)])
    ingest(db, "GME", "fails", "A", b"original", [row])
    result = fails(db, "GME")
    assert result.records[0].quantity == 20
    assert next(s for s in result.sources if s.source_url == "A").status == "ok"
    assert db.scalar(select(func.count()).select_from(ResearchRowVersion)) == 2


def test_import_failure_before_projection_rolls_back_and_retries(db, monkeypatch):
    from app.market_structure import revisions
    from app.models.market_structure import ResearchRowVersion
    rows = parse_short_interest(_interest(), "GME")
    ingest(db, "GME", "short_interest", FINRA_INTEREST, b"old", rows)
    new_rows = parse_short_interest(_interest(140), "GME")
    def interrupt(*args):
        raise RuntimeError("interrupted before projection")
    with monkeypatch.context() as temporary:
        temporary.setattr(revisions, "_apply_latest", interrupt)
        with pytest.raises(RuntimeError, match="interrupted"):
            ingest(db, "GME", "short_interest", FINRA_INTEREST, b"new", new_rows)
    assert db.scalar(select(func.count()).select_from(ResearchImport)) == 1
    assert db.scalar(select(func.count()).select_from(ResearchRowVersion)) == 1
    assert short_activity(db, "GME").short_interest[0].shares_short == 100
    ingest(db, "GME", "short_interest", FINRA_INTEREST, b"new", new_rows)
    assert short_activity(db, "GME").short_interest[0].shares_short == 140


def test_upgrade_repairs_an_existing_projection_with_out_of_order_sec_files(tmp_path, monkeypatch):
    from datetime import UTC, datetime
    import json
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session
    from app.config import get_settings
    from app.models.market_structure import FailBalance
    from app.research.source_evidence import source_versions

    url = f"sqlite:///{tmp_path / 'old-order.db'}"
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "migrations"))
    command.upgrade(config, "0119a0010002")
    engine = create_engine(url)
    source = "https://www.sec.gov/files/data/fails-deliver-data/cnsfails202610a.zip"
    day = "2026-10-01"
    later, earlier = "2026-11-08 12:00:00", "2026-11-04 12:00:00"
    payload = json.dumps(dict(quantity=8, description="Test", reference_price=None))
    with engine.begin() as conn:
        for id_, when in [(1, later), (2, earlier)]:
            params = dict(id=id_, when=when, url=source, sha=str(id_) * 64)
            conn.execute(text("""INSERT INTO research_imports
                (id,ticker,dataset,source_url,checksum,status,first_seen_at,retrieved_at,row_count)
                VALUES (:id,'ABC','fails',:url,:sha,'ok',:when,:when,1)"""), params)
            conn.execute(text("""INSERT INTO research_releases (id,import_id,observed_at,status,verified_days)
                VALUES (:id,:id,:when,'ok','["2026-10-01"]')"""), params)
        conn.execute(text("""INSERT INTO research_row_versions (release_id,measurement_date,cusip,"values")
            VALUES (2,:day,'123456789',:payload)"""), dict(day=day, payload=payload))
        conn.execute(text("""INSERT INTO fail_balances (ticker,cusip,settlement_date,quantity,description,import_id)
            VALUES ('ABC','123456789',:day,8,'Test',2)"""), dict(day=day))
        conn.execute(text("""INSERT INTO source_scope_links (ticker,scope,first_seen_at)
            VALUES ('ABC','provider-symbol:ABC',:when)"""), dict(when=earlier))
        conn.execute(text("""INSERT INTO source_evidence_versions
            (dataset,scope,key,revision,day,"values",unit,source_version,source_url,sha256,payload_digest,
             available_at,first_seen_at,retrieved_at)
            VALUES ('fails','provider-symbol:ABC','cnsfails202610a.zip:123456789:2026-10-01',1,:day,:payload,
            'CNS balance shares','',:url,:sha,'fixture',:when,:when,:when)"""),
            dict(day=day, payload=payload, url=source, sha='2' * 64, when=earlier))
    command.upgrade(config, "head")
    with Session(engine) as session:
        assert session.scalars(select(FailBalance)).all() == []
        assert not fails(session, "ABC").records
        assert fails(session, "ABC", cutoff=datetime(2026, 11, 5, tzinfo=UTC)).records[0].quantity == 8
        latest, = source_versions(session, dataset="fails")
        assert latest["status"] == "withdrawn" and latest["sha256"] == '1' * 64
    engine.dispose()
