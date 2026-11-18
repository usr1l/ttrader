import base64
from datetime import date
from io import BytesIO

from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import func, select

from app import database
from app.api.routes import manual_imports, source_evidence
from app.models.source_evidence import SourceEvidence
from app.research.manual_imports import covered_days
from app.research.source_evidence import source_versions


def client():
    app = FastAPI()
    app.include_router(manual_imports.router)
    app.include_router(source_evidence.router)
    return TestClient(app)


def upload(raw, filename="sample.csv", **fields):
    return dict(ticker="BRK.B", dataset="print", source="Fixture exchange", unit="shares",
                classification="observation", venue="test venue", condition="test condition",
                source_url="https://example.org/report", filename=filename,
                content_base64=base64.b64encode(raw).decode(), **fields)


def preview(api, file):
    response = api.post("/imports/preview", json=file)
    assert response.status_code == 200, response.text
    return response.json()


def confirm(api, file, data, expected=200):
    response = api.post("/imports/confirm", json={**file, "preview_token": data["preview_token"]})
    assert response.status_code == expected, response.text


HEADER = b"id,date,size,description\n"
A = b"01,2024-05-01,1677000,001\n"
B = b"02,2024-05-01,1677000,Second example\n"
DATES = dict(start="2024-05-01", end="2024-05-02", venue="test venue", condition="test condition")


def evidence():
    with database.SessionLocal() as db:
        return source_versions(db, dataset="print", ticker="BRK.B")


def test_preview_confirm_duplicate_and_exact_scope_withdrawal():
    api = client()
    file = upload(HEADER + A + B)
    p = preview(api, file)
    assert p["counts"] == {"add": 2} and p["preview"][0]["values"]["description"] == "001"
    assert evidence() == []
    confirm(api, file, p)
    confirm(api, file, p)
    current = evidence()
    assert len(current) == 2 and {r["values"]["record_id"] for r in current} == {"01", "02"}
    raw = api.get(f"/source-evidence/version/{current[0]['id']}/artifact")
    assert raw.status_code == 200 and raw.content == HEADER + A + B
    assert preview(api, file)["counts"] == {"duplicate": 2}
    def coverage(venue):
        with database.SessionLocal() as db:
            return covered_days(db, "BRK.B", "print", source="Fixture exchange", venue=venue, condition="test condition")
    assert coverage("test venue") == {}
    complete = upload(HEADER + A, coverage=DATES)
    revised = preview(api, complete)
    assert revised["counts"]["withdraw"] == 1
    confirm(api, complete, revised)
    assert set(coverage("test venue")) == {date(2024, 5, 1), date(2024, 5, 2)}
    assert coverage("other venue") == {}
    assert sorted(r["status"] for r in evidence()) == ["reported", "withdrawn"]


def test_revisions_reject_stale_confirmation_and_invalid_batch_is_atomic():
    api = client()
    file = upload(HEADER + A)
    confirm(api, file, preview(api, file))
    original = evidence()[0]
    def correction(size):
        return upload(HEADER + A.replace(b"1677000", size))
    first, second = correction(b"1700000"), correction(b"1800000")
    old_proposal = preview(api, second)
    confirm(api, first, preview(api, first))
    confirm(api, second, old_proposal, expected=409)
    assert evidence()[0]["values"]["size"] == 1700000
    with database.SessionLocal() as db:
        old = source_versions(db, version_id=original["id"])[0]
        assert old["values"]["size"] == 1677000 and old["revision"] == 1
    bad = upload(HEADER + B + b"03,nodate,42,invalid\n")
    failed = preview(api, bad)
    assert failed["error_count"] == 1 and failed["errors"][0]["line"] == 3
    confirm(api, bad, failed, expected=422)
    assert len(evidence()) == 1
    claim = {**file, "classification": "hypothesis"}
    confirm(api, claim, preview(api, claim))
    assert {r["values"]["classification"] for r in evidence()} == {"hypothesis", "observation"}


def test_workbook_mapping_timestamp_precision_and_formula_check():
    api = client()
    def workbook(amount):
        book = Workbook()
        sheet = book.active
        sheet.append(["When", "Amount", "Provider ID"])
        sheet.append(["2024-05-01T18:20:00-04:00", amount, "0123"])
        buf = BytesIO()
        book.save(buf)
        return upload(buf.getvalue(), "report.xlsx", mapping={"timestamp":"When", "size":"Amount", "id":"Provider ID"})
    file = workbook(2800)
    p = preview(api, file)
    assert p["preview"][0]["values"]["timestamp"] == "2024-05-01T18:20:00-04:00"
    confirm(api, file, p)
    for broken in (workbook("=1+2"), upload(b"bad xlsx", "bad.xlsx")):
        assert api.post("/imports/preview", json=broken).status_code == 422
    ambiguous = upload(b"timestamp,size\n2024-05-01T18:20:00,100\n")
    assert "UTC offset" in preview(api, ambiguous)["errors"][0]["message"]
    with database.SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(SourceEvidence)) == 1
