"""Exercise the actual chart-to-journal API against disposable SQLite."""
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import database
from app.api.routes import journal
from app.models.journal import JournalBar, JournalBlob, JournalEntry
from app.research.journal_bars import capture, parse_provider_bars


def client():
    app = FastAPI()
    app.include_router(journal.router, prefix="/api/research")
    return TestClient(app)


class Feed:
    def __init__(self):
        self.data = pd.DataFrame([
            {"Date": stamp, "Open": 20 + i, "High": 23 + i, "Low": 19 + i, "Close": 21 + i, "Volume": 10000 + i}
            for i, stamp in enumerate(pd.bdate_range("2025-01-06", periods=45, tz="America/New_York"))
        ])
        self.failure = False
        self.calls = 0

    async def get_history(self, ticker, period, interval):
        self.calls += 1
        if self.failure:
            raise RuntimeError("fixture offline")
        return self.data


@pytest.fixture
def feed(monkeypatch):
    provider = Feed()
    monkeypatch.setattr(journal, "get_data_provider", lambda: provider)
    return provider


BASE = "/api/research"
VIEW = {"interval": "1d", "period": "max", "session": "regular", "mode": "area",
        "indicators": ["rsi", "macd"], "from": 1736121600, "to": 1741285800,
        "start": "2025-01-01", "end": "2025-03-12"}


def candles(api, symbol="BRK.B", **params):
    response = api.get(f"{BASE}/{symbol}/candles", params={"period": "max", **params})
    assert response.status_code == 200, response.text
    return response.json()["candles"]


def test_observation_restart_correction_and_historical_cutoff(feed):
    evidence = b"fixture news attachment"
    api = client()
    bars = candles(api)
    selected = bars[-1]
    assert selected["factors"]["macd"] is not None
    assert selected["volume"] == 10044
    draft = {"ticker": "BRK.B", "note": "Close and turnover", "bar_version_id": selected["version_id"],
             "view": VIEW, "source_urls": ["https://example.com/announcement"],
             "attachments": [{"filename": "announcement.pdf", "content_base64": b64encode(evidence).decode()}]}
    response = api.post(f"{BASE}/journal", json=draft)
    assert response.status_code == 201, response.text
    original = response.json()
    assert original["saved_bar"] == original["latest_bar"] == selected
    assert original["view"]["from"] == VIEW["from"]
    assert original["event_at"] == selected["timestamp"]
    assert original["attachments"][0]["sha256"] == sha256(evidence).hexdigest()
    cutoff = datetime.now(UTC)
    api.close()
    database.engine.dispose()
    api = client()
    assert candles(api, "SPY")[-1]["listing_id"] != selected["listing_id"]
    path = f"{BASE}/journal/{original['id']}"
    assert api.get(path).json() == original
    file = api.get(original["attachments"][0]["url"])
    assert file.content == evidence and "attachment" in file.headers["content-disposition"]
    assert candles(api)[-1] == selected  # repeated fetch does not create another version
    feed.data.loc[44, "Volume"] = 10055
    feed.data.loc[0, "Close"] += 1
    updated = candles(api)[-1]
    assert updated["revision"] == 2 and updated["volume"] == 10055
    assert updated["factors"]["macd"] != selected["factors"]["macd"]
    compared = api.get(path).json()
    assert compared["saved_bar"] == selected and compared["latest_bar"] == updated
    history = candles(api, as_of=cutoff.isoformat())
    assert history[-1] == selected
    before = (datetime.fromisoformat(selected["first_seen_at"]) - timedelta(seconds=2)).isoformat()
    assert candles(api, as_of=before) == []
    assert api.get(f"{BASE}/journal", params={"ticker": "BRK.B", "as_of": before}).json() == []
    edit = {**draft, "note": "Retrospective edit", "expected_revision": 1}
    del edit["attachments"]
    changed = api.put(path, json=edit)
    assert changed.status_code == 200, changed.text
    assert changed.json()["revision"] == 2
    assert api.put(path, json=edit).status_code == 409
    assert api.get(path, params={"revision": 1}).json()["note"] == draft["note"]
    assert api.get(f"{BASE}/journal", params={"ticker": "BRK.B", "as_of": cutoff.isoformat()}).json() == [original]
    assert api.get(changed.json()["attachments"][0]["url"]).content == evidence
    feed.failure = True
    assert api.get(path).json()["saved_bar"] == selected
    calls = feed.calls
    assert candles(api, as_of=cutoff.isoformat())[-1] == selected
    assert feed.calls == calls


def test_wrong_ticker_interval_partial_source_and_bad_attachment_are_rejected(feed):
    api = client()
    feed.data.loc[1, "High"] = 0
    feed.data.loc[2, "Volume"] = None
    feed.data.loc[3, "Volume"] = 0
    feed.data.loc[4, "Date"] = None
    rows = candles(api)
    assert len(rows) == 43 and rows[1]["volume"] is None and rows[2]["volume"] == 0
    d = {"ticker": "GME", "note": "Evidence", "view": VIEW, "bar_version_id": rows[0]["version_id"]}
    assert api.post(f"{BASE}/journal", json=d).status_code == 422
    d.update(ticker="BRK.B", view={**VIEW, "interval": "5m"})
    assert api.post(f"{BASE}/journal", json=d).status_code == 422
    d.update(view=VIEW, attachments=[{"filename": "good.txt", "content_base64": "YQ=="},
                                     {"filename": "broken.txt", "content_base64": "%bad"}])
    assert api.post(f"{BASE}/journal", json=d).status_code == 422
    with database.SessionLocal() as db:
        assert not db.scalar(select(func.count()).select_from(JournalBlob))
        assert not db.scalar(select(func.count()).select_from(JournalEntry))


def test_manual_precisions_scope_tracking_and_concurrent_edits(feed):
    api = client()
    date_note = {"ticker": "GME", "note": "Market session", "view": VIEW,
                 "event_date": "2025-01-07", "scope": "market"}
    for symbol in ["GME", "SPY", "BRK.B", "IBM"]:
        tracked = api.put(f"{BASE}/tracked/{symbol}", json={"active": True})
        assert tracked.status_code == 200
    assert api.put(f"{BASE}/tracked/GME", json={"active": False}).json()["active"] is False
    assert len(api.get(f"{BASE}/tracked").json()) == 4
    assert api.post(f"{BASE}/journal", json=date_note).json()["event_at"] is None
    announcement = {**date_note, "scope": "multi", "related_tickers": ["IBM", "BRK.B"],
                    "event_at": "2025-01-07T18:30:00-05:00", "event_date": None}
    first = api.post(f"{BASE}/journal", json=announcement).json()
    assert first["event_at"] == announcement["event_at"]
    assert api.post(f"{BASE}/journal", json={**announcement, "event_at": "2025-01-07T18:30:00"}).status_code == 422
    assert len(api.get(f"{BASE}/journal?ticker=IBM").json()) == 2
    assert len(api.get(f"{BASE}/journal?ticker=SPY").json()) == 1
    def edit(text):
        with client() as other:
            return other.put(f"{BASE}/journal/{first['id']}", json={**announcement, "note": text,
                             "expected_revision": 1}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(edit, ["a", "b"])) == [200, 409]


def test_overlapping_old_fetch_cannot_restore_replaced_version(feed):
    start = datetime(2025, 4, 1, tzinfo=UTC)
    a, _ = parse_provider_bars(feed.data.iloc[:1], "1d")
    b = [{**a[0], "volume": 11}]
    for offset, value in [(1, a), (3, b), (2, a)]:
        with database.SessionLocal() as db:
            capture(db, "GME", "1d", "regular", value, start + timedelta(seconds=offset))
            db.commit()
    with database.SessionLocal() as db:
        rows = db.scalars(select(JournalBar).order_by(JournalBar.revision)).all()
        assert [r.observation["volume"] for r in rows] == [10000, 11]


def test_five_session_window_is_derived_from_visible_constituents(feed):
    api = client()
    bars = candles(api, interval="5d", start="2025-01-01", end="2025-02-01")
    assert len(bars) == 4
    assert bars[0]["open"] == 20 and bars[0]["close"] == 25
    assert bars[0]["volume"] == sum(range(10000, 10005))
    with database.SessionLocal() as db:
        persisted = db.get(JournalBar, bars[0]["version_id"])
        assert len(persisted.observation["constituents"]) == 5


def test_dated_reused_symbol_never_relabels_saved_observations(feed):
    api = client()
    before = candles(api, "IBM")
    pinned = before[0]
    draft = {"ticker": "IBM", "note": "As first observed", "bar_version_id": pinned["version_id"], "view": VIEW}
    original = api.post(f"{BASE}/journal", json=draft).json()
    cutoff = datetime.now(UTC).isoformat()
    path = f"{BASE}/IBM/listing-aliases"
    assignment = {"security_key": "fixture:security-A", "listing_key": "fixture:listing-1", "exchange": "NYSE",
                  "share_class": "A", "start": "2025-01-01", "end": "2025-01-31",
                  "source_url": "https://example.com/historical-listing"}
    first = api.post(path, json=assignment).json()
    assert api.post(path, json=assignment).json() == first
    second = api.post(path, json={**assignment, "security_key": "fixture:security-B", "listing_key": "fixture:listing-2",
                                  "start": "2025-02-01", "end": "2025-12-31"}).json()
    assert api.post(path, json={**assignment, "end": "2025-06-01"}).status_code == 409
    assert api.get(path, params={"as_of": cutoff}).json() == []
    remapped = candles(api, "IBM")
    assert remapped[0]["listing_id"] == first["listing_id"] != pinned["listing_id"]
    assert remapped[-1]["listing_id"] == second["listing_id"] != first["listing_id"]
    assert remapped[-1]["security_id"] == "fixture:security-B"
    assert remapped[-1]["identity_source"] == assignment["source_url"]
    assert api.get(f"{BASE}/journal/{original['id']}").json()["saved_bar"] == pinned
    assert candles(api, "IBM", as_of=cutoff) == before
    assert candles(api, "IBM", listing_id=pinned["listing_id"]) == before
    assert {b["listing_id"] for b in candles(api, "IBM", listing_id=first["listing_id"])} == {first["listing_id"]}
    assert api.post(f"{BASE}/journal", json={**draft, "bar_version_id": remapped[0]["version_id"]}).json()["listing_id"] == first["listing_id"]
    # A dated rename reuses the same listing and security; a second share class
    # with superficially similar letters never matches without evidence.
    assert api.post(f"{BASE}/NEW/listing-aliases", json={**assignment, "start": "2026-01-01", "end": "2026-03-31"}
                    ).json()["listing_id"] == first["listing_id"]
    assert candles(api, "BRK.B", listing_id=first["listing_id"]) == []


def test_after_hours_source_and_future_source_timestamps(monkeypatch, feed):
    from app.data.market_sessions import session_history
    stamp = pd.Timestamp("2025-01-07T17:15:00-05:00")
    frame = pd.DataFrame([{"Datetime": stamp, "Open": 11, "High": 12, "Low": 10, "Close": 11.5, "Volume": None}])

    async def sessions(ticker, period, interval):
        return session_history(ticker, frame)

    monkeypatch.setattr(feed, "get_session_history", sessions, raising=False)
    api = client()
    bar = candles(api, "SPY", session="extended", interval="5m")[0]
    assert bar["session"] == "after_hours" and bar["volume"] is None
    note = api.post(f"{BASE}/journal", json={"ticker": "SPY", "bar_version_id": bar["version_id"], "note": "After hours",
                    "view": {"interval": "5m", "session": "extended"}}).json()
    assert datetime.fromisoformat(note["event_at"]) == stamp.to_pydatetime()
    feed.data.loc[0, "Date"] = pd.Timestamp("2099-01-05", tz="America/New_York")
    assert len(candles(api, "GME")) == 44


def test_adapter_zero_with_unverifiable_origin_is_not_saved_as_confirmed_zero(feed):
    api = client()
    feed.data.loc[0, "Volume"] = 0
    feed.data.attrs["zero_volume_ambiguous"] = True
    bar = candles(api)[0]
    assert bar["volume"] is None and bar["volume_status"] == "ambiguous_provider_zero"
    with database.SessionLocal() as db:
        assert db.get(JournalBar, bar["version_id"]).observation["adapter_volume"] == 0
    feed.data.attrs["zero_volume_ambiguous"] = False
    confirmed = candles(api)[0]
    assert confirmed["volume"] == 0 and confirmed["volume_status"] == "reported"
    assert confirmed["revision"] == 2


def test_concurrent_create_retry_persists_one_observation(feed):
    draft = {"ticker": "GME", "view": VIEW, "event_date": "2025-01-02", "note": "One observation",
             "request_id": "14085d18-8f83-4f38-914d-c8b1fbe7fd24"}
    def create(body):
        with client() as api:
            return api.post(f"{BASE}/journal", json=body)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(create, [draft, draft]))
    assert [r.status_code for r in responses] == [201, 201]
    assert responses[0].json()["id"] == responses[1].json()["id"]
    assert create({**draft, "note": "different"}).status_code == 409
    with database.SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(JournalEntry)) == 1


def test_late_daily_correction_uses_receipts_for_its_own_date(feed):
    start = datetime(2025, 4, 1, tzinfo=UTC)
    points, _ = parse_provider_bars(feed.data.iloc[:2], "1d")
    a, b = points
    corrected = dict(a, volume=12000)
    with database.SessionLocal() as db:
        def receive(day, point):
            rows = capture(db, "GME", "1d", "regular", [point], start + timedelta(days=day))
            db.commit()
            return rows
        original = receive(1, a)[0].id
        receive(8, b)
        first, second = receive(4, corrected)
        assert first.observation["volume"] == 12000
        assert first.id != original and db.get(JournalBar, original).observation["volume"] == 10000
        assert second.retrieved_at == (start + timedelta(days=8)).replace(tzinfo=None)
        ids = [first.id, second.id]
        assert [r.id for r in receive(9, corrected)] == ids
        assert [r.id for r in receive(7, a)] == ids


def test_full_intraday_history_keeps_archived_bars_outside_provider_window(feed, monkeypatch):
    from app.data.market_sessions import session_history
    from app.research.journal_bars import requested_period

    stamp = pd.Timestamp("2024-03-04T17:00:00-05:00")
    requests = []
    async def sessions(ticker, period, interval):
        requests.append(period)
        frame = pd.DataFrame([dict(Datetime=stamp, Open=10, High=11, Low=9, Close=10, Volume=5)])
        return session_history(ticker, frame)

    monkeypatch.setattr(feed, "get_session_history", sessions, raising=False)
    api = client()
    params = dict(session="extended", interval="5m")
    first, = candles(api, period="5d", **params)
    stamp = pd.Timestamp("2026-07-07T17:00:00-04:00")
    recent, = candles(api, period="5d", **params)
    full = candles(api, period="max", **params)
    assert [b["version_id"] for b in full] == [first["version_id"], recent["version_id"]]
    assert requests == ["5d", "5d", "60d"]
    assert requested_period("max", "1m", "regular", False) == "7d"
    assert requested_period("max", "1h", "regular", False) == "2y"
    assert requested_period("max", "1d", "regular", False) == "max"
