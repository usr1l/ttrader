"""Lease bounded work, fetch outside SQLite transactions, then checkpoint each recipient."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from time import monotonic
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app import database
from app.common.logging import get_logger
from app.common.time import utc_now
from app.config import get_settings
from app.market_structure.revisions import archive_artifact
from app.models.collection import CollectionJob, CollectionProvider, CollectionResource, CollectionTarget
from app.research.collection_queue import due, enqueue, job_batch, lock_writes
from app.research.collection_types import Artifact, Batch, Outcome, SourceFailure

log = get_logger("research.collection")
LEASE = timedelta(minutes=3)
MAX_RETRIES = 7


@dataclass(frozen=True)
class Claim:
    job_id: int
    batch: Batch
    resource_key: str
    provider: str
    token: str
    cached: bool


def _naive_utc(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def claim_one(db: Session, now: datetime) -> Claim | None:
    lock_writes(db)
    today = now.replace(tzinfo=UTC).astimezone(ZoneInfo("America/New_York")).date()
    historical = and_(CollectionJob.end < today, or_(CollectionJob.priority == 1,
                                                      CollectionJob.dataset == "options"))
    cache_valid = and_(CollectionResource.digest.is_not(None),
                       or_(CollectionResource.expires_at > now, historical))
    providers_ready = and_(or_(CollectionProvider.available_at.is_(None), CollectionProvider.available_at <= now),
                          or_(CollectionProvider.lease_until.is_(None), CollectionProvider.lease_until <= now))
    candidates = (select(CollectionJob, CollectionResource, CollectionProvider)
                  .join(CollectionResource, CollectionResource.key == CollectionJob.resource_key)
                  .join(CollectionProvider, CollectionProvider.name == CollectionJob.provider)
                  .where(CollectionJob.id.in_(select(CollectionTarget.job_id).where(due(now))),
                         or_(CollectionJob.lease_until.is_(None), CollectionJob.lease_until <= now),
                         or_(CollectionResource.lease_until.is_(None), CollectionResource.lease_until <= now),
                         or_(cache_valid, providers_ready))
                  .order_by(CollectionJob.priority, CollectionJob.end.desc(), CollectionJob.id).limit(1))
    selected = db.execute(candidates).first()
    if not selected:
        db.rollback()
        return None
    job, resource, provider = selected
    use_archive = job.end < today and (job.priority == 1 or job.dataset == "options")
    cached = bool(resource.digest and ((resource.expires_at and resource.expires_at > now) or use_archive))
    token = str(uuid4())
    job.lease_token, job.lease_until = token, now + LEASE
    # Hold the artifact generation for the entire apply step so another batch cannot
    # replace the shared pointer underneath a recipient that is still replaying it.
    resource.lease_token, resource.lease_until = token, now + LEASE
    if not cached:
        provider.lease_token, provider.lease_until = token, now + LEASE
        provider.available_at = now + timedelta(seconds=get_settings().research_provider_spacing_seconds)
    result = Claim(job.id, job_batch(job), resource.key, provider.name, token, cached)
    db.commit()
    return result


def _owned(db: Session, claim: Claim, now: datetime) -> bool:
    lock_writes(db)
    job = db.get(CollectionJob, claim.job_id)
    resource = db.get(CollectionResource, claim.resource_key)
    return bool(job and resource and job.lease_token == claim.token and resource.lease_token == claim.token
                and job.lease_until > now and resource.lease_until > now)


def _release(db: Session, claim: Claim) -> None:
    job = db.get(CollectionJob, claim.job_id)
    resource = db.get(CollectionResource, claim.resource_key)
    provider = db.get(CollectionProvider, claim.provider)
    for owner in (job, resource, provider):
        if owner.lease_token == claim.token:
            owner.lease_token = owner.lease_until = None


def _record(db: Session, target: CollectionTarget, outcome: Outcome, now: datetime) -> None:
    target.attempts += 1
    target.message = outcome.detail[:3000]
    target.status = outcome.status
    target.next_at = None
    target.completed_at = None
    measured = outcome.first is not None or outcome.last is not None or outcome.count > 0
    if outcome.status == "complete" or (outcome.status == "gap" and measured):
        target.status = "complete" if outcome.status == "complete" else "partial"
        target.first, target.last = outcome.first, outcome.last
        target.count, target.gaps = outcome.count, outcome.gaps
        target.last_success = target.completed_at = now
    elif outcome.status in ("retry", "pending"):
        if outcome.status == "retry" and target.attempts >= MAX_RETRIES:
            target.status = "failed"
        else:
            delay = outcome.retry_after
            if delay is None:
                delay = 3600 if outcome.status == "pending" else min(3600, 15 * 2 ** min(target.attempts, 8))
            target.next_at = now + timedelta(seconds=max(1, delay))
    if target.status in ("gap", "failed", "setup"):
        target.completed_at = now


def _on_fetch_failure(factory, claim: Claim, failure: SourceFailure, now: datetime) -> None:
    with factory() as db:
        if not _owned(db, claim, now):
            return
        for target in db.scalars(select(CollectionTarget).where(
                CollectionTarget.job_id == claim.job_id, due(now))):
            _record(db, target, Outcome(failure.status, failure.detail, retry_after=failure.retry_after), now)
        if failure.status == "retry" and failure.retry_after:
            provider = db.get(CollectionProvider, claim.provider)
            provider.available_at = max(provider.available_at or now, now + timedelta(seconds=failure.retry_after))
        if claim.cached:
            # Permit a clean re-fetch if the cached artifact cannot be verified.
            resource = db.get(CollectionResource, claim.resource_key)
            resource.expires_at = now
            resource.digest = None
        _release(db, claim)
        db.commit()


def _artifact_from_cache(factory, claim: Claim) -> Artifact:
    with factory() as db:
        resource = db.get(CollectionResource, claim.resource_key)
        digest, source_url, media_type, retrieved_at = resource.digest, resource.source_url, resource.media_type, resource.retrieved_at
    path = Path(get_settings().history_data_path) / "research_sources" / digest
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("Cached collection artifact failed checksum verification")
    return Artifact(data, source_url, media_type, retrieved_at)


def _store_fetch(factory, claim: Claim, artifact: Artifact, now: datetime, ttl: timedelta) -> bool:
    digest = sha256(artifact.data).hexdigest()
    archive_artifact(artifact.data, digest)
    with factory() as db:
        if not _owned(db, claim, now):
            return False
        resource = db.get(CollectionResource, claim.resource_key)
        resource.digest, resource.source_url, resource.media_type = digest, artifact.source_url, artifact.media_type
        resource.retrieved_at = _naive_utc(artifact.retrieved_at)
        resource.expires_at = now + ttl
        provider = db.get(CollectionProvider, claim.provider)
        if provider.lease_token == claim.token:
            provider.lease_token = provider.lease_until = None
        db.commit()
    return True


def _apply(factory, claim: Claim, artifact: Artifact, apply, clock) -> None:
    now = clock()
    with factory() as db:
        recipients = list(db.scalars(select(CollectionTarget.ticker).where(
            CollectionTarget.job_id == claim.job_id, due(now)).order_by(CollectionTarget.ticker).limit(32)))
    for ticker in recipients:
        with factory() as db:
            now = clock()
            if not _owned(db, claim, now):
                return
            target = db.scalar(select(CollectionTarget).where(CollectionTarget.job_id == claim.job_id,
                               CollectionTarget.ticker == ticker, due(now)))
            if not target:
                continue
            # Applying a verified artifact, child jobs and the recipient checkpoint
            # share a transaction. Parser failure rolls back only this recipient.
            try:
                with db.begin_nested():
                    outcome = apply(db, claim.batch, artifact, ticker)
                    if outcome.children:
                        recheck = now - timedelta(minutes=5) if claim.batch.lane == "current" else None
                        enqueue(db, ticker, outcome.children, target.consumers, recheck_before=recheck)
            except SourceFailure as exc:
                outcome = Outcome(exc.status, exc.detail, retry_after=exc.retry_after)
            except Exception as exc:
                log.warning("collection.apply.failed", job=claim.job_id, ticker=ticker, error=str(exc))
                outcome = Outcome("retry", f"Source application failed: {type(exc).__name__}: {exc}")
            _record(db, target, outcome, now)
            job = db.get(CollectionJob, claim.job_id)
            resource = db.get(CollectionResource, claim.resource_key)
            job.lease_until = resource.lease_until = now + LEASE
            if outcome.status == "pending" and target.next_at:
                resource.expires_at = min(resource.expires_at, target.next_at)
            db.commit()
    with factory() as db:
        lock_writes(db)
        _release(db, claim)
        db.commit()


async def run_one(*, factory=None, adapter=None, clock=utc_now) -> bool:
    from app.research import collection_sources
    factory = factory or database.SessionLocal
    adapter = adapter or collection_sources
    with factory() as db:
        claim = claim_one(db, clock())
    if claim is None:
        return False
    try:
        if claim.cached:
            artifact = _artifact_from_cache(factory, claim)
        else:
            # Bounded I/O leaves enough lease time to persist the result. Slow
            # retired workers are fenced by the token even if cancellation lags.
            artifact = await asyncio.wait_for(adapter.fetch_batch(claim.batch), timeout=100)
            if not _store_fetch(factory, claim, artifact, clock(), adapter.artifact_ttl(claim.batch)):
                return True
    except SourceFailure as exc:
        _on_fetch_failure(factory, claim, exc, clock())
        return True
    except Exception as exc:
        log.warning("collection.fetch.failed", job=claim.job_id, error=str(exc))
        _on_fetch_failure(factory, claim, SourceFailure("retry", f"{type(exc).__name__}: {exc}"), clock())
        return True
    _apply(factory, claim, artifact, adapter.apply_batch, clock)
    return True


async def drain(*, limit: int = 24, seconds: float = 12) -> int:
    started = monotonic()
    processed = 0
    while processed < limit and monotonic() - started < seconds:
        if not await run_one():
            break
        processed += 1
    return processed
