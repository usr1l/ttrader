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
