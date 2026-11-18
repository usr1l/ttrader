"""Durable queue and recovery tests with a simulated clock and bounded source fixtures."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
import sys
from types import ModuleType

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select

from app import database, research
from app.api.routes import collection, journal
from app.config import get_settings
from app.models.collection import CollectionJob, CollectionTarget
from app.models.journal import JournalBlob
from app.research import collection_worker as worker
from app.research.collection_planner import legacy_refresh, manual_refresh, plan_tracking
from app.research.collection_queue import MANUAL, TRACKING, WATCHLIST, change_tracking, enqueue
from app.research.collection_status import control, coverage, list_jobs
from app.research.collection_types import Artifact, Batch, Outcome, SourceFailure
from app.models.research_schemas import RefreshRequest

DAY = date(2025, 7, 3)
CURRENT = datetime(2025, 7, 3, 16)
SHARED = Batch("short_volume", None, DAY, DAY)


class Clock:
    def __init__(self):
        self.now = CURRENT

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


@pytest.fixture
def source(monkeypatch, tmp_path):
    # Patch only the adapter boundary; exercise the actual worker and DB commit path.
    fixture = ModuleType("app.research.collection_sources")
    fixture.fetches = []
    fixture.applied = []
    fixture.clock = Clock()
    fixture.outcomes = {}
    fixture.failures = {}

    def artifact_key(batch):
        return "|".join((batch.dataset, batch.symbol or "*", batch.interval, batch.detail,
                         batch.start.isoformat(), batch.end.isoformat()))

    async def fetch_batch(batch):
        fixture.fetches.append(batch)
        if batch.detail in fixture.failures:
            raise fixture.failures[batch.detail]
        return Artifact(artifact_key(batch).encode(), "https://fixture.example/report", retrieved_at=fixture.clock())

    def apply_batch(db, batch, artifact, ticker):
        fixture.applied.append((batch, ticker, artifact.retrieved_at))
        result = fixture.outcomes.get((batch.detail, ticker), Outcome(first=batch.start, last=batch.end, count=2))
        if isinstance(result, Exception):
            raise result
        return result

    fixture.artifact_key = artifact_key
    fixture.fetch_batch = fetch_batch
    fixture.apply_batch = apply_batch
    fixture.artifact_ttl = lambda _: timedelta(days=2)
    monkeypatch.setitem(sys.modules, fixture.__name__, fixture)
    monkeypatch.setattr(research, "collection_sources", fixture, raising=False)
    monkeypatch.setenv("HISTORY_DATA_DIR", str(tmp_path / "archive"))
    get_settings.cache_clear()
    return fixture


def run(source):
    return asyncio.run(worker.run_one(adapter=source, clock=source.clock))


def queue(ticker, batches, reason=TRACKING):
    with database.SessionLocal() as db:
        ids = enqueue(db, ticker, batches, reason)
        db.commit()
    return ids


def status(ticker, id_):
    with database.SessionLocal() as db:
        return db.get(CollectionTarget, (id_, ticker)).status


def test_shared_fetch_restart_recipients_late_enrollment_and_stale_worker(source, monkeypatch):
    one, = queue("AAA", [SHARED])
    assert queue("BBB", [SHARED]) == [one]
    assert queue("BBB", [SHARED], MANUAL) == [one]
    apply = worker._apply
    def simulate_crash(*args):
        raise RuntimeError("crash after artifact, before checkpoint")
    monkeypatch.setattr(worker, "_apply", simulate_crash)
    with pytest.raises(RuntimeError, match="before checkpoint"):
        run(source)
    assert status("AAA", one) == "queued"
    database.engine.dispose()
    monkeypatch.setattr(worker, "_apply", apply)
    assert not run(source)
    source.clock.advance(minutes=4)
    assert run(source)
    assert len(source.fetches) == 1
    assert [t for _, t, _ in source.applied] == ["AAA", "BBB"]
    assert all(x[2] == CURRENT for x in source.applied)
    assert status("AAA", one) == status("BBB", one) == "complete"
    assert queue("CCC", [SHARED]) == [one]
    assert run(source) and len(source.fetches) == 1
    assert source.applied[-1] == (SHARED, "CCC", CURRENT)
    with database.SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(CollectionJob)) == 1


def test_concurrent_claim_recovery_and_fencing(source):
    queue("AAA", [SHARED])
    def acquire(_):
        with database.SessionLocal() as db:
            return worker.claim_one(db, source.clock())
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(acquire, [1, 2]))
    original, = [c for c in claims if c]
    assert claims.count(None) == 1
    source.clock.advance(minutes=4)
    replacement = acquire(1)
    assert replacement.job_id == original.job_id and replacement.token != original.token
    worker._on_fetch_failure(database.SessionLocal, original, SourceFailure("gap", "late stale outcome"), source.clock())
    assert status("AAA", original.job_id) == "queued"
    with database.SessionLocal() as db:
        assert db.get(CollectionJob, original.job_id).lease_token == replacement.token


def test_priority_retry_after_and_per_expiration_coverage(source):
    old = Batch("short_volume", None, DAY - timedelta(days=1), DAY - timedelta(days=1), lane="backfill")
    parent = Batch("options", "AAA", DAY, DAY)
    ok = Batch("options", "AAA", DAY, DAY, detail="2025-07-18")
    failed = Batch("options", "AAA", DAY, DAY, detail="2025-07-25")
    queue("AAA", [old, parent])
    source.outcomes[("", "AAA")] = Outcome(children=[ok, failed])
    assert run(source) and source.fetches[0] == parent
    del source.outcomes[("", "AAA")]
    source.failures[failed.detail] = SourceFailure("retry", "HTTP 429", retry_after=120)
    source.clock.advance(seconds=2)
    assert run(source) and source.fetches[-1] == ok
    source.clock.advance(seconds=2)
    assert run(source) and source.fetches[-1] == failed
    assert run(source) and source.fetches[-1] == old  # Healthy FINRA progresses under Yahoo backoff
    assert not run(source)
    later = Batch("options", "AAA", DAY, DAY, detail="later-expiration")
    queue("AAA", [later])
    assert not run(source)
    with database.SessionLocal() as db:
        view = coverage(db, "AAA", "options", None, None)["datasets"][0]
        assert view["counts"] == {"complete": 2, "queued": 1, "retry": 1}
        assert "2025-07-25" in view["gaps"][0]["detail"]
        assert view["next_retry"] is not None
    source.clock.advance(seconds=121)
    del source.failures[failed.detail]
    assert run(source)
    assert source.applied[-1][0] == failed


def test_pause_cancel_resume_and_atomic_apply(source):
    id_, = queue("AAA", [SHARED])
    queue("BBB", [SHARED], WATCHLIST)
    with database.SessionLocal() as db:
        change_tracking(db, "AAA", False)
        control(db, "BBB", id_, "cancel")
    assert not run(source)
    with database.SessionLocal() as db:
        change_tracking(db, "AAA", True)
        db.commit()
    original_apply = source.apply_batch
    def fail_after_write(db, *_):
        db.add(JournalBlob(sha256="fixture", content=b"not committed"))
        db.flush()
        raise ValueError("parser failed halfway")
    source.apply_batch = fail_after_write
    assert run(source)
    with database.SessionLocal() as db:
        assert not db.get(JournalBlob, "fixture")
        assert db.get(CollectionTarget, (id_, "AAA")).status == "retry"
        control(db, "AAA", id_, "resume")
    source.apply_batch = original_apply
    assert run(source) and status("AAA", id_) == "complete"
    assert status("BBB", id_) == "cancelled"
    # A watchlist or explicit request continues even when tracked capture is paused.
    queue("BBB", [SHARED], TRACKING)
    with database.SessionLocal() as db:
        control(db, "BBB", id_, "resume")
        change_tracking(db, "BBB", False)
        db.commit()
    assert run(source) and status("BBB", id_) == "complete"


def test_enrollment_backfill_lifecycle_calendar_manual_dedupe_and_status_api(source):
    with database.SessionLocal() as db:
        plan_tracking(db, "AAA", moment=CURRENT, listing_date=date(2025, 6, 27),
                      listing_source="https://fixture.example/listing")
        plan_tracking(db, "BBB", moment=CURRENT, listing_date=date(2025, 6, 27),
                      listing_source="https://fixture.example/listing")
        db.commit()
        before = db.scalar(select(func.count()).select_from(CollectionJob))
        job, = manual_refresh(db, "AAA", {"short_volume"}, moment=CURRENT)
        assert job in legacy_refresh(db, "AAA", RefreshRequest(datasets=["short_volume"], short_volume_days=1),
                                     moment=CURRENT)
        plan_tracking(db, "AAA", moment=CURRENT)
        db.commit()
        assert db.scalar(select(func.count()).select_from(CollectionJob)) == before
        ids = list_jobs(db, "AAA", "minute_prices", None, 100, 0)["jobs"]
        assert {x["interval"] for x in ids} == {"1m", "5m"}
        assert min(x["start"] for x in ids) == date(2025, 6, 27)
        assert not any(x["start"].weekday() > 4 for x in ids)
        plan_tracking(db, "AAA", moment=datetime(2025, 7, 8, 15))  # restart after holiday/weekend
        db.commit()
        assert all(x["start"] != date(2025, 7, 4)
                   for x in list_jobs(db, "AAA", "short_volume", None, 100, 0)["jobs"])
    app = FastAPI()
    app.include_router(collection.router, prefix="/api/research")
    with TestClient(app) as client:
        path = "/api/research/AAA"
        jobs = client.get(path + "/collection/jobs", params={"dataset": "options"}).json()
        assert jobs["total"] > 1
        body = client.get(path + "/coverage", params={"dataset": "options"}).json()
        assert body["listing_date"] == "2025-06-27" and body["datasets"][0]["gap_count"]
        id_ = jobs["jobs"][0]["id"]
        assert client.post(f"{path}/collection/jobs/{id_}/cancel").json()["status"] == "cancelled"
        assert client.post(f"{path}/collection/jobs/{id_}/resume").json()["status"] == "queued"
        assert client.post(path + "/collection/refresh", json={"datasets":["bogus"]}).status_code == 422


def test_start_at_2019_and_expired_minute_windows_are_explicit(source):
    with database.SessionLocal() as db:
        plan_tracking(db, "ZZZ", moment=datetime(2019, 3, 20, 18))
        db.commit()
        rows = list_jobs(db, "ZZZ", "minute_prices", "gap", 10, 0)["jobs"]
        assert len(rows) == 2 and all(r["start"] == date(2019, 1, 1) for r in rows)
        assert {r["interval"] for r in rows} == {"1m", "5m"}
        assert coverage(db, "ZZZ", None, None, None)["identity_status"] == "Listing date unresolved"


def test_partial_result_and_expired_retention_have_distinct_coverage(source):
    from app.research.collection_planner import recheck_retention
    minute = Batch("minute_prices", "AAA", DAY, DAY, "1m")
    id_, = queue("AAA", [minute])
    source.outcomes[("", "AAA")] = Outcome("gap", "One missing interval", DAY, DAY, 388,
                                         [f"{DAY}: 1 completed regular-session interval missing"])
    assert run(source) and status("AAA", id_) == "partial"
    lost = Batch("minute_prices", "AAA", DAY - timedelta(days=9), DAY - timedelta(days=9), "1m")
    old, = queue("AAA", [lost])
    with database.SessionLocal() as db:
        recheck_retention(db, source.clock())
        db.commit()
        summary = coverage(db, "AAA", "minute_prices", DAY, DAY, "1m")["datasets"][0]
        assert summary["observations"] == 388 and summary["first"] == DAY
        assert summary["gaps"] == [dict(start=DAY, end=DAY, status="gap",
                                        detail=f"{DAY}: 1 completed regular-session interval missing")]
    assert status("AAA", old) == "gap" and len(source.fetches) == 1


def test_historical_bulk_artifact_remains_replayable_after_provider_ttl(source):
    b = Batch("short_volume", None, DAY - timedelta(days=1), DAY - timedelta(days=1), lane="backfill")
    queue("AAA", [b])
    assert run(source)
    source.clock.advance(days=10)
    queue("BBB", [b])
    assert run(source)
    assert len(source.fetches) == 1 and source.applied[-1] == (b, "BBB", CURRENT)


def test_real_finra_adapter_fans_one_report_into_two_reproducible_series(tmp_path, monkeypatch):
    import httpx
    import respx
    from app.market_structure.parsers import FINRA_VOLUME
    from app.models.market_structure import ResearchImport, ShortSaleVolume
    monkeypatch.setenv("HISTORY_DATA_DIR", str(tmp_path / "archive"))
    get_settings.cache_clear()
    issue = Batch("short_volume", None, DAY, DAY, lane="backfill")
    queue("AAA", [issue])
    queue("BBB", [issue])
    raw = (b"Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n"
           b"20250703|AAA|10|2|40|Q\n20250703|BBB|12|3|48|Q\n")
    with respx.mock(assert_all_called=True) as mock:
        file = mock.get(f"{FINRA_VOLUME}CNMSshvol20250703.txt").mock(return_value=httpx.Response(200, content=raw))
        assert asyncio.run(worker.run_one())
        assert file.call_count == 1
    with database.SessionLocal() as db:
        amounts = db.scalars(select(ShortSaleVolume).order_by(ShortSaleVolume.ticker)).all()
        assert [(r.ticker, int(r.short_volume)) for r in amounts] == [("AAA", 10), ("BBB", 12)]
        imports = db.scalars(select(ResearchImport)).all()
        assert len(imports) == 2 and len({r.checksum for r in imports}) == 1
        assert Path(imports[0].archive_path).read_bytes() == raw
        assert set(db.scalars(select(CollectionTarget.status))) == {"complete"}


def test_pending_historical_index_revalidates_after_publication_lag(source):
    b = Batch("fails", None, DAY - timedelta(days=30), DAY - timedelta(days=16), lane="backfill")
    id_, = queue("AAA", [b])
    source.outcomes[("", "AAA")] = Outcome("pending", "File not yet listed", retry_after=60)
    assert run(source) and status("AAA", id_) == "pending"
    assert not run(source)
    source.clock.advance(seconds=61)
    source.outcomes[("", "AAA")] = Outcome()
    assert run(source) and status("AAA", id_) == "complete"
    assert len(source.fetches) == 2


def test_historical_poll_opportunity_keeps_both_lanes_moving(source):
    queue("AAA", [Batch("short_volume", None, DAY - timedelta(days=1), DAY - timedelta(days=1), lane="backfill"),
                  Batch("options", "AAA", DAY, DAY)])
    assert asyncio.run(worker.run_one(clock=source.clock, prefer_backfill=True))
    assert source.fetches[0].lane == "backfill"
    assert run(source)
    assert source.fetches[1].lane == "current"


def test_later_listing_evidence_replans_enrollment_without_erasing_old_jobs(source):
    day = datetime(2019, 2, 1, 17)
    with database.SessionLocal() as db:
        plan_tracking(db, "AAA", moment=day)
        db.commit()
        before = {job["id"] for job in list_jobs(db, "AAA", "daily_prices", None, 100, 0)["jobs"]}
        plan_tracking(db, "AAA", moment=day, listing_date=date(2019, 1, 15),
                      listing_source="https://fixture.example/listed")
        db.commit()
        prices = list_jobs(db, "AAA", "daily_prices", None, 100, 0)["jobs"]
        assert before <= {job["id"] for job in prices}
        assert any(job["status"] == "excluded" for job in prices)
        assert min(job["start"] for job in prices if job["status"] == "queued") == date(2019, 1, 15)
        assert coverage(db, "AAA", None, None, None)["listing_date"] == date(2019, 1, 15)
        plan_tracking(db, "AAA", moment=day, listing_date=date(2019, 1, 2),
                      listing_source="https://fixture.example/correction")
        db.commit()
        prices = list_jobs(db, "AAA", "daily_prices", None, 100, 0)["jobs"]
        assert min(job["start"] for job in prices if job["status"] == "queued") == date(2019, 1, 2)


def test_coverage_includes_prior_manual_history_with_no_collection_job(tmp_path, monkeypatch):
    from app.market_structure.parsers import parse_short_volume
    from app.market_structure.revisions import ingest
    monkeypatch.setenv("HISTORY_DATA_DIR", str(tmp_path / "archive"))
    get_settings.cache_clear()
    with database.SessionLocal() as db:
        for stamp, day in (("20250702", DAY - timedelta(days=1)), ("20250703", DAY)):
            raw = f"Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n{stamp}|AAA|2|1|8|Q\n"
            ingest(db, "AAA", "short_volume", f"https://fixture.example/{stamp}", raw.encode(),
                   parse_short_volume(raw, "AAA", day), (day, day))
        summary, = coverage(db, "AAA", "short_volume", DAY, DAY)["datasets"]
        assert (summary["first"], summary["last"], summary["observations"]) == (DAY, DAY, 1)
        assert summary["counts"] == {} and summary["last_success"]


def test_weekend_request_keeps_option_observation_date_and_last_equity_session(source):
    with database.SessionLocal() as db:
        manual_refresh(db, "AAA", {"daily_prices", "options"}, moment=datetime(2025, 7, 5, 15))
        db.commit()
        jobs = list_jobs(db, "AAA", None, None, 10, 0)["jobs"]
        assert {job["dataset"]: job["start"] for job in jobs} == {"daily_prices": DAY, "options": date(2025, 7, 5)}


def test_legacy_cache_counts_keep_unreadable_archives_and_separate_hot_cold_rows(source):
    import pandas as pd
    from app.data.history_cache import _partition_path, _write_partition
    from app.models.db import PriceHistory
    with database.SessionLocal() as db:
        row = dict(ticker="AAA", timestamp=CURRENT, timeframe="1d", open=10, high=12, low=9, close=11, volume=20)
        db.add(PriceHistory(**row))
        db.commit()
        path = _partition_path("equity_ohlcv", "AAA", DAY.year, DAY.month)
        _write_partition(path, pd.DataFrame([row]))
        _partition_path("equity_ohlcv", "AAA", DAY.year, DAY.month - 1).write_bytes(b"corrupt")
        summary, = coverage(db, "AAA", "daily_prices", None, None, "1d")["legacy_cache"]
        assert summary["sqlite_rows"] == 1 and summary["parquet_rows"] == 1
        assert summary["recorded_days"] == 1 and summary["unreadable_partitions"] == ["2025-06"]
        assert summary["first"] == summary["last"] == DAY.isoformat()


def test_rate_limited_work_waits_for_provider_gate_inside_tick(source):
    queue("AAA", [Batch("daily_prices", "AAA", DAY, DAY, "1d"), Batch("minute_prices", "AAA", DAY, DAY, "1m")])
    assert run(source)
    with database.SessionLocal() as db:
        assert worker._provider_wait(db, source.clock()) == get_settings().research_provider_spacing_seconds
    source.clock.advance(seconds=2)
    assert run(source) and len(source.fetches) == 2


def test_after_close_watchlist_catchup_only_reopens_an_earlier_snapshot(source):
    from datetime import UTC
    from app.research.collection_planner import catch_up_watchlist
    job, = queue("AAA", [Batch("options", "AAA", DAY, DAY)], WATCHLIST)
    assert run(source)
    source.clock.advance(hours=7)
    cutoff = source.clock().replace(tzinfo=UTC) - timedelta(minutes=45)
    with database.SessionLocal() as db:
        catch_up_watchlist(db, ["AAA"], cutoff, source.clock())
        db.commit()
    assert status("AAA", job) == "queued"
    assert run(source)
    assert len(source.fetches) == 2 and source.applied[-1][-1] == source.clock()
    with database.SessionLocal() as db:
        catch_up_watchlist(db, ["AAA"], cutoff, source.clock())
        db.commit()
    assert status("AAA", job) == "complete"


def test_manual_only_coverage_uses_corrected_days_and_omits_withdrawn_measurements(tmp_path, monkeypatch):
    from base64 import b64encode
    from app.api.routes import manual_imports
    monkeypatch.setenv("HISTORY_DATA_DIR", str(tmp_path / "archive"))
    get_settings.cache_clear()
    app = FastAPI()
    app.include_router(manual_imports.router)
    app.include_router(collection.router)
    with TestClient(app) as api:
        def submit(data):
            draft = dict(ticker="BRK.B", dataset="print", source="Fixture exchange", unit="shares",
                         filename="trades.csv", content_base64=b64encode(data.encode()).decode())
            preview = api.post("/imports/preview", json=draft)
            assert preview.status_code == 200, preview.text
            result = api.post("/imports/confirm", json={**draft, "preview_token":preview.json()["preview_token"]})
            assert result.status_code == 200, result.text
        submit("id,date,size,operation\na,2024-05-01,100,report\nb,2024-05-02,70,report\n")
        submit("id,date,size,operation\na,2024-05-03,110,report\nb,2024-05-02,,withdraw\n")
        current, = api.get("/BRK.B/coverage").json()["datasets"]
        assert current["dataset"] == "print" and current["counts"] == {}
        assert (current["first"], current["last"], current["observations"]) == ("2024-05-03", "2024-05-03", 1)
        assert not api.get("/BRK.B/coverage?end=2024-05-01").json()["datasets"]
        submit("id,date,size,operation\na,2024-05-03,,withdraw\n")
        withdrawn, = api.get("/BRK.B/coverage").json()["datasets"]
        assert withdrawn["observations"] == 0 and withdrawn["first"] is None and withdrawn["last_success"]
