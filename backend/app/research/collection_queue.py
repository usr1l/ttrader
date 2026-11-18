"""Store one work identity per bounded source request and progress per recipient."""
from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from itertools import batched
import json
from typing import Iterable

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.models.collection import CollectionJob, CollectionProvider, CollectionResource, CollectionTarget
from app.research.collection_types import Batch, PROVIDERS

TRACKING, MANUAL, WATCHLIST, CONFIGURED = 1, 2, 4, 8
RUNNABLE = ("queued", "pending", "retry")


def lock_writes(db: Session) -> None:
    # Every transition reads after SQLite's writer lock, including lease checks.
    # This no-op DML also works for an existing transaction owned by a route.
    db.execute(update(CollectionProvider).where(CollectionProvider.name == "").values(available_at=None))


def _digest(parts: list) -> str:
    return sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def job_identity(batch: Batch, resource_key: str) -> str:
    return _digest([batch.dataset, batch.symbol, batch.interval, batch.detail,
                    batch.start.isoformat(), batch.end.isoformat(), resource_key])


def job_batch(job: CollectionJob) -> Batch:
    return Batch(job.dataset, job.symbol, job.start, job.end, job.interval, job.detail,
                 "current" if job.priority == 0 else "backfill")


def enqueue(db: Session, ticker: str, batches: Iterable[Batch], consumer: int, *,
            gap: str | None = None, recheck_before: datetime | None = None) -> list[int]:
    """Merge identical requests, preserving explicit cancellation and paused jobs."""
    from app.research.collection_sources import artifact_key

    ids = []
    for chunk in batched(batches, 100):
        unique = {}
        jobs = []
        for batch in chunk:
            resource_key = sha256(artifact_key(batch).encode()).hexdigest()
            identity = job_identity(batch, resource_key)
            if identity in unique:
                continue
            unique[identity] = batch
            jobs.append(dict(identity=identity, resource_key=resource_key, provider=PROVIDERS[batch.dataset],
                             dataset=batch.dataset, symbol=batch.symbol, interval=batch.interval, detail=batch.detail,
                             start=batch.start, end=batch.end, priority=0 if batch.lane == "current" else 1))
        db.execute(insert(CollectionProvider).on_conflict_do_nothing(), [{"name": n} for n in {j["provider"] for j in jobs}])
        db.execute(insert(CollectionResource).on_conflict_do_nothing(), [{"key": k} for k in {j["resource_key"] for j in jobs}])
        add = insert(CollectionJob)
        db.execute(add.on_conflict_do_update(index_elements=["identity"],
                   set_={"priority": func.min(CollectionJob.priority, add.excluded.priority)},
                   where=CollectionJob.priority > add.excluded.priority), jobs)
        job_ids = list(db.scalars(select(CollectionJob.id).where(CollectionJob.identity.in_(unique.keys()))))
        ids.extend(job_ids)
        target = insert(CollectionTarget)
        db.execute(target.on_conflict_do_update(index_elements=["job_id", "ticker"],
                   set_={"consumers": CollectionTarget.consumers.bitwise_or(consumer),
                         "status": case((CollectionTarget.status == "tracking_paused", "queued"),
                                        else_=CollectionTarget.status)},
                   where=CollectionTarget.consumers.bitwise_and(consumer) == 0),
                   [dict(job_id=id_, ticker=ticker, consumers=consumer, status="gap" if gap else "queued",
                         message=gap or "", count=0, attempts=0, gaps=[]) for id_ in job_ids])
        if recheck_before is not None and not gap:
            reopen = (CollectionTarget.job_id.in_(job_ids), CollectionTarget.ticker == ticker,
                      CollectionTarget.status.in_(("complete", "partial")), CollectionTarget.last_success <= recheck_before)
            stale = select(CollectionJob.resource_key).join(CollectionTarget).where(*reopen)
            db.execute(update(CollectionResource).where(CollectionResource.key.in_(stale),
                       CollectionResource.retrieved_at <= recheck_before,
                       CollectionResource.expires_at > recheck_before).values(expires_at=recheck_before))
            db.execute(update(CollectionTarget).where(*reopen).values(
                       status="queued", attempts=0, next_at=None, completed_at=None, consumers=consumer))

    return ids


def change_tracking(db: Session, ticker: str, active: bool) -> None:
    condition = CollectionTarget.consumers == TRACKING
    if active:
        db.execute(update(CollectionTarget).where(CollectionTarget.ticker == ticker, condition,
                   CollectionTarget.status == "tracking_paused").values(status="queued", next_at=None))
    else:
        db.execute(update(CollectionTarget).where(CollectionTarget.ticker == ticker, condition,
                   CollectionTarget.status.in_(RUNNABLE)).values(status="tracking_paused"))


def due(now: datetime):
    return (CollectionTarget.status.in_(RUNNABLE)
            & or_(CollectionTarget.next_at.is_(None), CollectionTarget.next_at <= now))
