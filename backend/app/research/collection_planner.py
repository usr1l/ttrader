"""Plan bounded batches, explicit retention gaps, and catch-up after sleep."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.models.collection import CollectionEnrollment, CollectionJob, CollectionResource, CollectionTarget
from app.models.journal import JournalListing
from app.research.collection_queue import CONFIGURED, MANUAL, TRACKING, WATCHLIST, change_tracking, enqueue, lock_writes
from app.research.collection_types import Batch, DATASETS
from app.research.sessions import market_bounds, sessions_between

FLOOR = date(2019, 1, 1)
DAY = timedelta(days=1)
EASTERN = ZoneInfo("America/New_York")
SHARED = {"short_volume", "fails", "flex", "fed", "macro"}


def _now_local(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(EASTERN)


def _fails_window(day: date) -> tuple[date, date]:
    if day.day <= 14:
        return day.replace(day=1), day.replace(day=14)
    return day.replace(day=15), (day.replace(day=28) + timedelta(days=4)).replace(day=1) - DAY


def _periods(start: date, end: date, unit: str):
    while start <= end:
        if unit == "year":
            stop = date(start.year, 12, 31)
        else:
            _, stop = _fails_window(start)
        yield start, min(stop, end)
        start = stop + DAY


def _backfill(db: Session, ticker: str, start: date, end: date, today: date, datasets: set[str]):
    if start > end:
        return
    days = sessions_between(start, end)
    for ds in DATASETS:
        if ds not in datasets:
            continue
        symbol = None if ds in SHARED else ticker
        if ds == "minute_prices":
            for interval, retention in (("1m", 7), ("5m", 60)):
                earliest = today - timedelta(days=retention - 1)
                if start < earliest:
                    # Old local evidence stays readable. Only the provider backfill is unavailable.
                    old = Batch(ds, ticker, start, min(end, earliest - DAY), interval, lane="backfill")
                    enqueue(db, ticker, [old], TRACKING, gap=f"Free {interval} provider backfill exceeds its retention window")
                enqueue(db, ticker, (Batch(ds, ticker, day, day, interval, lane="backfill")
                        for day in days if day >= earliest), TRACKING)
        elif ds == "options":
            enqueue(db, ticker, [Batch(ds, ticker, start, end, lane="backfill")], TRACKING,
                    gap="Historical chain snapshots require prior captures or a licensed source")
        elif ds in ("short_volume", "flex"):
            available = start
            if ds == "flex":
                from dateutil.relativedelta import relativedelta
                available = max(start, today - relativedelta(years=2))
                if start < available:
                    enqueue(db, ticker, [Batch(ds, None, start, min(end, available - DAY), lane="backfill")],
                            TRACKING, gap="OCC online FLEX report retention is 24 months")
            enqueue(db, ticker, (Batch(ds, None, day, day, lane="backfill") for day in days if day >= available), TRACKING)
        else:
            unit = "half_month" if ds == "fails" else "year"
            enqueue(db, ticker, (Batch(ds, symbol, first, last, "1d" if ds == "daily_prices" else "", lane="backfill")
                    for first, last in _periods(start, end, unit)), TRACKING)


def current_jobs(ticker: str, day: date, datasets: set[str]):
    for ds in DATASETS:
        if ds not in datasets:
            continue
        if ds == "fails":
            first, last = _fails_window(day)
            yield Batch(ds, None, first, last)
        elif ds == "minute_prices":
            for interval in ("1m", "5m"):
                yield Batch(ds, ticker, day, day, interval)
        else:
            yield Batch(ds, None if ds in SHARED else ticker, day, day, "1d" if ds == "daily_prices" else "")


def plan_tracking(db: Session, ticker: str, *, moment: datetime | None = None,
                  listing_date: date | None = None, listing_source: str | None = None) -> None:
    now = moment or utc_now()
    local = _now_local(now)
    today = local.date()
    state = db.get(CollectionEnrollment, ticker)
    if state is None:
        state = CollectionEnrollment(ticker=ticker, start_date=listing_date, listing_source=listing_source)
        db.add(state)
    elif listing_date is not None and state.start_date != listing_date:
        raise ValueError("An enrolled listing date cannot change without reconciling historical coverage")
    floor = max(FLOOR, state.start_date or FLOOR)
    first = max(floor, state.last_planned + DAY if state.last_planned else floor)
    # Calendar dates advance even during shutdown. The previous local day may have
    # stopped mid-session; plan it again using canonical keys when restarting.
    if state.last_planned and state.last_planned < today:
        first = max(floor, state.last_planned)
    _backfill(db, ticker, first, today - DAY, today, set(DATASETS))
    previous = state.last_planned
    state.last_planned = today
    if floor > today:
        return
    current = sessions_between(today - timedelta(days=10), today)
    market_day = current[-1] if current else today
    slot = local.replace(tzinfo=None, second=0, microsecond=0, minute=(local.minute // 5) * 5)
    if state.last_capture_slot == slot:
        return
    # The latest release remains eligible after market close and over weekends.
    if previous != today or state.last_capture_slot is None:
        enqueue(db, ticker, current_jobs(ticker, market_day, set(DATASETS)), TRACKING,
                recheck_before=now - timedelta(hours=12))
    bounds = market_bounds(today)
    if bounds:
        opens, closes = bounds
        final_capture = closes + timedelta(minutes=10)
        if opens <= local < final_capture:
            enqueue(db, ticker, current_jobs(ticker, today, {"minute_prices"}), TRACKING,
                    recheck_before=now - timedelta(minutes=4))
        elif local >= final_capture and (state.last_capture_slot is None
                                        or state.last_capture_slot < final_capture.astimezone(EASTERN).replace(tzinfo=None)):
            enqueue(db, ticker, current_jobs(ticker, today, set(DATASETS)), TRACKING,
                    recheck_before=now - timedelta(minutes=5))
    state.last_capture_slot = slot
    db.flush()


def recheck_retention(db: Session, moment: datetime) -> None:
    today = _now_local(moment).date()
    for dataset, interval, first_day in (("minute_prices", "1m", today - timedelta(days=6)),
                                         ("minute_prices", "5m", today - timedelta(days=59)),
                                         ("options", "", today)):
        # A captured artifact can be applied after retention expires. The fetch
        # itself can no longer truthfully reconstruct a historical snapshot.
        expired = (select(CollectionJob.id).join(CollectionResource)
                   .where(CollectionJob.dataset == dataset, CollectionJob.interval == interval,
                          CollectionJob.end < first_day, CollectionResource.digest.is_(None),
                          CollectionJob.lease_token.is_(None)))
        db.execute(update(CollectionTarget).where(CollectionTarget.job_id.in_(expired),
                   CollectionTarget.status.in_(("queued", "pending", "retry")))
                   .values(status="gap", next_at=None, completed_at=moment,
                           message="Provider retention expired before capture"))


def plan_due(db: Session, moment: datetime | None = None) -> None:
    lock_writes(db)
    recheck_retention(db, moment or utc_now())
    tracked = list(db.scalars(select(JournalListing.ticker).where(JournalListing.tracked.is_(True))))
    for ticker in tracked:
        plan_tracking(db, ticker, moment=moment)
    db.commit()


def manual_refresh(db: Session, ticker: str, datasets: set[str], *, moment: datetime | None = None,
                   consumer: int = MANUAL) -> list[int]:
    now = moment or utc_now()
    day = _now_local(now).date()
    current = sessions_between(day - timedelta(days=10), day)
    return enqueue(db, ticker, current_jobs(ticker, current[-1] if current else day, datasets), consumer,
                   recheck_before=now - timedelta(minutes=5))


def legacy_refresh(db: Session, ticker: str, request, *, consumer: int = MANUAL, moment: datetime | None = None):
    now = moment or utc_now()
    day = _now_local(now).date()
    ids = []
    if "short_interest" in request.datasets:
        ids.extend(manual_refresh(db, ticker, {"short_interest"}, moment=now, consumer=consumer))
    if "short_volume" in request.datasets:
        days = sessions_between(day - timedelta(days=request.short_volume_days * 2 + 10), day)
        ids.extend(enqueue(db, ticker, [Batch("short_volume", None, d, d) for d in days[-request.short_volume_days:]],
                           consumer, recheck_before=now - timedelta(hours=12)))
    if "fails" in request.datasets:
        from dateutil.relativedelta import relativedelta
        first = day.replace(day=1) - relativedelta(months=request.fails_months - 1)
        ids.extend(enqueue(db, ticker, [Batch("fails", None, *_fails_window(a)) for a, _ in _periods(first, day, "half_month")],
                           consumer, recheck_before=now - timedelta(hours=12)))
    return ids
