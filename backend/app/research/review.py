"""Evaluate immutable bars and retain every trigger behind a review decision."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session, aliased

from app.common.time import utc_now
from app.models.journal import JournalBar
from app.models.journal_schemas import JournalDraft, JournalView
from app.models.review import ReviewCandidate, ReviewDecision, ReviewRuleVersion, ReviewTrigger
from app.models.review_schemas import Decision, Rules
from app.research.journal import save
from app.research.journal_identity import observation_day
from app.research.sessions import market_bounds, sessions_between


def rules(db: Session) -> Rules:
    stored = db.scalar(select(ReviewRuleVersion).order_by(ReviewRuleVersion.version.desc()).limit(1))
    return Rules(version=stored.version, **stored.parameters) if stored else Rules()


def ensure_rule(db: Session, config: Rules) -> None:
    db.execute(
        insert(ReviewRuleVersion)
        .values(version=config.version, parameters=config.model_dump(exclude={"version"}))
        .on_conflict_do_nothing(index_elements=["version"])
    )


def change_rules(db: Session, proposed: Rules) -> Rules:
    ensure_rule(db, Rules())  # serialize local writers before checking the expected version
    current = rules(db)
    if proposed.version != current.version:
        raise HTTPException(409, "Rules changed since this version was loaded")
    if proposed != current:
        proposed = proposed.model_copy(update={"version": current.version + 1})
        ensure_rule(db, proposed)
    db.commit()
    return proposed


def crossed(previous: float, value: float, threshold: float) -> str | None:
    if previous <= threshold < value:
        return "up"
    if previous >= threshold > value:
        return "down"
    return None


def _triggers(series, index, cfg, session_index):
    bar = series[index]
    prev = series[index - 1] if index else None
    if prev is None:
        return
    stamp = datetime.fromisoformat(bar.timestamp)
    day, prev_day = observation_day(bar.timestamp), observation_day(prev.timestamp)
    if bar.interval == "1d":
        if day not in session_index or session_index.get(prev_day) != session_index[day] - 1:
            return
        name, threshold = "daily_move", cfg.daily_move_pct
    else:
        if (
            stamp - datetime.fromisoformat(prev.timestamp) != timedelta(minutes=5)
            or day != prev_day
            or bar.observation["session"] != prev.observation["session"]
        ):
            return
        name, threshold = "five_minute_move", cfg.five_minute_move_pct
    pair = [prev.id, bar.id]
    diff = 100 * (bar.observation["close"] - prev.observation["close"]) / prev.observation["close"]
    if abs(diff) >= threshold:
        yield name, diff, pair
    if bar.interval == "1d" and index >= 20 and bar.observation["volume"] is not None:
        baseline = series[index - 20 : index]
        days = [session_index.get(observation_day(b.timestamp)) for b in baseline]
        vols = [b.observation["volume"] for b in baseline]
        if (
            days == list(range(session_index[day] - 20, session_index[day]))
            and None not in vols
            and sum(vols)
        ):
            multiple = bar.observation["volume"] / (sum(vols) / 20)
            if multiple >= cfg.volume_multiple:
                yield "daily_volume", multiple, [r.id for r in baseline] + [bar.id]
    rsi, old_rsi = bar.factors.get("rsi"), prev.factors.get("rsi")
    if rsi is not None and old_rsi is not None:
        for name, threshold in (("rsi_low", cfg.rsi_low), ("rsi_high", cfg.rsi_high)):
            direction = crossed(old_rsi, rsi, threshold)
            if direction:
                yield name + "_" + direction, rsi, pair
    hist, old_hist = bar.factors.get("histogram"), prev.factors.get("histogram")
    if cfg.macd_cross and hist is not None and old_hist is not None:
        direction = crossed(old_hist, hist, 0)
        if direction:
            yield "macd_" + direction, hist, pair


def scan_candidates(
    db: Session, rows: list[JournalBar], selected: set[int], retrieved: datetime, origin: str = "capture"
) -> None:
    if not selected or not rows or rows[0].interval not in {"1d", "5m"}:
        return
    if retrieved.tzinfo is None:
        retrieved = retrieved.replace(tzinfo=UTC)
    now = utc_now().replace(tzinfo=UTC)
    config = rules(db)
    series = defaultdict(list)
    for row in rows:
        series[(row.listing_id, row.interval, row.session_mode)].append(row)
    for group in series.values():
        group.sort(key=lambda r: r.timestamp)
        first, last = (observation_day(r.timestamp) for r in (group[0], group[-1]))
        sessions = {d: i for i, d in enumerate(sessions_between(first, last))}
        signals = []
        for index, bar in enumerate(group):
            if bar.id not in selected:
                continue
            day = observation_day(bar.timestamp)
            if day not in sessions:
                continue
            close = (
                market_bounds(day)[1]
                if bar.interval == "1d"
                else datetime.fromisoformat(bar.timestamp) + timedelta(minutes=5)
            )
            # A cached partial bar cannot become complete just because the clock advanced.
            if close > min(retrieved, now, bar.retrieved_at.replace(tzinfo=UTC)):
                continue
            fresh_window = timedelta(days=1) if bar.interval == "1d" else timedelta(minutes=10)
            kind = "current" if origin != "historical" and now - close <= fresh_window else "historical"
            for name, value, ids in _triggers(group, index, config, sessions):
                signals.append((bar, day, kind, name, value, ids))
        if not signals:
            continue
        ensure_rule(db, config)
        pending_ids = {s[0].id for s in signals}
        existing = set()
        # Bound parameters for long backfills on SQLite builds with smaller limits.
        ordered = sorted(pending_ids)
        for n in range(0, len(ordered), 400):
            existing.update(
                db.execute(
                    select(ReviewTrigger.bar_version_id, ReviewTrigger.rule).where(
                        ReviewTrigger.rule_version == config.version,
                        ReviewTrigger.bar_version_id.in_(ordered[n : n + 400]),
                    )
                ).all()
            )
        episodes = {}
        for bar, day, kind, name, value, ids in signals:
            if (bar.id, name) in existing:
                continue
            ticker = bar.observation["source_ticker"]
            key = (ticker, bar.listing_id, day, kind)
            if key not in episodes:
                identity = dict(ticker=ticker, listing_id=bar.listing_id, event_date=day, origin=kind)
                db.execute(
                    insert(ReviewCandidate)
                    .values(**identity, status="pending", annotation="", created_at=now.replace(tzinfo=None))
                    .on_conflict_do_nothing()
                )
                episodes[key] = db.scalar(select(ReviewCandidate.id).filter_by(**identity))
            db.execute(
                insert(ReviewTrigger)
                .values(
                    candidate_id=episodes[key],
                    bar_version_id=bar.id,
                    rule_version=config.version,
                    rule=name,
                    value=value,
                    input_version_ids=ids,
                )
                .on_conflict_do_nothing()
            )


def render_candidates(db: Session, rows: list[ReviewCandidate]) -> list[dict]:
    if not rows:
        return []
    triggers = defaultdict(list)
    keys = [c.id for c in rows]
    for n in range(0, len(keys), 400):
        later = aliased(JournalBar)
        correction = (
            select(func.max(later.id))
            .where(
                later.listing_id == JournalBar.listing_id,
                later.interval == JournalBar.interval,
                later.session_mode == JournalBar.session_mode,
                later.timestamp == JournalBar.timestamp,
                later.revision > JournalBar.revision,
            )
            .correlate(JournalBar)
            .scalar_subquery()
        )
        query = (
            select(ReviewTrigger, JournalBar, ReviewRuleVersion.parameters, correction)
            .join(JournalBar, JournalBar.id == ReviewTrigger.bar_version_id)
            .join(ReviewRuleVersion, ReviewRuleVersion.version == ReviewTrigger.rule_version)
            .where(ReviewTrigger.candidate_id.in_(keys[n : n + 400]))
            .order_by(JournalBar.timestamp, ReviewTrigger.id)
        )
        for t, b, parameters, corrected in db.execute(query):
            triggers[t.candidate_id].append(
                dict(
                    rule=t.rule,
                    rule_version=t.rule_version,
                    bar_version_id=b.id,
                    timestamp=b.timestamp,
                    interval=b.interval,
                    value=t.value,
                    input_version_ids=t.input_version_ids,
                    bar_revision=b.revision,
                    source=b.source,
                    checksum=b.digest,
                    rule_parameters=parameters,
                    superseded_by_version_id=corrected,
                )
            )
    return [
        dict(
            id=r.id,
            ticker=r.ticker,
            listing_id=r.listing_id,
            event_date=r.event_date,
            origin=r.origin,
            status=r.status,
            annotation=r.annotation,
            entry_id=r.entry_id,
            triggers=triggers[r.id],
        )
        for r in rows
    ]


def decide(db: Session, candidate_id: int, change: Decision) -> dict:
    # Acquire the SQLite writer lock before examining a decision or creating its note.
    check = db.execute(
        update(ReviewCandidate)
        .where(ReviewCandidate.id == candidate_id)
        .values(status=ReviewCandidate.status)
    )
    if check.rowcount != 1:
        raise HTTPException(404, "Review candidate does not exist")
    row = db.get(ReviewCandidate, candidate_id)
    status = change.status or row.status
    annotation = change.annotation if change.annotation is not None else row.annotation
    if row.status == status and row.annotation == annotation:
        return render_candidates(db, [row])[0]
    row.status, row.annotation = status, annotation
    db.add(ReviewDecision(candidate_id=row.id, status=status, annotation=annotation, decided_at=utc_now()))
    if status == "accepted" and not row.entry_id:
        trigger = db.scalar(
            select(ReviewTrigger)
            .where(ReviewTrigger.candidate_id == row.id)
            .order_by(ReviewTrigger.id)
            .limit(1)
        )
        bar = db.get(JournalBar, trigger.bar_version_id)
        draft = JournalDraft(
            ticker=row.ticker,
            category="Reviewed candidate",
            bar_version_id=bar.id,
            request_id=uuid5(NAMESPACE_URL, f"ttrader/review/{row.id}"),
            note=annotation or f"Accepted {trigger.rule} on {row.event_date}.",
            view=JournalView(listing_id=bar.listing_id, interval=bar.interval, session=bar.session_mode),
        )
        row.entry_id = save(db, draft, commit=False)["id"]
    db.commit()
    return render_candidates(db, [row])[0]
