"""Review and export through HTTP using only fixture bars and disposable SQLite."""

import csv
from datetime import UTC, date, datetime, time, timedelta
from io import StringIO
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import database
from app.api.routes import journal, review
from app.data.market_sessions import EASTERN
from app.models.journal import JournalEntry
from app.models.review import ReviewTrigger
from app.research.journal_bars import capture, utc_iso
from app.research.sessions import sessions_between


@pytest.fixture
def api():
    app = FastAPI()
    app.include_router(journal.router)
    app.include_router(review.router)
    with TestClient(app) as client:
        yield client


def seed(ticker, days, closes, volumes=None, *, retrieved=None, origin="historical"):
    retrieved = retrieved or datetime.now(UTC)
    with database.SessionLocal() as db:
        rows = capture(
            db,
            ticker,
            "1d",
            "regular",
            [
                dict(
                    timestamp=utc_iso(datetime.combine(day, time.min, tzinfo=EASTERN)),
                    open=close,
                    high=close + 1,
                    low=close - 1,
                    close=close,
                    volume=vol,
                    session="regular",
                )
                for day, close, vol in zip(days, closes, volumes or [100] * len(days), strict=True)
            ],
            retrieved,
            origin=origin,
        )
        ids = [r.id for r in rows]
        db.commit()
    return ids


def test_group_rules_revisions_decisions_and_digest(api):
    days = sessions_between(date(2025, 1, 3), date(2025, 2, 28))[:21]
    closes = [100] * 20 + [107]
    volumes = [100] * 20 + [300]
    ids = seed("XYZ", days, closes, volumes)
    assert seed("XYZ", days, closes, volumes) == ids
    assert api.get("/review/candidates?origin=current").json() == []
    pending = api.get("/review/candidates?origin=historical&ticker=xyz&status=pending").json()
    assert len(pending) == 1
    candidate = pending[0]
    recorded = {r["rule"]: r for r in candidate["triggers"]}
    assert recorded["daily_move"]["input_version_ids"] == ids[-2:]
    assert recorded["daily_volume"]["input_version_ids"] == ids
    assert recorded["daily_volume"]["value"] == 3
    assert (
        api.patch(f"/review/candidates/{candidate['id']}", json={"status": "dismissed"}).json()["entry_id"]
        is None
    )
    path = f"/review/candidates/{candidate['id']}"
    accepted = api.patch(path, json={"status": "accepted", "annotation": "Check the release."}).json()
    assert accepted["entry_id"] and accepted["triggers"] == candidate["triggers"]
    assert api.patch(path, json={"status": "accepted"}).json()["entry_id"] == accepted["entry_id"]
    note = api.get(f"/journal/{accepted['entry_id']}").json()
    assert note["saved_bar"]["version_id"] == ids[-1] and note["note"] == "Check the release."
    rules = api.get("/review/rules").json()
    rules["volume_multiple"] = 4
    assert api.put("/review/rules", json=rules).json()["version"] == 2
    assert api.put("/review/rules", json=rules).status_code == 409
    assert api.post("/review/rescan?ticker=XYZ").status_code == 200
    refreshed = api.get("/review/candidates?status=accepted").json()[0]
    assert {(t["rule"], t["rule_version"]) for t in refreshed["triggers"]} >= {
        ("daily_move", 1),
        ("daily_move", 2),
        ("daily_volume", 1),
    }
    assert ("daily_volume", 2) not in [(t["rule"], t["rule_version"]) for t in refreshed["triggers"]]
    revised = seed("XYZ", days, [100] * 20 + [102], volumes)
    replay = api.get("/review/candidates?status=accepted").json()[0]
    prior_triggers = [t for t in replay["triggers"] if t["bar_version_id"] == ids[-1]]
    assert len(prior_triggers) == len(refreshed["triggers"])
    assert all(t["superseded_by_version_id"] == revised[-1] for t in prior_triggers)
    assert all(
        t["superseded_by_version_id"] is None
        for t in replay["triggers"]
        if t["bar_version_id"] == revised[-1]
    )
    assert all("daily_move_pct" in t["rule_parameters"] for t in replay["triggers"])
    assert api.get(f"/review/bars/{ids[-1]}").json()["close"] == 107
    assert api.get(f"/review/bars/{revised[-1]}").json()["close"] == 102
    weekly = api.get("/review/digest?ticker=XYZ").json()
    assert (
        weekly["accepted"],
        weekly["dismissed"],
        weekly["historical_candidates"],
        weekly["journal_entries"],
    ) == (1, 1, 1, 1)
    with database.SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(JournalEntry)) == 1


def setup_returns():
    days = sessions_between(date(2025, 1, 6), date(2025, 1, 16))
    prices = [100, 111, 100, 101, 102, 104, 105, 106][: len(days)]
    seed("XYZ", days, prices)
    seed("SPY", days, [200 + i for i in range(len(days))])
    return (
        days,
        prices,
        dict(
            question="What followed the move?",
            event_type="price_move",
            event_definition="Positive return of at least 5%",
            tickers=["XYZ"],
            benchmark="SPY",
            start=days[1].isoformat(),
            end=days[4].isoformat(),
            move_pct=5,
            horizon_sessions=1,
        ),
    )


def test_price_controls_gaps_and_reproducible_pins_after_correction(api):
    days, prices, definition = setup_returns()
    # Include a second security without any usable coverage.
    definition["tickers"].append("NONE")
    created = api.post("/investigations", json=definition)
    assert created.status_code == 201, created.text
    inv = created.json()
    path = f"/investigations/{inv['id']}/pins/{inv['pins'][0]['id']}"
    original = api.get(path).json()
    s = original["summary"]
    assert (s["eligible"], s["denominator"], s["matches"], s["controls"], s["ordinary"], s["excluded"]) == (
        4,
        4,
        1,
        1,
        2,
        4,
    )
    assert original["rows"][0]["benchmark_return_pct"] == pytest.approx(100 / 201)
    assert original["bar_versions"] and original["rows"][0]["bar_version_ids"]
    exported = api.get(path + "/export?format=csv")
    records = list(csv.DictReader(StringIO(exported.text)))
    assert json.loads(records[0]["record_json"])["definition"] == original["definition"]
    assert [json.loads(r["record_json"]) for r in records if r["record_type"] == "rows"] == original["rows"]
    prices[1] = 101
    seed("XYZ", days, prices)
    new = api.post(f"/investigations/{inv['id']}/pins")
    assert new.status_code == 201, new.text
    assert new.json()["summary"]["matches"] == 0
    database.engine.dispose()
    assert api.get(path + "/export?format=json").json() == original
    assert api.get(path + "/export?format=csv").text == exported.text


def test_documentation_without_tape_keeps_frequency_unknown_and_conflicts(api):
    days, _, definition = setup_returns()
    refs = []
    for day in (days[1], days[2]):
        response = api.post(
            "/journal",
            json=dict(
                ticker="XYZ",
                event_date=day.isoformat(),
                note="Screenshot of a print",
                category="Large print",
                source_urls=["https://example.org/tape"],
                view={},
            ),
        )
        assert response.status_code == 201, response.text
        refs.append(response.json()["id"])
    definition.update(
        event_type="journal_category",
        category="Large print",
        event_definition="Documented print",
        evidence=[dict(entry_id=refs[1], stance="conflicts")],
        exclusions=[dict(ticker="XYZ", date=days[4].isoformat(), reason="Halt")],
    )
    created = api.post("/investigations", json=definition).json()
    pin = api.get(f"/investigations/{created['id']}/pins/{created['pins'][0]['id']}").json()
    assert pin["summary"]["denominator"] is None and pin["summary"]["documented_examples"] == 2
    assert [r["group"] for r in pin["rows"]] == ["match", "match", "unknown", "excluded"]
    assert {r["stance"] for r in pin["evidence"]} == {"event", "conflicts"}
    assert pin["rows"][-1]["reason"] == "Halt"


def test_only_completed_five_minute_bars_trigger_and_repeats_are_idempotent(api, monkeypatch):
    from app.research import review as service

    stamp = datetime(2025, 4, 2, 10, tzinfo=EASTERN)
    now = stamp + timedelta(minutes=9)
    monkeypatch.setattr(service, "utc_now", lambda: now.astimezone(UTC).replace(tzinfo=None))
    from app.research import journal_bars

    monkeypatch.setattr(journal_bars, "utc_now", service.utc_now)
    points = [
        dict(
            timestamp=utc_iso(stamp + timedelta(minutes=5 * i)),
            open=v,
            high=v + 1,
            low=v - 1,
            close=v,
            volume=10,
            session="regular",
        )
        for i, v in enumerate([100, 103])
    ]
    with database.SessionLocal() as db:
        capture(db, "XYZ", "5m", "regular", points, now)
        db.commit()
        assert not db.scalar(select(func.count()).select_from(ReviewTrigger))
        now += timedelta(minutes=1)
        capture(db, "XYZ", "5m", "regular", points, now)
        db.commit()
        result = api.get("/review/candidates?origin=current").json()
        assert len(result) == 1 and result[0]["triggers"][0]["rule"] == "five_minute_move"


def test_print_frequency_requires_exact_exhaustive_scope_and_fields(api, monkeypatch, tmp_path):
    from app import config
    from app.research.collection_types import Artifact
    from app.research.source_evidence import EvidenceRow, persist_rows

    monkeypatch.setenv("HISTORY_DATA_DIR", str(tmp_path / "history"))
    config.get_settings.cache_clear()
    days, _, definition = setup_returns()
    definition.update(
        event_type="source_observation",
        event_definition="Reported prints of 1677000 shares",
        category="print",
        source="TEST-TAPE",
        venue="TEST-X",
        condition="7",
        match_fields={"size": 1677000},
    )
    dims = dict(source="TEST-TAPE", venue="TEST-X", condition="7")
    artifact = Artifact(b"fixture trade tape", "https://example.org/tape")

    def write(ds, rows):
        with database.SessionLocal() as db:
            persist_rows(
                db, dataset=ds, scope="provider-symbol:XYZ", artifact=artifact, rows=rows, ticker="XYZ"
            )
            db.commit()

    def create():
        response = api.post("/investigations", json=definition)
        assert response.status_code == 201, response.text
        inv = response.json()
        return api.get(f"/investigations/{inv['id']}/pins/{inv['pins'][0]['id']}").json()

    write(
        "print",
        [
            EvidenceRow("1", days[1], dict(**dims, size=1677000, classification="observation"), "shares"),
            EvidenceRow(
                "2", days[2], dict(**dims, size=1677000, classification="attributed_claim"), "shares"
            ),
        ],
    )
    unverified = create()
    assert unverified["summary"]["documented_examples"] == 1
    assert unverified["summary"]["denominator"] is None
    # Complete reports on another venue never establish absence on this venue.
    write(
        "manual_coverage",
        [
            EvidenceRow(
                f"other-{d}",
                d,
                dict(dataset="print", source="TEST-TAPE", venue="OTHER", condition="7"),
                "day",
            )
            for d in days[1:5]
        ],
    )
    assert create()["summary"]["denominator"] is None
    write(
        "manual_coverage",
        [EvidenceRow(f"complete-{d}", d, dict(dataset="print", **dims), "day") for d in days[1:5]],
    )
    verified = create()
    assert verified["summary"]["denominator"] == 4
    assert [r["group"] for r in verified["rows"]] == ["match", "control", "ordinary", "ordinary"]
    assert all(r["coverage_version_ids"] for r in verified["rows"])
    write("print", [EvidenceRow("3", days[3], dict(**dims, classification="observation"), "shares")])
    incomplete = create()
    assert incomplete["summary"]["denominator"] is None
    assert incomplete["rows"][2]["group"] == "unknown"
    response = api.post("/investigations", json={**definition, "match_fields": {"source": "different"}})
    assert response.status_code == 422


def test_two_same_day_examples_and_direct_conflicting_source_pin(api, monkeypatch, tmp_path):
    from app import config
    from app.research.collection_types import Artifact
    from app.research.source_evidence import EvidenceRow, persist_rows

    monkeypatch.setenv("HISTORY_DATA_DIR", str(tmp_path / "archive"))
    config.get_settings.cache_clear()
    days, _, definition = setup_returns()
    for caption in ("First print", "Second print"):
        assert (
            api.post(
                "/journal",
                json=dict(
                    ticker="XYZ", event_date=days[1].isoformat(), note=caption, category="Print", view={}
                ),
            ).status_code
            == 201
        )
    with database.SessionLocal() as db:
        row = persist_rows(
            db,
            dataset="occ_flex",
            scope="market",
            artifact=Artifact(b"example", "https://example.org/occ"),
            rows=[EvidenceRow("contract", days[1], {"open_interest": 30}, "contracts")],
        )[0]
        version = row.id
        db.commit()
    definition.update(
        event_type="journal_category",
        category="Print",
        source_evidence=[{"version_id": version, "stance": "conflicts"}],
    )
    resp = api.post("/investigations", json=definition)
    assert resp.status_code == 201, resp.text
    inv = resp.json()
    pinned = api.get(f"/investigations/{inv['id']}/pins/{inv['pins'][0]['id']}").json()
    assert (
        pinned["summary"]["documented_examples"],
        pinned["summary"]["documented_days"],
        pinned["summary"]["matches"],
    ) == (2, 1, 1)
    assert pinned["summary"]["denominator"] is None
    assert pinned["source_evidence"][0]["stance"] == "conflicts"
    assert pinned["source_versions"][0]["values"] == {"open_interest": 30}
    assert (
        api.post(
            "/investigations", json={**definition, "source_evidence": [{"version_id": version + 999}]}
        ).status_code
        == 422
    )


def test_unresolved_symbol_comparisons_identify_stock_and_benchmark_independently(api):
    days, prices, definition = setup_returns()
    inv = api.post("/investigations", json=definition).json()
    path = f"/investigations/{inv['id']}/pins"
    first = api.get(f"{path}/{inv['pins'][0]['id']}").json()
    assert first["summary"]["denominator"] == first["summary"]["unresolved_identity_rows"] == 4
    assert all(
        r["identity_status"] == r["benchmark_identity_status"] == "provider_symbol" for r in first["rows"]
    )
    assert "unverified historical listing identity" in first["summary"]["coverage_note"]

    for ticker, closes in (("XYZ", prices), ("SPY", [200 + i for i in range(len(days))])):
        response = api.post(
            f"/{ticker}/listing-aliases",
            json=dict(
                listing_key=f"XNYS:{ticker}",
                security_key=f"security:{ticker}",
                exchange="XNYS",
                start=days[0].isoformat(),
                end=days[-1].isoformat(),
                source_url=f"https://example.org/{ticker}",
            ),
        )
        assert response.status_code == 200, response.text
        seed(ticker, days, closes)
        updated = api.post(path).json()
        assert all(r["identity_status"] == "verified_listing" for r in updated["rows"])
        if ticker == "XYZ":
            assert all(r["benchmark_identity_status"] == "provider_symbol" for r in updated["rows"])
            assert updated["summary"]["unresolved_identity_rows"] == 4
        else:
            assert all(r["benchmark_identity_status"] == "verified_listing" for r in updated["rows"])
            assert updated["summary"]["unresolved_identity_rows"] == 0
    assert api.get(f"{path}/{first['id']}").json() == first


def test_known_split_excludes_mixed_price_captures_and_pins_distributions(api):
    from app.research.collection_types import Artifact
    from app.research.source_evidence import EvidenceRow, persist_rows

    first, split, dividend = sessions_between(date(2025, 1, 6), date(2025, 1, 8))
    seed("XYZ", [first], [100], retrieved=datetime(2025, 1, 6, 22, tzinfo=UTC))
    seed("XYZ", [split, dividend], [50, 51], retrieved=datetime(2025, 1, 9, tzinfo=UTC))
    seed("SPY", [first, split, dividend], [200, 201, 202])
    definition = dict(question="What price return crossed the split?", event_type="price_move",
                      event_definition="5% change in quoted closes", tickers=["XYZ"], benchmark="SPY",
                      start=str(split), end=str(split), horizon_sessions=1)
    with database.SessionLocal.begin() as db:
        versions = persist_rows(db, dataset="corporate_actions", scope="provider-symbol:XYZ", ticker="XYZ",
            artifact=Artifact(b"action fixture","https://example.org/split-and-dividend"),
            rows=[EvidenceRow("split", split, {"kind":"splits","numerator":2,"denominator":1}, "split ratio"),
                  EvidenceRow("dividend", dividend, {"kind":"dividends","amount":1}, "USD per share")])
        ids = [r.id for r in versions]
    inv = api.post("/investigations", json=definition).json()
    pins = f"/investigations/{inv['id']}/pins"
    original = api.get(f"{pins}/{inv['pins'][0]['id']}").json()
    row, = original["rows"]
    assert row["group"] == "excluded" and "share basis" in row["reason"]
    assert row["action_version_ids"] == ids
    assert {r["id"] for r in original["source_versions"]} == set(ids)
    # A historical price restated on the post-split share basis permits the comparison.
    seed("XYZ", [first], [50])
    updated = api.post(pins).json()["rows"][0]
    assert updated["move_pct"] == 0
    assert updated["forward_return_pct"] == pytest.approx(2)
    assert api.get(f"{pins}/{original['id']}").json() == original
