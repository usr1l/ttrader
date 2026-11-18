"""Transactional journal saves and revision-aware reads."""
from __future__ import annotations

from base64 import b64decode
from binascii import Error as Base64Error
from datetime import UTC, datetime
from hashlib import sha256
import json

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.config import get_settings
from app.models.journal import JournalBar, JournalBlob, JournalEntry, JournalListing, JournalRevision
from app.models.journal_schemas import JournalDraft, JournalEdit, MAX_ATTACHMENT_BYTES
from app.research.journal_bars import bar_response, utc_iso
from app.research.journal_identity import alias_on, aliases_for, ensure_listing, observation_day


def persist_uploads(db: Session, draft: JournalDraft) -> list[dict]:
    items = []
    for upload in draft.attachments or []:
        try:
            data = b64decode(upload.content_base64, validate=True)
        except (Base64Error, ValueError) as exc:
            raise HTTPException(422, "Invalid base64 attachment") from exc
        if len(data) > MAX_ATTACHMENT_BYTES:
            raise HTTPException(413, "Each attachment must be at most 8 MiB")
        digest = sha256(data).hexdigest()
        db.execute(insert(JournalBlob).values(sha256=digest, content=data)
                   .on_conflict_do_nothing(index_elements=["sha256"]))
        items.append(dict(filename=upload.filename, sha256=digest, size=len(data)))
    return items


def save(db: Session, draft: JournalDraft, entry_id: int | None = None, *, commit: bool = True) -> dict:
    listing = ensure_listing(db, draft.ticker)
    request_id = str(draft.request_id) if draft.request_id and entry_id is None else None
    request_digest = None
    if request_id:
        payload = draft.model_dump(mode="json", by_alias=True, exclude={"request_id"})
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        request_digest = sha256(encoded).hexdigest()
        prior = db.scalar(select(JournalEntry).where(JournalEntry.request_id == request_id))
        if prior:
            if prior.request_digest != request_digest:
                raise HTTPException(409, "Request ID already belongs to a different observation")
            return render_entry(db, prior, db.get(JournalRevision, (prior.id, 1)))
    bar = db.get(JournalBar, draft.bar_version_id) if draft.bar_version_id else None
    if draft.bar_version_id and not bar:
        raise HTTPException(422, "Selected bar version does not exist")
    if bar:
        if bar.observation.get("source_ticker") != draft.ticker:
            raise HTTPException(422, "Selected bar does not belong to the supplied ticker")
        listing = db.get(JournalListing, bar.listing_id)
    else:
        event_day = draft.event_date or observation_day(draft.event_at.isoformat())
        matched = alias_on(aliases_for(db, draft.ticker, draft.view.as_of), event_day)
        if matched:
            listing = db.get(JournalListing, matched.listing_id)
    existing = db.get(JournalEntry, entry_id) if entry_id is not None else None
    if entry_id is not None:
        if not existing:
            raise HTTPException(404, "Journal entry does not exist")
        prior_note = db.get(JournalRevision, (existing.id, existing.revision))
        if prior_note.details["ticker"] != draft.ticker:
            raise HTTPException(422, "Primary ticker cannot change on edit")
        if not bar:
            # A later alias assignment must not change an earlier note's identity.
            listing = db.get(JournalListing, existing.listing_id)
    if draft.view.listing_id is not None and draft.view.listing_id != listing.id:
        raise HTTPException(422, "Selected listing does not match the saved chart")
    if bar and (draft.view.interval != bar.interval
                or draft.view.session != bar.session_mode):
        raise HTTPException(422, "Selected bar does not match the ticker, interval and session view")
    if bar and draft.view.as_of and (bar.first_seen_at > draft.view.as_of.astimezone(UTC).replace(tzinfo=None)
                                        or bar.timestamp > utc_iso(draft.view.as_of)):
        raise HTTPException(422, "Selected bar was first seen after the chart cutoff")
    now = utc_now()
    previous = None
    if entry_id is None:
        entry = JournalEntry(listing_id=listing.id, revision=1, created_at=now,
                             request_id=request_id, request_digest=request_digest)
        db.add(entry)
        db.flush()
    else:
        entry = existing
        if entry.listing_id != listing.id:
            raise HTTPException(422, "Primary ticker cannot change on edit")
        assert isinstance(draft, JournalEdit)
        previous = prior_note
        changed = db.execute(update(JournalEntry).where(JournalEntry.id == entry_id,
                             JournalEntry.revision == draft.expected_revision)
                             .values(revision=draft.expected_revision + 1))
        if changed.rowcount != 1:
            raise HTTPException(409, "Journal entry changed since it was opened")
    attachments = (previous.attachments if previous and draft.attachments is None else persist_uploads(db, draft))
    details = draft.model_dump(mode="json", by_alias=True,
                               exclude={"bar_version_id", "attachments", "expected_revision", "request_id"})
    if not (details["event_date"] or details["event_at"]):
        details["event_at"] = bar.timestamp
    current = JournalRevision(entry_id=entry.id, revision=entry.revision,
                              bar_version_id=bar.id if bar else None, edited_at=now,
                              details=details, attachments=attachments)
    db.add(current)
    db.flush()
    result = render_entry(db, entry, current)
    if commit:
        db.commit()
    return result


def render_entry(db: Session, entry: JournalEntry, note: JournalRevision, as_of: datetime | None = None) -> dict:
    saved_bar = db.get(JournalBar, note.bar_version_id) if note.bar_version_id else None
    latest = None
    ticker = note.details["ticker"]
    if saved_bar:
        query = select(JournalBar).where(
            JournalBar.listing_id == saved_bar.listing_id, JournalBar.interval == saved_bar.interval,
            JournalBar.session_mode == saved_bar.session_mode, JournalBar.timestamp == saved_bar.timestamp,
        )
        if as_of:
            query = query.where(JournalBar.first_seen_at <= as_of.astimezone(UTC).replace(tzinfo=None))
        latest = db.scalar(query.order_by(JournalBar.revision.desc()).limit(1))
    prefix = get_settings().api_prefix
    files = [{**a, "url": f"{prefix}/research/journal/{entry.id}/attachments/{a['sha256']}?revision={note.revision}"}
             for a in note.attachments]
    return dict(**note.details, id=entry.id, listing_id=entry.listing_id, revision=note.revision,
                created_at=utc_iso(entry.created_at), edited_at=utc_iso(note.edited_at),
                saved_bar=bar_response(saved_bar, ticker) if saved_bar else None,
                latest_bar=bar_response(latest, ticker) if latest else None,
                attachments=files)


def find_revision(db: Session, entry_id: int, revision: int | None, as_of: datetime | None):
    entry = db.get(JournalEntry, entry_id)
    query = select(JournalRevision).where(JournalRevision.entry_id == entry_id)
    if revision is not None:
        query = query.where(JournalRevision.revision == revision)
    if as_of is not None:
        query = query.where(JournalRevision.edited_at <= as_of.astimezone(UTC).replace(tzinfo=None))
    note = db.scalar(query.order_by(JournalRevision.revision.desc()).limit(1)) if entry else None
    if not note:
        raise HTTPException(404, "Journal entry revision is unavailable")
    return entry, note


def timeline(db: Session, ticker: str | None, as_of: datetime | None, offset: int, limit: int) -> list[dict]:
    versions = select(JournalRevision.entry_id, func.max(JournalRevision.revision).label("rev"))
    if as_of is not None:
        versions = versions.where(JournalRevision.edited_at <= as_of.astimezone(UTC).replace(tzinfo=None))
    latest = versions.group_by(JournalRevision.entry_id).subquery()
    query = select(JournalEntry, JournalRevision).join(latest, latest.c.entry_id == JournalEntry.id).join(
        JournalRevision, (latest.c.entry_id == JournalRevision.entry_id) & (latest.c.rev == JournalRevision.revision)
    )
    details = JournalRevision.details
    if ticker:
        related = func.json_each(details["related_tickers"]).table_valued("value")
        query = query.where((details["ticker"].as_string() == ticker) | (details["scope"].as_string() == "market")
                            | select(related.c.value).where(related.c.value == ticker).exists())
    # Dates are calendar labels; exact announcement times retain the supplied offset.
    sort_time = func.julianday(func.coalesce(details["event_at"].as_string(), details["event_date"].as_string()))
    rows = db.execute(query.order_by(sort_time.desc(), JournalEntry.id.desc()).offset(offset).limit(limit))
    return [render_entry(db, entry, note, as_of) for entry, note in rows]
