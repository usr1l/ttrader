"""Freeze comparison rows, documentary evidence and source coverage together."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.journal import JournalBar
from app.models.review import ComparisonPin, Investigation
from app.models.review_schemas import InvestigationDefinition
from app.research.journal import find_revision, render_entry, timeline
from app.research.journal_bars import archived, utc_iso
from app.research.journal_identity import observation_day
from app.research.sessions import market_bounds, sessions_between
from app.research.source_evidence import source_versions


def _note_ref(entry: dict, stance: str) -> dict:
    return dict(
        entry_id=entry["id"],
        revision=entry["revision"],
        stance=stance,
        ticker=entry["ticker"],
        event_date=entry["event_date"],
        event_at=entry["event_at"],
        category=entry["category"],
        note=entry["note"],
        created_at=entry["created_at"],
        edited_at=entry["edited_at"],
        source_urls=entry["source_urls"],
        attachments=entry["attachments"],
        bar_version_id=entry["saved_bar"]["version_id"] if entry["saved_bar"] else None,
    )


def _category_events(db, definition, ticker, evidence):
    matches = defaultdict(list)
    offset = 0
    while True:
        entries = timeline(db, ticker, definition.as_of, offset, 300)
        for note in entries:
            if note["category"].casefold() != definition.category.casefold():
                continue
            day = (
                date.fromisoformat(note["event_date"])
                if note["event_date"]
                else observation_day(note["event_at"])
            )
            if definition.start <= day <= definition.end:
                key = (note["id"], note["revision"])
                evidence.setdefault(key, _note_ref(note, "event"))
                matches[day].append(dict(entry_id=key[0], revision=key[1]))
        if len(entries) < 300:
            return matches
        offset += len(entries)


def _source_events(db, definition, ticker):
    from app.research.manual_imports import covered_days

    matches, unknown, facts = defaultdict(list), set(), {}
    filters = {key: getattr(definition, key) for key in ("source", "venue", "condition")}
    coverage = (
        covered_days(db, ticker, definition.category, **filters, as_of=definition.as_of)
        if all(filters.values())
        else {}
    )
    coverage = {d: ids for d, ids in coverage.items() if definition.start <= d <= definition.end}
    offset = 0
    while True:
        chunk = source_versions(
            db,
            dataset=definition.category,
            scope=f"provider-symbol:{ticker}",
            start=definition.start,
            end=definition.end,
            as_of=definition.as_of,
            limit=500,
            offset=offset,
        )
        for fact in chunk:
            day = date.fromisoformat(fact["day"])
            values = fact["values"] or {}
            if fact["status"] == "withdrawn":
                facts[fact["id"]] = fact
                continue
            criteria = {**{k: v for k, v in filters.items() if v is not None}, **definition.match_fields}
            if any(
                values.get(k) is not None
                and (values[k] != v or isinstance(values[k], bool) != isinstance(v, bool))
                for k, v in criteria.items()
            ):
                continue
            facts[fact["id"]] = fact
            if values.get("classification") != "observation":
                continue
            if any(k not in values or values[k] is None for k in criteria):
                unknown.add(day)
            else:
                matches[day].append(fact["id"])
        if len(chunk) < 500:
            break
        offset += len(chunk)
    # Retain the versioned declarations that establish absent events on a date.
    wanted = {v for ids in coverage.values() for v in ids}
    offset = 0
    while wanted:
        page = source_versions(
            db,
            dataset="manual_coverage",
            scope=f"provider-symbol:{ticker}",
            start=definition.start,
            end=definition.end,
            as_of=definition.as_of,
            limit=500,
            offset=offset,
        )
        for declaration in page:
            if declaration["id"] in wanted:
                facts[declaration["id"]] = declaration
                wanted.remove(declaration["id"])
        if len(page) < 500:
            break
        offset += len(page)
    return matches, unknown, coverage, facts


def _daily(db, ticker, cutoff):
    return {observation_day(b.timestamp): b for b in archived(db, ticker, "1d", "regular", cutoff, None)}


def _actions(db, ticker, definition, end):
    actions = defaultdict(list)
    offset = 0
    while True:
        page = source_versions(db, dataset="corporate_actions", ticker=ticker, start=definition.start,
                               end=end, as_of=definition.as_of, limit=500, offset=offset)
        for row in page:
            if row["status"] == "reported":
                actions[date.fromisoformat(row["day"])].append(row)
        if len(page) < 500:
            return actions
        offset += len(page)


def _window_actions(days, observations, actions, facts):
    ids = []
    mixed_split_basis = False
    for day in days[1:]:
        for action in actions.get(day, ()):
            facts[action["id"]] = action
            ids.append(action["id"])
            if action["values"].get("kind") == "splits":
                opened = market_bounds(day)[0].replace(tzinfo=None)
                mixed_split_basis |= any(b.retrieved_at < opened for b in observations)
    return ids, mixed_split_basis


def _comparable_window(bars, days, cutoff):
    observations = [bars.get(d) for d in days]
    if any(b is None for b in observations):
        return None
    identities = {(b.listing_id, b.source, b.basis) for b in observations}
    if len(identities) != 1:
        return None
    for day, bar in zip(days, observations):
        close = market_bounds(day)[1]
        if close > bar.retrieved_at.replace(tzinfo=UTC) or cutoff and close > cutoff:
            return None
    return observations


def _identity_status(bars: list[JournalBar]) -> str:
    if not bars:
        return "unavailable"
    if len({(bar.listing_id, bar.observation.get("security_id")) for bar in bars}) > 1:
        return "mixed_listings"
    if all(bar.observation.get("identity_source") and bar.observation.get("security_id") for bar in bars):
        return "verified_listing"
    return "provider_symbol"


def _bar_ref(bar: JournalBar) -> dict:
    return dict(
        version_id=bar.id,
        listing_id=bar.listing_id,
        timestamp=bar.timestamp,
        revision=bar.revision,
        ticker=bar.observation["source_ticker"],
        close=bar.observation["close"],
        source=bar.source,
        basis=bar.basis,
        checksum=bar.digest,
        first_seen_at=utc_iso(bar.first_seen_at),
        retrieved_at=utc_iso(bar.retrieved_at),
        identity_source=bar.observation.get("identity_source"),
        security_id=bar.observation.get("security_id"),
    )


def _return(start, end):
    a, b = start.observation["close"], end.observation["close"]
    return 100 * (b - a) / a


def _signed_match(move, threshold, direction):
    if direction == "up":
        return move >= threshold
    if direction == "down":
        return move <= -threshold
    return abs(move) >= threshold


def comparison(db: Session, definition: InvestigationDefinition) -> dict:
    benchmark = _daily(db, definition.benchmark, definition.as_of)
    # Include enough calendar days for the previous close and forward trading sessions.
    action_end = definition.end + timedelta(days=2 * definition.horizon_sessions + 20)
    calendar = sessions_between(
        definition.start - timedelta(days=16),
        action_end,
    )
    indices = {d: i for i, d in enumerate(calendar)}
    benchmark_actions = _actions(db, definition.benchmark, definition, action_end)
    expected_days = [d for d in calendar if definition.start <= d <= definition.end]
    excluded = {(e.ticker, e.date): e.reason for e in definition.exclusions}
    evidence, facts, versions, rows = {}, {}, {}, []
    for link in definition.evidence:
        item, note = find_revision(db, link.entry_id, link.revision, definition.as_of)
        evidence[(item.id, note.revision)] = _note_ref(
            render_entry(db, item, note, definition.as_of), link.stance
        )

    source_evidence = []
    if definition.source_evidence:
        for link in definition.source_evidence:
            selected = source_versions(
                db, version_id=link.version_id, history=True, as_of=definition.as_of, limit=1
            )
            if not selected:
                raise HTTPException(
                    422, f"Source evidence version {link.version_id} is unavailable at this cutoff"
                )
            fact = selected[0]
            facts[link.version_id] = fact
            source_evidence.append(
                dict(
                    version_id=link.version_id,
                    stance=link.stance,
                    source_url=fact["source_url"],
                    dataset=fact["dataset"],
                    sha256=fact["sha256"],
                    available_at=fact["available_at"],
                )
            )

    documented = set()
    documented_days = set()
    security_days = set()
    for ticker in definition.tickers:
        bars = _daily(db, ticker, definition.as_of)
        actions = benchmark_actions if ticker == definition.benchmark else _actions(db, ticker, definition, action_end)
        notes = (
            _category_events(db, definition, ticker, evidence)
            if definition.event_type == "journal_category"
            else {}
        )
        matches, ambiguous, coverage = {}, set(), {}
        if definition.event_type == "source_observation":
            matches, ambiguous, coverage, source_facts = _source_events(db, definition, ticker)
            facts.update(source_facts)
        # Keep non-trading-day examples in the evidence even when no return is estimable.
        for day in sorted(set(expected_days) | set(notes) | set(matches)):
            refs = notes.get(day, [])
            source_ids = matches.get(day, [])
            documented.update(("entry", x["entry_id"], x["revision"]) for x in refs)
            documented.update(("source", i) for i in source_ids)
            if day in indices and (refs or source_ids):
                documented_days.add(day)
                security_days.add((ticker, day))
            event = (
                True if refs or source_ids else (False if day in coverage and day not in ambiguous else None)
            )
            row = dict(
                ticker=ticker,
                date=day.isoformat(),
                group="excluded",
                event=event,
                move_pct=None,
                forward_return_pct=None,
                benchmark_return_pct=None,
                reason=None,
                bar_version_ids=[],
                benchmark_version_ids=[],
                identity_status="unavailable",
                benchmark_identity_status="unavailable",
                entry_refs=refs,
                source_version_ids=source_ids,
                coverage_version_ids=coverage.get(day, []),
            )
            rows.append(row)
            reason = excluded.get((ticker, day))
            index = indices.get(day)
            if reason or index is None:
                row["reason"] = reason or "Event date is outside an exchange session"
                continue
            stock_days = calendar[index - 1 : index + definition.horizon_sessions + 1]
            benchmark_days = stock_days[1:]
            stock_window = _comparable_window(bars, stock_days, definition.as_of)
            benchmark_window = _comparable_window(benchmark, benchmark_days, definition.as_of)
            observed = [bars[d] for d in stock_days if d in bars]
            benchmark_observed = [benchmark[d] for d in benchmark_days if d in benchmark]
            action_ids, mixed = _window_actions(stock_days, observed, actions, facts)
            benchmark_action_ids, benchmark_mixed = _window_actions(benchmark_days, benchmark_observed, benchmark_actions, facts)
            for b in observed + benchmark_observed:
                if b.id not in versions:
                    versions[b.id] = _bar_ref(b)
            row.update(
                bar_version_ids=[b.id for b in observed],
                benchmark_version_ids=[b.id for b in benchmark_observed],
                identity_status=_identity_status(observed),
                benchmark_identity_status=_identity_status(benchmark_observed),
                action_version_ids=action_ids,
                benchmark_action_version_ids=benchmark_action_ids,
            )
            if mixed or benchmark_mixed:
                row["reason"] = "A known split separates price captures with unverified common share basis"
                continue
            if not stock_window or not benchmark_window:
                row["reason"] = (
                    "Incomplete daily return window or changed listing/data basis"
                    if not stock_window
                    else "Incomplete benchmark window or changed listing/data basis"
                )
                continue
            change = _return(stock_window[0], stock_window[1])
            if definition.event_type == "price_move":
                event = _signed_match(
                    change, definition.event_move_pct or definition.move_pct, definition.direction
                )
            outcome = _return(stock_window[1], stock_window[-1])
            benchmark_return = _return(benchmark_window[0], benchmark_window[-1])
            group = (
                "match"
                if event
                else "unknown"
                if event is None
                else "control"
                if abs(change) >= definition.move_pct
                else "ordinary"
            )
            row.update(
                event=event,
                move_pct=change,
                forward_return_pct=outcome,
                benchmark_return_pct=benchmark_return,
                group=group,
                reason="Source coverage cannot establish event absence" if event is None else None,
            )

    eligible = sum(r["group"] != "excluded" for r in rows)
    unknown = sum(r["group"] == "unknown" for r in rows)
    complete = definition.event_type != "journal_category" and not unknown
    if definition.event_type == "source_observation" and not all(
        (definition.source, definition.venue, definition.condition)
    ):
        complete = False
    if definition.event_type == "source_observation" and (
        not eligible or any(not r["coverage_version_ids"] for r in rows if r["group"] != "excluded")
    ):
        complete = False
    coverage_note = (
        f"{len(documented)} documented examples across {len(documented_days)} trading dates. Event frequency unknown."
        if not complete
        else "Denominator covers comparison rows with verified event status and complete return windows."
    )
    unresolved = sum(
        r["identity_status"] != "verified_listing" or r["benchmark_identity_status"] != "verified_listing"
        for r in rows
        if r["group"] != "excluded"
    )
    if unresolved:
        coverage_note += (
            f" {unresolved} eligible comparisons use provider symbols with unverified historical listing "
            "identity for the security or benchmark."
        )
    summary = dict(
        return_basis="Quoted closing prices, excluding cash distributions",
        eligible=eligible,
        unresolved_identity_rows=unresolved,
        matches=sum(r["group"] == "match" for r in rows),
        ordinary=sum(r["group"] == "ordinary" for r in rows),
        controls=sum(r["group"] == "control" for r in rows),
        excluded=sum(r["group"] == "excluded" for r in rows),
        unknown=unknown,
        documented_examples=len(documented),
        documented_days=len(documented_days),
        documented_security_days=len(security_days),
        denominator=eligible if complete else None,
        coverage_note=coverage_note,
    )
    return dict(
        summary=summary,
        snapshot=dict(
            rows=rows,
            evidence=list(evidence.values()),
            bar_versions=list(versions.values()),
            source_versions=list(facts.values()),
            source_evidence=source_evidence,
        ),
    )


def pin_view(inv: Investigation, pin: ComparisonPin):
    return dict(
        id=pin.id,
        investigation_id=inv.id,
        created_at=utc_iso(pin.created_at),
        definition=inv.definition,
        summary=pin.summary,
        **pin.snapshot,
    )


def investigation_view(db, inv):
    pins = db.execute(
        select(ComparisonPin.id, ComparisonPin.created_at, ComparisonPin.summary)
        .where(ComparisonPin.investigation_id == inv.id)
        .order_by(ComparisonPin.id.desc())
    )
    return dict(
        id=inv.id,
        created_at=utc_iso(inv.created_at),
        definition=inv.definition,
        pins=[dict(id=p.id, created_at=utc_iso(p.created_at), summary=p.summary) for p in pins],
    )
