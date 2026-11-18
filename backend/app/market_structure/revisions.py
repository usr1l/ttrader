"""Append-only public-source observations and compatibility projections."""
from __future__ import annotations

import hashlib
import os
import tempfile
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.config import get_settings
from app.models.market_structure import (
    FailBalance, ResearchImport, ResearchRelease, ResearchRowVersion, ShortInterest, ShortSaleVolume,
)

DATASETS = {
    "short_interest": (ShortInterest, "settlement_date"),
    "short_volume": (ShortSaleVolume, "trade_date"),
    "fails": (FailBalance, "settlement_date"),
}
Key = tuple[date, str]


def archive_artifact(raw: bytes, checksum: str) -> Path:
    directory = Path(get_settings().history_data_path) / "research_sources"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / checksum
    if path.exists():
        if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
            raise ValueError("Archived source checksum mismatch")
        return path
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
        tmp = Path(temp.name)
        try:
            temp.write(raw)
            temp.flush()
            os.fsync(temp.fileno())
            os.replace(tmp, path)
            parent = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(parent)
            finally:
                os.close(parent)
        finally:
            tmp.unlink(missing_ok=True)
    return path


def cutoff_utc(cutoff: datetime) -> datetime:
    if cutoff.tzinfo is None:
        raise ValueError("A publication cutoff requires an explicit timezone")
    return cutoff.astimezone(UTC).replace(tzinfo=None)


def version_query(ticker: str, dataset: str, cutoff: datetime | None = None):
    stmt = (select(ResearchRowVersion, ResearchRelease, ResearchImport)
            .join(ResearchRelease, ResearchRelease.id == ResearchRowVersion.release_id)
            .join(ResearchImport, ResearchImport.id == ResearchRelease.import_id)
            .where(ResearchImport.ticker == ticker, ResearchImport.dataset == dataset))
    if cutoff is not None:
        stmt = stmt.where(ResearchRelease.observed_at <= cutoff_utc(cutoff))
    return stmt.order_by(ResearchRelease.observed_at, ResearchRelease.id, ResearchRowVersion.id)


def active_versions(history):
    # Each URL represents one publisher/file. Withdrawing one file's assertion
    # exposes the most recent surviving assertion from an overlapping file.
    by_source = {}
    for version, release, artifact in history:
        key = (version.measurement_date, version.cusip, artifact.source_url)
        if version.values is None:
            by_source.pop(key, None)
        else:
            by_source[key] = (version, release, artifact)
    result = {}
    for (day, cusip, _url), record in by_source.items():
        previous = result.get((day, cusip))
        if previous is None or (previous[1].observed_at, previous[1].id) < (record[1].observed_at, record[1].id):
            result[(day, cusip)] = record
    return result


def _artifact(db: Session, ticker: str, dataset: str, url: str, checksum: str,
              status: str, now: datetime) -> ResearchImport:
    # The insert acquires SQLite's writer lock before inspecting the last
    # release. Concurrent duplicate imports cannot both create a new version.
    identity = dict(ticker=ticker, dataset=dataset, source_url=url, checksum=checksum)
    db.execute(insert(ResearchImport).values(**identity, status=status, first_seen_at=now,
                                             retrieved_at=now, row_count=0).on_conflict_do_nothing())
    return db.scalars(select(ResearchImport).filter_by(**identity)
                      .execution_options(populate_existing=True)).one()


def record_error(db: Session, ticker: str, dataset: str, url: str, error: str) -> dict:
    db.rollback()
    item = _artifact(db, ticker, dataset, url, "", "error", utc_now())
    now = utc_now()
    item.error = error[:512]
    item.retrieved_at = now
    db.add(ResearchRelease(import_id=item.id, observed_at=now, status="error", error=item.error))
    db.commit()
    return {"dataset": dataset, "status": "error", "error": item.error, "source_url": url}


def _apply_latest(db: Session, ticker: str, dataset: str, changed: dict[Key, dict | None]) -> None:
    if not changed:
        return
    model, date_field = DATASETS[dataset]
    start, end = min(changed)[0], max(changed)[0]
    # Keep the legacy tables in the same transaction as their source versions.
    existing = {(getattr(row, date_field), getattr(row, "cusip", "")): row
                for row in db.scalars(select(model).where(model.ticker == ticker,
                                      getattr(model, date_field).between(start, end)))}
    history = db.execute(version_query(ticker, dataset).where(
        ResearchRowVersion.measurement_date.between(start, end)))
    active = active_versions(history)
    for key in changed:
        current = existing.get(key)
        if key not in active:
            if current is not None:
                db.delete(current)
            continue
        version, _, artifact = active[key]
        if current is None:
            current = model(ticker=ticker, **{date_field: key[0]})
            if dataset == "fails":
                current.cusip = key[1]
            db.add(current)
        for field, value in version.values.items():
            setattr(current, field, value)
        current.import_id = artifact.id


def _normalized_values(rows: list[dict], ticker: str, date_field: str) -> dict[Key, dict | None]:
    values = {}
    for row in rows:
        key = (row[date_field], row.get("cusip", ""))
        if row["ticker"] != ticker or key in values:
            raise ValueError("Duplicate or mismatched normalized security")
        values[key] = {k: str(v) if isinstance(v, Decimal) else v for k, v in row.items()
                       if k not in {"ticker", date_field, "cusip"}}
    return values


def _snapshot_rows(db, release, values):
    rows = [ResearchRowVersion(release_id=release.id, measurement_date=day, cusip=cusip, values=payload)
            for (day, cusip), payload in values.items()]
    db.add_all(rows)
    db.flush()
    return rows


def _reconcile_later_receipts(db, source, snapshot, values, mirrored):
    """Complete any later receipt whose meaning changed after a delayed import."""
    later = source.where(ResearchRelease.observed_at > snapshot.observed_at,
                         ResearchRelease.status != "error").order_by(ResearchRelease.observed_at, ResearchRelease.id)
    following = db.scalar(later.limit(1))
    if not following:
        return
    if following.status == "unchanged" and following.import_id != snapshot.import_id:
        # This confirmation was originally redundant. It now records a return
        # to previously observed bytes after the newly discovered correction.
        template = db.scalar(source.where(ResearchRelease.import_id == following.import_id,
                             ResearchRelease.observed_at <= following.observed_at,
                             ResearchRelease.status.notin_(("error", "unchanged")))
                             .order_by(ResearchRelease.observed_at.desc(), ResearchRelease.id.desc()).limit(1))
        if template:
            following.status = template.status
            following.full_replacement = template.full_replacement
            following.verified_days = template.verified_days
            restored = {(r.measurement_date, r.cusip): r.values for r in db.scalars(
                select(ResearchRowVersion).where(ResearchRowVersion.release_id == template.id,
                                                  ResearchRowVersion.values.is_not(None)))}
            mirrors = _snapshot_rows(db, following, restored)
            mirrored.append((following, mirrors))
            values.update({key: value for key, value in restored.items() if key not in values})

    complete = db.scalar(later.where(ResearchRelease.full_replacement).limit(1))
    if complete:
        stored = set(db.execute(select(ResearchRowVersion.measurement_date, ResearchRowVersion.cusip)
                                .where(ResearchRowVersion.release_id == complete.id)).tuples())
        omitted = {key: None for key, value in values.items() if value is not None and key not in stored}
        if omitted:
            mirrored.append((complete, _snapshot_rows(db, complete, omitted)))


def ingest(
    db: Session, ticker: str, dataset: str, url: str, raw: bytes, rows: list[dict],
    coverage: tuple[date, date] | None = None, *, manual: bool = False,
    verified_days: tuple[date, ...] = (), commit: bool = True, retrieved_at: datetime | None = None,
    replace_complete: bool = True, mirrored_releases: list | None = None,
) -> dict:
    _, date_field = DATASETS[dataset]
    values = _normalized_values(rows, ticker, date_field)
    checksum = hashlib.sha256(raw).hexdigest()
    path = archive_artifact(raw, checksum)
    status = "imported" if manual else "ok"
    try:
        now = retrieved_at or utc_now()
        if now.tzinfo is not None:
            now = cutoff_utc(now)
        item = _artifact(db, ticker, dataset, url, checksum, status, now)
        item.first_seen_at = min(item.first_seen_at, now)
        item.retrieved_at = max(item.retrieved_at, now)
        item.row_count, item.archive_path = len(rows), str(path)
        if coverage:
            item.coverage_start, item.coverage_end = coverage

        source = (select(ResearchRelease).join(ResearchImport)
                  .where(ResearchImport.ticker == ticker, ResearchImport.dataset == dataset, ResearchImport.source_url == url))
        earlier = (source.where(ResearchRelease.observed_at <= now)
                   .order_by(ResearchRelease.observed_at.desc(), ResearchRelease.id.desc()).limit(1))
        previous = db.scalar(earlier)
        snapshot = previous
        if previous and previous.status in {"error", "unchanged"}:
            snapshot = db.scalar(earlier.where(ResearchRelease.status.notin_(("error", "unchanged"))))
        if snapshot is None or snapshot.import_id != item.id or snapshot.status == "legacy":
            snapshot = ResearchRelease(import_id=item.id, observed_at=now, status=status,
                                       full_replacement=dataset == "fails" and replace_complete,
                                       verified_days=[d.isoformat() for d in verified_days])
            db.add(snapshot)
            db.flush()
            if snapshot.full_replacement and previous is not None:
                prior = db.execute(version_query(ticker, dataset).where(ResearchImport.source_url == url,
                                                                        ResearchRelease.observed_at <= now))
                for key in active_versions(prior):
                    values.setdefault(key, None)
            current_rows = _snapshot_rows(db, snapshot, values)

            extra_releases = []
            _reconcile_later_receipts(db, source, snapshot, values, extra_releases)
            if mirrored_releases is not None:
                mirrored_releases.extend(extra_releases)
            _apply_latest(db, ticker, dataset, values)
        else:
            current_rows = (db.scalars(select(ResearchRowVersion).where(ResearchRowVersion.release_id == snapshot.id)).all()
                            if mirrored_releases is not None else [])
            if previous.status == "error" or previous.observed_at != now:
                db.add(ResearchRelease(import_id=item.id, observed_at=now, status="unchanged"))
        if mirrored_releases is not None:
            mirrored_releases.insert(0, (snapshot, current_rows))
        if commit:
            db.commit()
        else:
            db.flush()
    except Exception:
        if commit:
            db.rollback()
        raise
    return {"dataset": dataset, "status": status, "rows": len(rows), "source_url": url}
