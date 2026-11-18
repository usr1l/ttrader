"""Describe collection coverage separately from successful source measurements."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.data.history_cache import cache_coverage
from app.models.collection import CollectionEnrollment, CollectionJob, CollectionTarget
from app.research.collection_queue import RUNNABLE, lock_writes
from app.research.collection_measurements import measurements


def utc(value: datetime | None) -> str | None:
    return value.replace(tzinfo=UTC).isoformat() if value else None


def state(job: CollectionJob, target: CollectionTarget, now: datetime) -> str:
    if (target.status in RUNNABLE and (not target.next_at or target.next_at <= now)
            and job.lease_until and job.lease_until > now):
        return "running"
    return "paused" if target.status == "tracking_paused" else target.status


def job_info(job: CollectionJob, target: CollectionTarget, now: datetime) -> dict:
    return dict(id=job.id, dataset=job.dataset, ticker=target.ticker, interval=job.interval, detail=job.detail,
                start=job.start, end=job.end, lane="current" if job.priority == 0 else "backfill",
                status=state(job, target, now), attempts=target.attempts, next_retry=utc(target.next_at),
                lease_until=utc(job.lease_until), message=target.message, completed_at=utc(target.completed_at))


def _base(ticker: str, dataset: str | None, start: date | None = None, end: date | None = None):
    q = select(CollectionJob, CollectionTarget).join(CollectionTarget).where(CollectionTarget.ticker == ticker)
    if dataset:
        q = q.where(CollectionJob.dataset == dataset)
    if start:
        q = q.where(CollectionJob.end >= start)
    if end:
        q = q.where(CollectionJob.start <= end)
    return q


def list_jobs(db: Session, ticker: str, dataset: str | None, status: str | None, limit: int, offset: int) -> dict:
    now = utc_now()
    q = _base(ticker, dataset)
    if status == "paused":
        q = q.where(CollectionTarget.status.in_(("paused", "tracking_paused")))
    elif status == "running":
        q = q.where(CollectionTarget.status.in_(RUNNABLE), CollectionJob.lease_until > now,
                    (CollectionTarget.next_at.is_(None)) | (CollectionTarget.next_at <= now))
    elif status:
        q = q.where(CollectionTarget.status == status)
        if status in RUNNABLE:
            q = q.where((CollectionJob.lease_until.is_(None)) | (CollectionJob.lease_until <= now)
                        | (CollectionTarget.next_at > now))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    jobs = db.execute(q.order_by(CollectionJob.priority, CollectionJob.end.desc(), CollectionJob.id.desc())
                      .offset(offset).limit(limit))
    return dict(ticker=ticker, total=total, jobs=[job_info(job, target, now) for job, target in jobs])


def control(db: Session, ticker: str, job_id: int, action: str) -> dict | None:
    lock_writes(db)
    target = db.get(CollectionTarget, (job_id, ticker))
    if not target:
        return None
    if action == "cancel":
        target.status, target.next_at = "cancelled", None
    elif action == "pause":
        if target.status != "complete":
            target.status, target.next_at = "paused", None
    elif action == "resume":
        if target.status in {"tracking_paused", "paused", "cancelled", "failed", "setup", "gap", "partial", "retry", "pending"}:
            target.status, target.next_at, target.attempts = "queued", None, 0
    result = job_info(db.get(CollectionJob, job_id), target, utc_now())
    db.commit()
    return result


def coverage(db: Session, ticker: str, dataset: str | None, start: date | None, end: date | None,
             interval: str | None = None) -> dict:
    groups = defaultdict(list)
    query = _base(ticker, dataset, start, end)
    if interval:
        query = query.where(CollectionJob.interval == interval)
    rows = db.execute(query.order_by(CollectionJob.start, CollectionJob.end))
    for job, target in rows:
        groups[(job.dataset, job.interval)].append((job, target))
    stored = measurements(db, ticker, dataset, interval, start, end)
    for key in stored:
        groups.setdefault(key, [])
    if dataset and not groups:
        groups[(dataset, interval or "")] = []
    legacy = cache_coverage(db, ticker, dataset, interval, start, end)
    enrollment = db.get(CollectionEnrollment, ticker)
    result = []
    now = utc_now()
    for (name, interval), items in groups.items():
        counts = defaultdict(int)
        observed, success, retries = [], [], []
        gaps = []
        gap_count = 0
        for job, target in items:
            status = state(job, target, now)
            counts[status] += 1
            if status == "excluded":
                continue
            if target.count and target.first and target.last and (not start or target.last >= start) and (not end or target.first <= end):
                observed.append((target.first, target.last, target.count))
            if target.last_success:
                success.append(target.last_success)
            if target.next_at and target.status in RUNNABLE:
                retries.append(target.next_at)
            job_gaps = []
            if status in ("gap", "failed", "setup", "retry", "pending"):
                job_gaps.append((job.start, job.end, target.message))
            for item in target.gaps:
                # Adapters can supply exact missing dates, or describe a source
                # limitation for the batch without claiming absence on a date.
                try:
                    day = date.fromisoformat(str(item).split(":", 1)[0])
                    job_gaps.append((day, day, str(item)))
                except ValueError:
                    job_gaps.append((job.start, job.end, str(item)))
            for a, b, msg in job_gaps:
                if (start and b < start) or (end and a > end):
                    continue
                gap_count += 1
                if len(gaps) < 100:
                    gaps.append(dict(start=max(a, start) if start else a, end=min(b, end) if end else b,
                                     detail=f"{job.detail}: {msg}" if job.detail else msg,
                                     status="gap" if status in ("complete", "partial") else status))
        # Never sum overlapping report windows or assert exact counts from
        # a partial-window query. The caller can still see the actual extrema.
        sorted_obs = sorted(observed)
        count_known = all((not start or a >= start) and (not end or b <= end) and
                          (i == 0 or a > sorted_obs[i - 1][1]) for i, (a, b, _) in enumerate(sorted_obs))
        first = min((a for a, _, _ in observed), default=None)
        last = max((b for _, b, _ in observed), default=None)
        count = sum(n for _, _, n in observed) if count_known and observed else None
        basis = "Source batch outcomes"
        if (name, interval) in stored:
            first, last, count, seen = stored[(name, interval)]
            success.append(seen)
            basis = "Distinct stored research observations"
        else:
            if start and first and first < start:
                first = None
            if end and last and last > end:
                last = None
        result.append(dict(dataset=name, interval=interval, first=first, last=last,
                           observations=count, measurement_basis=basis,
                           counts=dict(counts), gaps=gaps, gap_count=gap_count,
                           last_success=utc(max(success)) if success else None,
                           next_retry=utc(min(retries)) if retries else None))
    return dict(ticker=ticker, start=start, end=end, datasets=result, legacy_cache=legacy,
                identity_status="Listing date supplied" if enrollment and enrollment.start_date else "Listing date unresolved",
                listing_date=enrollment.start_date if enrollment else None,
                listing_source=enrollment.listing_source if enrollment else None)
