"""Count stored observations independently of queue attempts and overlapping jobs."""
from __future__ import annotations

from datetime import date

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.models.journal import JournalBar
from app.models.market_structure import FailBalance, ResearchImport, ShortInterest, ShortSaleVolume
from app.models.source_evidence import SourceEvidence, SourceScope
from app.research.source_evidence import latest_evidence_query


def _window(query, day, start, end):
    if start:
        query = query.where(day >= start)
    if end:
        query = query.where(day <= end)
    return query


def measurements(db: Session, ticker: str, dataset: str | None, interval: str | None,
                 start: date | None, end: date | None) -> dict:
    result = {}
    if dataset in (None, "daily_prices", "minute_prices"):
        q = select(JournalBar.interval, func.min(JournalBar.timestamp), func.max(JournalBar.timestamp),
                   func.count(func.distinct(JournalBar.timestamp)), func.max(JournalBar.first_seen_at)).where(
                   JournalBar.observation["source_ticker"].as_string() == ticker, JournalBar.session_mode == "regular",
                   JournalBar.interval.in_(("1d", "1m", "5m")))
        if start:
            q = q.where(JournalBar.timestamp >= start.isoformat())
        if end:
            q = q.where(func.substr(JournalBar.timestamp, 1, 10) <= end.isoformat())
        for size, a, b, n, seen in db.execute(q.group_by(JournalBar.interval)):
            ds = "daily_prices" if size == "1d" else "minute_prices"
            if dataset in (None, ds) and interval in (None, size):
                result[(ds, size)] = (date.fromisoformat(a[:10]), date.fromisoformat(b[:10]), n, seen)
    if interval:
        return result

    for ds, model, day in (("short_interest", ShortInterest, ShortInterest.settlement_date),
                           ("short_volume", ShortSaleVolume, ShortSaleVolume.trade_date),
                           ("fails", FailBalance, FailBalance.settlement_date)):
        if dataset not in (None, ds):
            continue
        q = select(func.min(day), func.max(day), func.count(model.id),
                   func.max(ResearchImport.retrieved_at)).join(ResearchImport).where(model.ticker == ticker)
        first, last, count, seen = db.execute(_window(q, day, start, end)).one()
        if count:
            result[(ds, "")] = (first, last, count, seen)

    # Price receipt rows describe windows, not individual bars. FINRA and SEC
    # report counts above use the existing normalized latest-value views.
    dedicated = ("daily_prices", "minute_prices", "short_interest", "short_volume", "fails")
    if dataset in dedicated:
        return result
    scopes = select(SourceScope.scope).where(SourceScope.ticker == ticker)
    filters = [SourceEvidence.dataset.not_in(dedicated),
               or_(SourceEvidence.scope == "market", SourceEvidence.scope.in_(scopes))]
    if dataset:
        filters.append(SourceEvidence.dataset == dataset)
    latest = latest_evidence_query(*filters).subquery()
    values = latest.c["values"]
    reported_day = case((values.is_not(None), latest.c.day))
    q = select(latest.c.dataset, func.min(reported_day), func.max(reported_day), func.count(values),
               func.max(latest.c.first_seen_at))
    for name, first, last, n, seen in db.execute(_window(q, latest.c.day, start, end).group_by(latest.c.dataset)):
        result[(name, "")] = (first, last, n, seen)
    return result
