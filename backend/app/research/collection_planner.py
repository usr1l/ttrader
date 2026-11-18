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


def historical_recheck(db: Session, ticker: str, floor: date, today: date, now: datetime) -> None:
    """Rotate historical revision checks through archived years and report months."""
    yesterday = today - DAY
    if yesterday < floor:
        return
    years = yesterday.year - floor.year + 1
    year = floor.year + today.toordinal() % years
    start = max(floor, date(year, 1, 1))
    end = min(yesterday, date(year, 12, 31))
    recheck = now - timedelta(hours=24)
    batches = [Batch(ds, None if ds in SHARED else ticker, start, end,
                     "1d" if ds == "daily_prices" else "", lane="backfill")
               for ds in ("daily_prices", "short_interest", "filings", "fed", "macro")]
    n_months = (yesterday.year - floor.year) * 12 + yesterday.month - floor.month + 1
    from dateutil.relativedelta import relativedelta
    month = floor.replace(day=1) + relativedelta(months=today.toordinal() % n_months)
    first = max(floor, month)
    last = min(yesterday, month + relativedelta(months=1) - DAY)
    batches.extend(Batch("fails", None, a, b, lane="backfill") for a, b in _periods(first, last, "half_month"))
    for session in sessions_between(first, last):
        batches.append(Batch("short_volume", None, session, session, lane="backfill"))
        if session >= today - relativedelta(years=2):
            batches.append(Batch("flex", None, session, session, lane="backfill"))
    enqueue(db, ticker, batches, TRACKING, recheck_before=recheck)


def current_jobs(ticker: str, market_day: date, datasets: set[str], *, calendar_day: date | None = None):
    for ds in DATASETS:
        if ds not in datasets:
            continue
        # Option snapshots and calendar releases carry their actual retrieval
        # or announcement date, including weekends and exchange holidays.
        day = market_day if ds in {"daily_prices", "minute_prices", "short_volume", "flex"} else (calendar_day or market_day)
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
    changed_boundary = False
    if state is None:
        state = CollectionEnrollment(ticker=ticker, start_date=listing_date, listing_source=listing_source)
        db.add(state)
    elif listing_date is not None:
        changed_boundary = state.start_date != listing_date
        state.start_date, state.listing_source = listing_date, listing_source
    floor = max(FLOOR, state.start_date or FLOOR)
    first = max(floor, state.last_planned + DAY if state.last_planned else floor)
    if changed_boundary:
        owned = (CollectionTarget.ticker == ticker) & (CollectionTarget.consumers == TRACKING)
        # Keep previously acquired evidence and explicit watchlist/manual requests.
        # Replace overlapping work with properly clipped ranges, and reactivate
        # eligible work if the date moves earlier on a subsequent correction.
        early = select(CollectionJob.id).where(CollectionJob.start < floor)
        db.execute(update(CollectionTarget).where(owned, CollectionTarget.job_id.in_(early),
                   CollectionTarget.status.notin_(("cancelled", "paused"))).values(
                   status="excluded", next_at=None, message="Outside the supplied listing window"))
        db.execute(update(CollectionTarget).where(owned, CollectionTarget.status == "excluded",
                   CollectionTarget.job_id.not_in(early)).values(
                   status="queued", next_at=None, attempts=0, message=""))
        first = floor
    # The previous local day may have stopped mid-session; canonical keys
    # deduplicate its catch-up without dropping a partially captured day.
    elif state.last_planned and state.last_planned < today:
        first = max(floor, state.last_planned)
    _backfill(db, ticker, first, today - DAY, today, set(DATASETS))
    previous = state.last_planned
    state.last_planned = today
    if floor > today:
        return
    current = sessions_between(today - timedelta(days=10), today)
    market_day = current[-1] if current else today
    slot = local.replace(tzinfo=None, second=0, microsecond=0, minute=(local.minute // 5) * 5)
    if state.last_capture_slot == slot and not changed_boundary:
        return
    # The latest release remains eligible after market close and over weekends.
    if previous != today or state.last_capture_slot is None or changed_boundary:
        if previous:
            historical_recheck(db, ticker, floor, today, now)
        enqueue(db, ticker, current_jobs(ticker, market_day, set(DATASETS), calendar_day=today), TRACKING,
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
                          (CollectionJob.lease_until.is_(None)) | (CollectionJob.lease_until <= moment)))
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


def catch_up_watchlist(db: Session, tickers: list[str], scheduled_at: datetime, moment: datetime) -> None:
    """Replay a missed nightly trigger while an actual same-day capture is possible."""
    day = _now_local(moment).date()
    threshold = scheduled_at.astimezone(UTC).replace(tzinfo=None)
    for ticker in tickers:
        enqueue(db, ticker, [Batch("options", ticker, day, day)], WATCHLIST, recheck_before=threshold)


def manual_refresh(db: Session, ticker: str, datasets: set[str], *, moment: datetime | None = None,
                   consumer: int = MANUAL) -> list[int]:
    now = moment or utc_now()
    day = _now_local(now).date()
    current = sessions_between(day - timedelta(days=10), day)
    ids = enqueue(db, ticker, current_jobs(ticker, current[-1] if current else day, datasets, calendar_day=day), consumer,
                  recheck_before=now - timedelta(minutes=5))
    if consumer == MANUAL:
        db.execute(update(CollectionTarget).where(CollectionTarget.job_id.in_(ids), CollectionTarget.ticker == ticker,
                   CollectionTarget.status.in_(("setup", "failed"))).values(
                   status="queued", attempts=0, next_at=None, completed_at=None))
    return ids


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
