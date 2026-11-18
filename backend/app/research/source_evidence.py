"""Source observations with conservative availability for each specific revision."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
import hashlib
import json
from zoneinfo import ZoneInfo

from sqlalchemy import case, func, or_, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.market_structure.revisions import archive_artifact, cutoff_utc
from app.models.source_evidence import SourceEvidence, SourceScope
from app.research.journal_identity import alias_on, aliases_for


@dataclass(frozen=True)
class EvidenceRow:
    key: str
    day: date
    values: dict | None
    unit: str
    published_at: datetime | None = None
    publication_day: date | None = None
    timezone: str | None = None
    source_version: str = ""
    verified_publication: bool = False


def security_scope(db, ticker, day):
    alias = alias_on(aliases_for(db, ticker), day)
    return f"listing:{alias.listing_id}" if alias else f"provider-symbol:{ticker}"


def link_scope(db, ticker, scope, when):
    db.execute(insert(SourceScope).values(ticker=ticker or "*", scope=scope, first_seen_at=when)
               .on_conflict_do_nothing())


def _utc(moment):
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _iso(moment):
    return moment.replace(tzinfo=UTC).isoformat() if moment is not None else None


def persist_rows(db: Session, *, dataset: str, scope: str, artifact, rows: list[EvidenceRow],
                 ticker: str | None = None) -> list[SourceEvidence]:
    """Append changed values without committing the caller's transaction."""
    seen = utc_now()
    retrieved = _utc(artifact.retrieved_at)
    link_scope(db, ticker, scope, seen)
    if not rows:
        return []
    sha = hashlib.sha256(artifact.data).hexdigest()
    archive_artifact(artifact.data, sha)
    known = {}
    revisions = {}
    prior_releases = set()
    keys = sorted({row.key for row in rows})
    for i in range(0, len(keys), 500):
        for version in db.scalars(select(SourceEvidence).where(
                SourceEvidence.dataset == dataset, SourceEvidence.scope == scope,
                SourceEvidence.key.in_(keys[i:i + 500])).order_by(SourceEvidence.retrieved_at, SourceEvidence.id)):
            release = (version.key, version.source_version)
            prior_releases.add(release)
            if version.retrieved_at <= retrieved:
                known[release] = version
            revisions[version.key] = max(revisions.get(version.key, 0), version.revision)
    result = []
    for row in rows:
        published = _utc(row.published_at) if row.published_at else None
        if row.published_at and not row.published_at.tzinfo:
            raise ValueError("A publication timestamp requires a timezone")
        release = (row.key, row.source_version)
        prior = known.get(release)
        encoded = json.dumps([row.day.isoformat(), row.values, row.unit, _iso(published),
                              str(row.publication_day), row.timezone], sort_keys=True,
                             allow_nan=False, separators=(",", ":")).encode()
        fingerprint = hashlib.sha256(encoded).hexdigest()
        if prior and prior.payload_digest == fingerprint:
            result.append(prior)
            continue
        available = retrieved
        if release not in prior_releases and row.verified_publication:
            if published:
                available = min(retrieved, published)
            elif row.publication_day and row.timezone:
                # Date precision establishes availability by local midnight at
                # the END of that day; it cannot establish morning availability.
                end = datetime.combine(row.publication_day + timedelta(days=1), time(), ZoneInfo(row.timezone))
                available = min(retrieved, _utc(end))
        revision = revisions.get(row.key, 0) + 1
        version = SourceEvidence(dataset=dataset, scope=scope, key=row.key, day=row.day,
            values=row.values, unit=row.unit, source_version=row.source_version, revision=revision,
            source_url=artifact.source_url, sha256=sha, payload_digest=fingerprint,
            published_at=published, publication_day=row.publication_day, timezone=row.timezone,
            available_at=available, first_seen_at=seen, retrieved_at=retrieved)
        db.add(version)
        known[release] = version
        prior_releases.add(release)
        revisions[row.key] = revision
        result.append(version)
    db.flush()
    return result


def latest_evidence_query(*filters):
    """Select the same active assertion for browsing, coverage, and withdrawals."""
    ranked = select(SourceEvidence.id.label("id"), func.row_number().over(
        partition_by=(SourceEvidence.dataset, SourceEvidence.scope, SourceEvidence.key),
        order_by=(case((SourceEvidence.dataset.in_(("macro", "company_facts")), SourceEvidence.publication_day)).desc(),
                  SourceEvidence.retrieved_at.desc(), SourceEvidence.revision.desc())).label("rank")
    ).where(*filters).subquery()
    return select(SourceEvidence).join(ranked, ranked.c.id == SourceEvidence.id).where(ranked.c.rank == 1)


def source_versions(db: Session, *, dataset=None, scope=None, ticker=None, start=None, end=None,
                    as_of=None, version_id=None, limit=500, offset=0, history=False):
    filters = []
    for field, val in ((SourceEvidence.dataset, dataset), (SourceEvidence.scope, scope),
                       (SourceEvidence.id, version_id)):
        if val is not None:
            filters.append(field == val)
    if as_of:
        filters.append(SourceEvidence.available_at <= cutoff_utc(as_of))
    if ticker:
        links = select(SourceScope.scope).where(SourceScope.ticker == ticker)
        if as_of:
            links = links.where(SourceScope.first_seen_at <= cutoff_utc(as_of))
        filters.append(or_(SourceEvidence.scope == "market", SourceEvidence.scope.in_(links)))
    if history or version_id is not None:
        query = select(SourceEvidence).where(*filters)
    else:
        query = latest_evidence_query(*filters)
    if start:
        query = query.where(SourceEvidence.day >= start)
    if end:
        query = query.where(SourceEvidence.day <= end)
    records = db.scalars(query.order_by(SourceEvidence.day.desc(), SourceEvidence.id.desc())
                         .limit(min(max(limit, 1), 5000)).offset(max(offset, 0)))
    return [dict(id=r.id, dataset=r.dataset, scope=r.scope, key=r.key, day=r.day.isoformat(),
        values=r.values, unit=r.unit, status="reported" if r.values is not None else "withdrawn",
        revision=r.revision, source_version=r.source_version, source_url=r.source_url, sha256=r.sha256,
        published_at=_iso(r.published_at), publication_day=str(r.publication_day) if r.publication_day else None,
        timezone=r.timezone, available_at=_iso(r.available_at), first_seen_at=_iso(r.first_seen_at),
        retrieved_at=_iso(r.retrieved_at)) for r in records]
