"""Version the original chart observations and causal indicator inputs in SQLite."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
import json
from math import isfinite

import pandas as pd
from dateutil.relativedelta import relativedelta
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.time import utc_now
from app.data.market_sessions import EASTERN
from app.models.journal import JournalBar, JournalListing
from app.models.journal_schemas import INTRADAY
from app.research.journal_factors import compute_factors
from app.research.sessions import market_bounds
from app.research.journal_identity import alias_on, aliases_for, ensure_listing, observation_day

SOURCE = "yfinance"
BASIS = "Yahoo OHLC with auto_adjust=False; provider share volume"
IDENTITY = "Provider symbol; historical listing identity unverified"
FACTOR_METHOD = "RSI14 MACD12/26/9 EMA20 ATR14 return1 drawdown60 vol20 relvol20, contiguous sessions v3"


def utc_iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def recent_versions(db: Session, listing_id: int, interval: str, session_mode: str,
                    cutoff: datetime | None = None) -> list[JournalBar]:
    query = select(func.max(JournalBar.id)).where(
        JournalBar.listing_id == listing_id, JournalBar.interval == interval,
        JournalBar.session_mode == session_mode,
    )
    if cutoff is not None:
        query = query.where(JournalBar.first_seen_at <= cutoff.astimezone(UTC).replace(tzinfo=None),
                            JournalBar.timestamp <= utc_iso(cutoff))
    return list(db.scalars(select(JournalBar).where(
        JournalBar.id.in_(query.group_by(JournalBar.timestamp))
    ).order_by(JournalBar.timestamp)))


def bar_response(row: JournalBar, ticker: str) -> dict:
    observed = {key: row.observation[key] for key in ("open", "high", "low", "close", "volume", "session")}
    observed["volume_status"] = row.observation.get("volume_status", "reported" if observed["volume"] is not None else "missing")
    identity_source = row.observation.get("identity_source")
    return dict(version_id=row.id, ticker=ticker, listing_id=row.listing_id,
                identity="Dated manual listing assignment" if identity_source else IDENTITY,
                security_id=row.observation.get("security_id"), identity_source=identity_source,
                timestamp=row.timestamp, interval=row.interval, **observed, factors=row.factors,
                source=row.source, basis=row.basis, first_seen_at=utc_iso(row.first_seen_at),
                retrieved_at=utc_iso(row.retrieved_at), revision=row.revision,
                input_checksum=row.digest, indicator_parameters=row.factor_method)


def volume_evidence(volume: int | None, ambiguous_zero: bool) -> dict:
    if ambiguous_zero and volume == 0:
        return {"volume": None, "volume_status": "ambiguous_provider_zero", "adapter_volume": 0}
    return {"volume": volume, "volume_status": "reported" if volume is not None else "missing"}


def parse_provider_bars(frame: pd.DataFrame, interval: str) -> tuple[list[dict], int]:
    records = {}
    skipped = 0
    for raw in frame.to_dict("records"):
        try:
            stamp = pd.Timestamp(raw.get("Datetime", raw.get("Date")))
            if pd.isna(stamp):
                raise ValueError("Missing timestamp")
            if stamp.tzinfo is None:
                if interval in INTRADAY or stamp.time() != datetime.min.time():
                    raise ValueError("Intraday bars require an explicit timezone")
                stamp = stamp.tz_localize(EASTERN)
            o, h, l, c = (float(raw[key]) for key in ("Open", "High", "Low", "Close"))
            if not all(isfinite(v) and v > 0 for v in (o, h, l, c)) or l > min(o, c) or h < max(o, c):
                raise ValueError("Invalid OHLC")
            volume = raw.get("Volume")
            if pd.isna(volume):
                volume = None
            elif not isfinite(float(volume)) or int(volume) != float(volume) or int(volume) < 0:
                raise ValueError("Invalid volume")
            else:
                volume = int(volume)
            moment = utc_iso(stamp.to_pydatetime())
            result = dict(timestamp=moment, open=o, high=h, low=l, close=c, session="regular",
                          **volume_evidence(volume, frame.attrs.get("zero_volume_ambiguous", False)))
        except (ValueError, KeyError, TypeError, OverflowError):
            skipped += 1
            continue
        if moment in records and records[moment] != result:
            raise ValueError("Provider returned conflicting bars for the same timestamp")
        records[moment] = result
    return [records[key] for key in sorted(records)], skipped


def five_day_bars(rows: list[dict]) -> list[dict]:
    # The existing chart groups successive trading bars. Anchor the groups to
    # full provider history and keep the constituent data to reproduce each bar.
    results = []
    for i in range(0, len(rows), 5):
        group = rows[i:i + 5]
        volumes = [r["volume"] for r in group]
        status = ("ambiguous_provider_zero" if any(r.get("volume_status") == "ambiguous_provider_zero" for r in group)
                  else "missing" if None in volumes else "reported")
        results.append(dict(timestamp=group[0]["timestamp"], open=group[0]["open"],
                            high=max(r["high"] for r in group), low=min(r["low"] for r in group),
                            close=group[-1]["close"], volume=sum(volumes) if None not in volumes else None,
                            session="regular", volume_status=status, constituents=group))
    return results


def capture(db: Session, ticker: str, interval: str, session: str, incoming: list[dict],
            retrieved_at: datetime, *, origin: str = "capture") -> list[JournalBar]:
    listing = ensure_listing(db, ticker)
    aliases = aliases_for(db, ticker)
    groups = {}
    for point in incoming:
        if interval in {"1d", "5m"}:
            moment = datetime.fromisoformat(point["timestamp"])
            if interval == "1d":
                bounds = market_bounds(observation_day(point["timestamp"]))
                end = bounds[1] if bounds else None
            else:
                end = moment + timedelta(minutes=5)
            if end and utc_iso(end) > utc_iso(retrieved_at):
                # The first post-close observation creates a final version even if OHLCV is identical.
                point = {**point, "interval_unfinished": True}
        alias = alias_on(aliases, observation_day(point["timestamp"]))
        owner = db.get(JournalListing, alias.listing_id) if alias else listing
        observed = {**point, "source_ticker": ticker, "security_id": owner.security_key,
                    "identity_source": alias.source_url if alias else None}
        groups.setdefault(owner.id, []).append(observed)
    rows = []
    for owner_id, points in groups.items():
        if interval == "5d":
            points = five_day_bars(points)
            for group in points:
                first = group["constituents"][0]
                group.update({k: first[k] for k in ("source_ticker", "security_id", "identity_source")})
        owner = db.get(JournalListing, owner_id)
        prior = recent_versions(db, owner_id, interval, session)
        if owner_id == listing.id:
            prior = [r for r in prior if not alias_on(aliases, observation_day(r.timestamp))]
        rows.extend(_capture_series(db, owner, interval, session, points, retrieved_at, prior))
    pending = db.new
    new_bars = [r for r in rows if r in pending]
    db.flush()
    if interval in {"1d", "5m"}:
        from app.research.review import scan_candidates

        # A recently observed unfinished bar may reappear with identical values after close.
        recent = utc_iso(utc_now() - timedelta(days=2))
        observed = {point["timestamp"] for point in incoming if point["timestamp"] >= recent}
        selected = {row.id for row in new_bars} | {r.id for r in rows if r.timestamp in observed}
        scan_candidates(db, rows, selected, retrieved_at, origin)
    return sorted(rows, key=lambda row: row.timestamp)


def _capture_series(db: Session, listing: JournalListing, interval: str, session: str, incoming: list[dict],
                    retrieved_at: datetime, prior: list[JournalBar]) -> list[JournalBar]:
    previous = {r.timestamp: r for r in prior}
    by_time = {stamp: row.observation for stamp, row in previous.items()}
    receipt = datetime.fromisoformat(utc_iso(retrieved_at)).replace(tzinfo=None)
    changed = False
    for point in incoming:
        stamp = point["timestamp"]
        old = previous.get(stamp)
        if old and receipt < (old.last_confirmed_at or old.retrieved_at):
            continue
        if old and old.observation == point:
            old.last_confirmed_at = receipt
        else:
            changed = True
            by_time[stamp] = point
    expected_previous = [""] + [r.digest for r in prior[:-1]]
    if not changed and all(row.factor_method == FACTOR_METHOD and row.previous_digest == parent
                           for row, parent in zip(prior, expected_previous)):
        return prior
    times = sorted(by_time)
    inputs = [by_time[t] for t in times]
    factors = compute_factors(inputs, interval)
    seen = utc_now()
    last_digest = ""
    rows = []
    for stamp, point, factor in zip(times, inputs, factors, strict=True):
        old = previous.get(stamp)
        if old and (old.previous_digest == last_digest and old.observation == point
                    and old.factors == factor and old.basis == BASIS and old.source == SOURCE
                    and old.factor_method == FACTOR_METHOD):
            row = old
        else:
            revision = old.revision + 1 if old else 1
            content = [listing.id, interval, session, SOURCE, BASIS, FACTOR_METHOD, last_digest,
                       revision, point, factor]
            digest = sha256(json.dumps(content, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
            row = JournalBar(listing_id=listing.id, interval=interval, session_mode=session, timestamp=stamp,
                             revision=revision, first_seen_at=seen,
                             retrieved_at=old.retrieved_at if old and old.observation == point else receipt,
                             last_confirmed_at=((old.last_confirmed_at or old.retrieved_at)
                                                if old and old.observation == point else receipt),
                             source=SOURCE, basis=BASIS, observation=point, factors=factor,
                             previous_digest=last_digest, digest=digest, factor_method=FACTOR_METHOD)
            db.add(row)
        rows.append(row)
        last_digest = row.digest
    return rows


def archived(db: Session, ticker: str, interval: str, session: str, as_of: datetime | None,
             listing_id: int | None) -> list[JournalBar]:
    fallback = db.scalar(select(JournalListing).where(JournalListing.stream_key == f"symbol:{ticker}"))
    aliases = aliases_for(db, ticker, as_of)
    permitted = {a.listing_id for a in aliases}
    if fallback:
        permitted.add(fallback.id)
    if listing_id is not None:
        if listing_id not in permitted:
            return []
        return recent_versions(db, listing_id, interval, session, as_of)
    result = []
    for owner_id in permitted:
        for row in recent_versions(db, owner_id, interval, session, as_of):
            match = alias_on(aliases, observation_day(row.timestamp))
            if owner_id == (match.listing_id if match else (fallback.id if fallback else None)):
                result.append(row)
    return sorted(result, key=lambda row: row.timestamp)


def requested_period(period: str, interval: str, session: str, bounded: bool) -> str:
    if interval == "5d":
        return "max"
    if not bounded and period != "max":
        return period
    if interval == "1m":
        return "7d"
    if interval in INTRADAY:
        return "2y" if interval == "1h" and session == "regular" else "60d"
    return "max"


def select_window(rows: list[JournalBar], start: date | None, end: date | None, period: str,
                  anchor: datetime) -> list[JournalBar]:
    local_day = anchor.astimezone(EASTERN).date()
    end = end or local_day
    if start is None and period != "max":
        offsets = {"1d": timedelta(0), "5d": timedelta(days=4), "7d": timedelta(days=6),
                   "60d": timedelta(days=59), "1mo": relativedelta(months=1), "3mo": relativedelta(months=3),
                   "6mo": relativedelta(months=6), "1y": relativedelta(years=1),
                   "2y": relativedelta(years=2), "5y": relativedelta(years=5)}
        start = end - offsets[period]
    result = []
    for row in rows:
        day = datetime.fromisoformat(row.timestamp).astimezone(EASTERN).date()
        if day <= end and (start is None or day >= start):
            result.append(row)
    return result
