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
    return stmt.order_by(ResearchRelease.id, ResearchRowVersion.id)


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
        if previous is None or previous[1].id < record[1].id:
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


def ingest(
    db: Session, ticker: str, dataset: str, url: str, raw: bytes, rows: list[dict],
    coverage: tuple[date, date] | None = None, *, manual: bool = False,
    verified_days: tuple[date, ...] = (), commit: bool = True, retrieved_at: datetime | None = None,
    replace_complete: bool = True,
) -> dict:
    _, date_field = DATASETS[dataset]
    values = _normalized_values(rows, ticker, date_field)
    checksum = hashlib.sha256(raw).hexdigest()
    path = archive_artifact(raw, checksum)
    status = "imported" if manual else "ok"
    try:
        item = _artifact(db, ticker, dataset, url, checksum, status, retrieved_at or utc_now())
        now = retrieved_at or utc_now()
        item.retrieved_at, item.row_count, item.archive_path = now, len(rows), str(path)
        if coverage:
            item.coverage_start, item.coverage_end = coverage

        source = (select(ResearchRelease).join(ResearchImport)
                  .where(ResearchImport.ticker == ticker, ResearchImport.dataset == dataset, ResearchImport.source_url == url)
                  .order_by(ResearchRelease.id.desc()).limit(1))
        previous = db.scalar(source)
        latest_snapshot = previous
        if previous and previous.status in {"error", "unchanged"}:
            latest_snapshot = db.scalar(source.where(ResearchRelease.status.notin_(("error", "unchanged"))))
        if latest_snapshot is None or latest_snapshot.import_id != item.id or latest_snapshot.status == "legacy":
            release = ResearchRelease(import_id=item.id, observed_at=now, status=status,
                                      verified_days=[d.isoformat() for d in verified_days])
            db.add(release)
            db.flush()
            if dataset == "fails" and previous is not None and replace_complete:
                # SEC members are complete replacement files. A shortened file can
                # withdraw an edge date, but it cannot withdraw another URL's data.
                previous_rows = db.execute(version_query(ticker, dataset).where(ResearchImport.source_url == url))
                for key in active_versions(previous_rows):
                    values.setdefault(key, None)

            db.add_all(ResearchRowVersion(release_id=release.id, measurement_date=day,
                                          cusip=cusip, values=payload)
                       for (day, cusip), payload in values.items())
            db.flush()
            _apply_latest(db, ticker, dataset, values)
        elif previous.status == "error":
            # Restore source health after a transient failure without giving the
            # same bytes precedence over later corrections from overlapping files.
            db.add(ResearchRelease(import_id=item.id, observed_at=now, status="unchanged"))
        if commit:
            db.commit()
        else:
            db.flush()
    except Exception:
        if commit:
            db.rollback()
        raise
    return {"dataset": dataset, "status": status, "rows": len(rows), "source_url": url}
