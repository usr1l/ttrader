from __future__ import annotations

from datetime import UTC, date, datetime
from hashlib import sha256
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import AwareDatetime
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.logging import get_logger
from app.common.time import utc_now
from app.data.factory import get_data_provider
from app.database import get_db
from app.market_structure.parsers import symbol
from app.models.journal import JournalBlob, JournalListing
from app.models.journal_schemas import (
    AliasEvidence, EntryResponse, INTRADAY, Interval, JournalCandles, JournalDraft, JournalEdit, Period, SessionMode,
    TrackedItem, TrackingRequest,
)
from app.research.journal import find_revision, render_entry, save, timeline
from app.research.journal_bars import (
    IDENTITY, archived, bar_response, capture, parse_provider_bars,
    requested_period, select_window, utc_iso, volume_evidence,
)
from app.research.journal_identity import aliases_for, assign, ensure_listing, observation_day

router = APIRouter()
log = get_logger("research.journal")


def valid_symbol(ticker: str) -> str:
    try:
        return symbol(ticker)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/tracked", response_model=list[TrackedItem])
def tracked(db: Session = Depends(get_db)):
    rows = db.scalars(select(JournalListing).where(JournalListing.enrolled_at.is_not(None)).order_by(JournalListing.ticker))
    return [dict(ticker=row.ticker, active=row.tracked) for row in rows]


@router.put("/tracked/{ticker}", response_model=TrackedItem)
def set_tracking(ticker: str, request: TrackingRequest, db: Session = Depends(get_db)):
    from app.research.collection_planner import plan_tracking
    from app.research.collection_queue import change_tracking
    listing = ensure_listing(db, valid_symbol(ticker))
    change_tracking(db, listing.ticker, request.active)
    if request.active:
        try:
            plan_tracking(db, listing.ticker, listing_date=request.listing_date,
                          listing_source=str(request.listing_source) if request.listing_source else None)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    if listing.enrolled_at is None and request.active:
        listing.enrolled_at = utc_now()
    listing.tracked = request.active
    result = dict(ticker=listing.ticker, active=listing.tracked)
    db.commit()
    return result


def alias_response(db: Session, alias) -> dict:
    listing = db.get(JournalListing, alias.listing_id)
    return dict(ticker=alias.ticker, listing_id=listing.id, listing_key=listing.stream_key.removeprefix("listing:"),
                security_key=listing.security_key, exchange=listing.exchange, share_class=listing.share_class,
                start=alias.start, end=alias.end, recorded_at=utc_iso(alias.recorded_at), source_url=alias.source_url)


@router.get("/{ticker}/listing-aliases")
def list_aliases(ticker: str, as_of: AwareDatetime | None = None, db: Session = Depends(get_db)):
    return [alias_response(db, alias) for alias in aliases_for(db, valid_symbol(ticker), as_of)]


@router.post("/{ticker}/listing-aliases")
def register_alias(ticker: str, evidence: AliasEvidence, db: Session = Depends(get_db)):
    alias = assign(db, valid_symbol(ticker), evidence)
    response = alias_response(db, alias)
    db.commit()
    return response


@router.get("/{ticker}/candles", response_model=JournalCandles)
async def candles(ticker: str, period: Period = "1y", interval: Interval = "1d", session: SessionMode = "regular",
                  start: date | None = None, end: date | None = None, as_of: AwareDatetime | None = None,
                  listing_id: int | None = Query(None, gt=0), db: Session = Depends(get_db)):
    ticker = valid_symbol(ticker)
    if start and end and start > end:
        raise HTTPException(422, "Start must precede end")
    if session == "extended" and interval not in INTRADAY:
        raise HTTPException(422, "Extended sessions require an intraday interval")
    notes = []
    rows = None
    if as_of is None:
        provider = get_data_provider()
        fetch_period = requested_period(period, interval, session, bool(start or end))
        try:
            if session == "extended":
                history = await provider.get_session_history(ticker, fetch_period, interval)
                if history.ticker.upper() != ticker:
                    raise ValueError("Provider returned another ticker")
                incoming = [dict(**c.model_dump(exclude={"timestamp", "volume"}), timestamp=utc_iso(c.timestamp),
                                 **volume_evidence(c.volume, history.zero_volume_ambiguous)) for c in history.candles]
                retrieved = history.retrieved_at
                notes.extend(history.notes)
            else:
                frame = await provider.get_history(ticker, fetch_period, "1d" if interval == "5d" else interval)
                incoming, skipped = parse_provider_bars(frame, interval)
                if skipped:
                    notes.append(f"Skipped {skipped} incomplete or invalid provider bars.")
                if interval == "5d" and skipped:
                    raise ValueError("Incomplete daily source prevents five-day aggregation")
                retrieved = frame.attrs.get("retrieved_at", utc_now())
        except Exception as exc:
            log.warning("journal.candles.provider_failure", ticker=ticker, interval=interval, error=str(exc))
            notes.append("Provider history unavailable. Showing previously captured bars where available.")
            incoming = []
        if incoming:
            eligible = [p for p in incoming if p["timestamp"] <= utc_iso(retrieved)]
            if len(eligible) != len(incoming):
                notes.append("Skipped provider timestamps later than retrieval.")
            incoming = eligible
        if incoming:
            captured = capture(db, ticker, interval, session, incoming, retrieved)
            if listing_id is not None or period == "max":
                captured = archived(db, ticker, interval, session, None, listing_id)
            if start or end or period == "max" or interval == "5d" or listing_id is not None:
                rows = select_window(captured, start, end, period, datetime.now(UTC))
            else:
                observed_times = {p["timestamp"] for p in incoming}
                rows = [r for r in captured if r.timestamp in observed_times]
            data = [bar_response(r, ticker) for r in rows]
            db.commit()
        elif not notes:
            notes.append("Provider returned no observations. Showing previously captured bars where available.")
    else:
        notes.append("Availability uses the first local capture of each revision. Earlier publication is unverified.")
    if rows is None:
        stored = archived(db, ticker, interval, session, as_of, listing_id)
        rows = select_window(stored, start, end, period, as_of or datetime.now(UTC))
        data = [bar_response(r, ticker) for r in rows]
    if not rows:
        notes.append("No archived bars cover this selection.")
    elif start or end:
        first = observation_day(rows[0].timestamp)
        last = observation_day(rows[-1].timestamp)
        notes.append(f"Observed range {first} to {last}. Internal coverage is unverified.")
    if any(row["identity_source"] is None for row in data):
        notes.append(IDENTITY + ".")
    return dict(ticker=ticker, candles=data, notes=notes)


@router.post("/journal", response_model=EntryResponse, status_code=201)
def new_entry(draft: JournalDraft, db: Session = Depends(get_db)):
    return save(db, draft)


@router.put("/journal/{entry_id}", response_model=EntryResponse)
def edit_entry(entry_id: int, draft: JournalEdit, db: Session = Depends(get_db)):
    return save(db, draft, entry_id)


@router.get("/journal", response_model=list[EntryResponse])
def entries(ticker: str | None = None, as_of: AwareDatetime | None = None, offset: int = Query(0, ge=0),
            limit: int = Query(200, ge=1, le=1000), db: Session = Depends(get_db)):
    return timeline(db, valid_symbol(ticker) if ticker else None, as_of, offset, limit)


@router.get("/journal/{entry_id}", response_model=EntryResponse)
def entry(entry_id: int, revision: int | None = Query(None, ge=1), as_of: AwareDatetime | None = None,
          db: Session = Depends(get_db)):
    row, note = find_revision(db, entry_id, revision, as_of)
    return render_entry(db, row, note, as_of)


@router.get("/journal/{entry_id}/attachments/{checksum}")
def download(entry_id: int, checksum: str, revision: int | None = Query(None, ge=1),
             as_of: AwareDatetime | None = None, db: Session = Depends(get_db)):
    _, note = find_revision(db, entry_id, revision, as_of)
    attachment = next((a for a in note.attachments if a["sha256"] == checksum), None)
    blob = db.get(JournalBlob, checksum) if attachment else None
    if blob is None:
        raise HTTPException(404, "Attachment is unavailable on this revision")
    if sha256(blob.content).hexdigest() != checksum:
        raise HTTPException(500, "Stored attachment checksum verification failed")
    return Response(blob.content, media_type="application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(attachment['filename'], safe='')}",
        "X-Content-Type-Options": "nosniff",
    })
