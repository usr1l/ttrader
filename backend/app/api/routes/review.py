"""Local review, reproducible investigations and weekly reporting."""

import csv
from datetime import UTC, date, datetime, time, timedelta
from io import StringIO
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.data.market_sessions import EASTERN
from app.database import get_db
from app.market_structure.parsers import symbol
from app.models.journal import JournalBar, JournalEntry, JournalRevision
from app.models.review import ComparisonPin, Investigation, ReviewCandidate, ReviewDecision
from app.models.review_schemas import Decision, InvestigationDefinition, Origin, Rules, Status
from app.research.investigations import comparison, investigation_view, pin_view
from app.research.journal_bars import archived, bar_response
from app.research.review import change_rules, decide, render_candidates, rules, scan_candidates

router = APIRouter()


def ticker_value(value: str) -> str:
    try:
        return symbol(value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/review/rules")
def get_rules(db: Session = Depends(get_db)):
    return rules(db)


@router.put("/review/rules")
def put_rules(body: Rules, db: Session = Depends(get_db)):
    return change_rules(db, body)


@router.get("/review/bars/{version_id}")
def review_input(version_id: int, db: Session = Depends(get_db)):
    bar = db.get(JournalBar, version_id)
    if bar is None:
        raise HTTPException(404, "Input bar version does not exist")
    return bar_response(bar, bar.observation["source_ticker"])


@router.post("/review/rescan")
def rescan(ticker: str, db: Session = Depends(get_db)):
    ticker = ticker_value(ticker)
    for interval, session in (("1d", "regular"), ("5m", "regular"), ("5m", "extended")):
        series = archived(db, ticker, interval, session, None, None)
        scan_candidates(db, series, {r.id for r in series}, utc_now(), "historical")
    db.commit()
    return {"ticker": ticker, "rule_version": rules(db).version}


@router.get("/review/candidates")
def candidates(
    ticker: str | None = None,
    origin: Origin | None = None,
    status: Status | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    query = select(ReviewCandidate)
    if ticker:
        query = query.where(ReviewCandidate.ticker == ticker_value(ticker))
    if origin:
        query = query.where(ReviewCandidate.origin == origin)
    if status:
        query = query.where(ReviewCandidate.status == status)
    rows = db.scalars(
        query.order_by(ReviewCandidate.event_date.desc(), ReviewCandidate.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return render_candidates(db, rows)


@router.patch("/review/candidates/{candidate_id}")
def decision(candidate_id: int, body: Decision, db: Session = Depends(get_db)):
    return decide(db, candidate_id, body)


@router.get("/review/digest")
def digest(end: date | None = None, ticker: str | None = None, db: Session = Depends(get_db)):
    end = end or datetime.now(EASTERN).date()
    start = end - timedelta(days=6)
    a, b = (
        datetime.combine(d, time.min, tzinfo=EASTERN).astimezone(UTC).replace(tzinfo=None)
        for d in (start, end + timedelta(days=1))
    )
    ticker = ticker_value(ticker) if ticker else None
    episodes = select(ReviewCandidate.id, ReviewCandidate.origin).where(
        ReviewCandidate.created_at >= a, ReviewCandidate.created_at < b
    )
    decisions = (
        select(ReviewDecision)
        .join(ReviewCandidate)
        .where(ReviewDecision.decided_at >= a, ReviewDecision.decided_at < b)
    )
    entries = (
        select(JournalEntry.id, JournalRevision.details)
        .join(JournalRevision)
        .where(JournalEntry.created_at >= a, JournalEntry.created_at < b, JournalRevision.revision == 1)
    )
    if ticker:
        episodes = episodes.where(ReviewCandidate.ticker == ticker)
        decisions = decisions.where(ReviewCandidate.ticker == ticker)
    episode_rows = list(db.execute(episodes))
    activity = list(db.scalars(decisions))
    journal_ids = [
        entry_id
        for entry_id, details in db.execute(entries)
        if not ticker
        or details["ticker"] == ticker
        or details["scope"] == "market"
        or ticker in details["related_tickers"]
    ]
    investigations = [
        r.id
        for r in db.scalars(
            select(Investigation).where(Investigation.created_at >= a, Investigation.created_at < b)
        )
        if not ticker or ticker in r.definition["tickers"]
    ]
    return dict(
        start=start,
        end=end,
        new_candidates=sum(r.origin == "current" for r in episode_rows),
        historical_candidates=sum(r.origin == "historical" for r in episode_rows),
        accepted=len({d.candidate_id for d in activity if d.status == "accepted"}),
        dismissed=len({d.candidate_id for d in activity if d.status == "dismissed"}),
        journal_entries=len(journal_ids),
        investigations=len(investigations),
        candidate_ids=[r.id for r in episode_rows],
        journal_entry_ids=journal_ids,
        investigation_ids=investigations,
    )


def get_investigation(db, inv_id):
    inv = db.get(Investigation, inv_id)
    if not inv:
        raise HTTPException(404, "Investigation does not exist")
    return inv


def find_pin(db, inv_id, pin_id):
    inv = get_investigation(db, inv_id)
    pinned = db.get(ComparisonPin, pin_id)
    if not pinned or pinned.investigation_id != inv_id:
        raise HTTPException(404, "Pin does not belong to this investigation")
    return pin_view(inv, pinned)


@router.post("/investigations", status_code=201)
def new_investigation(body: InvestigationDefinition, db: Session = Depends(get_db)):
    db.execute(text("BEGIN"))  # consistent SQLite read snapshot across instruments and datasets
    snapshot = comparison(db, body)
    db.commit()
    inv = Investigation(created_at=utc_now(), definition=body.model_dump(mode="json"))
    db.add(inv)
    db.flush()
    db.add(ComparisonPin(investigation_id=inv.id, created_at=utc_now(), **snapshot))
    db.commit()
    return investigation_view(db, inv)


@router.get("/investigations")
def investigations(
    offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=1000), db: Session = Depends(get_db)
):
    rows = db.scalars(select(Investigation).order_by(Investigation.id.desc()).offset(offset).limit(limit))
    return [investigation_view(db, r) for r in rows]


@router.get("/investigations/{inv_id}")
def investigation(inv_id: int, db: Session = Depends(get_db)):
    return investigation_view(db, get_investigation(db, inv_id))


@router.post("/investigations/{inv_id}/pins", status_code=201)
def pin(inv_id: int, db: Session = Depends(get_db)):
    db.execute(text("BEGIN"))
    inv = get_investigation(db, inv_id)
    snapshot = comparison(db, InvestigationDefinition.model_validate(inv.definition))
    db.commit()  # release the read snapshot before the brief pin insert
    pinned = ComparisonPin(investigation_id=inv_id, created_at=utc_now(), **snapshot)
    db.add(pinned)
    db.commit()
    return pin_view(inv, pinned)


@router.get("/investigations/{inv_id}/pins/{pin_id}")
def read_pin(inv_id: int, pin_id: int, db: Session = Depends(get_db)):
    return find_pin(db, inv_id, pin_id)


@router.get("/investigations/{inv_id}/pins/{pin_id}/export")
def export_pin(
    inv_id: int, pin_id: int, format: Literal["csv", "json"] = "json", db: Session = Depends(get_db)
):
    data = find_pin(db, inv_id, pin_id)
    headers = {"Content-Disposition": f'attachment; filename="investigation-{inv_id}-pin-{pin_id}.{format}"'}
    if format == "json":
        return Response(
            json.dumps(data, ensure_ascii=False, allow_nan=False),
            media_type="application/json",
            headers=headers,
        )
    output = StringIO()
    columns = [
        "record_type",
        "pin_id",
        "ticker",
        "date",
        "group",
        "move_pct",
        "forward_return_pct",
        "benchmark_return_pct",
        "reason",
        "record_json",
    ]
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    records = [
        ("pin", {k: data[k] for k in ("id", "investigation_id", "created_at", "definition", "summary")})
    ]
    for field in ("rows", "bar_versions", "source_versions", "evidence", "source_evidence"):
        records.extend((field, record) for record in data[field])
    for kind, record in records:
        plain = {k: record.get(k) for k in columns[2:-1]}
        # Preserve the exact original value inside JSON, including spreadsheet formula-like text.
        for k, value in plain.items():
            if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
                plain[k] = "'" + value
        writer.writerow(
            dict(record_type=kind, pin_id=pin_id, **plain, record_json=json.dumps(record, ensure_ascii=False))
        )
    return Response(output.getvalue(), media_type="text/csv", headers=headers)
