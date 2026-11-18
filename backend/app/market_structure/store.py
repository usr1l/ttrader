from __future__ import annotations

import hashlib
from bisect import bisect_right, insort
from datetime import UTC, date, datetime
from decimal import Decimal
from itertools import groupby
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.market_structure.parsers import parse_fails_document
from app.market_structure.revisions import active_versions, cutoff_utc, ingest, record_error, version_query
from app.models.market_structure import ResearchImport, ResearchRelease, ResearchRowVersion
from app.models.research_schemas import (
    BalanceEvidence, FailsResponse, FailPoint, PublicRowVersion, ShortActivityResponse, ShortInterestPoint,
    ShortVolumePoint, SourceStatus,
)


def sources(db: Session, ticker: str, datasets: list[str], cutoff: datetime | None = None) -> list[SourceStatus]:
    stmt = (select(ResearchImport, ResearchRelease).join(ResearchRelease)
            .where(ResearchImport.ticker == ticker, ResearchImport.dataset.in_(datasets))
            .order_by(ResearchRelease.observed_at.desc(), ResearchRelease.id.desc()))
    if cutoff is not None:
        stmt = stmt.where(ResearchRelease.observed_at <= cutoff_utc(cutoff))
    result = {}
    for item, release in db.execute(stmt):
        key = (item.dataset, item.source_url)
        if key in result:
            continue
        entry = SourceStatus.model_validate(item)
        if cutoff is not None:
            entry.retrieved_at = release.observed_at
        if release.status not in {"legacy", "unchanged"}:
            entry.status = release.status
        entry.error = release.error
        result[key] = entry
    return sorted(result.values(), key=lambda source: source.retrieved_at, reverse=True)


def short_activity(db: Session, ticker: str, cutoff: datetime | None = None) -> ShortActivityResponse:
    interest = active_versions(db.execute(version_query(ticker, "short_interest", cutoff)))
    volume = active_versions(db.execute(version_query(ticker, "short_volume", cutoff)))
    volume_points = []
    for (day, _), (version, _, _) in sorted(volume.items()):
        values = version.values
        total = Decimal(str(values["total_volume"]))
        volume_points.append(ShortVolumePoint(trade_date=day, **values,
                             short_ratio=float(Decimal(str(values["short_volume"])) / total) if total else None,
                             version_id=version.id))
    return ShortActivityResponse(
        ticker=ticker, short_interest=[ShortInterestPoint(settlement_date=day, **version.values, version_id=version.id)
                                      for (day, _), (version, _, _) in sorted(interest.items())],
        short_volume=volume_points, sources=sources(db, ticker, ["short_interest", "short_volume"], cutoff),
        notes=[
            "Short interest is a twice-monthly reported position, published with a delay.",
            "Daily short-sale volume covers FINRA-reported off-exchange trades. The denominator is the file's total volume.",
            "Short exempt volume is a subset of short volume. Daily short volume does not measure positions remaining open.",
            "No complete fund-by-fund short-position inventory or live borrow data is supplied.",
        ],
    )


def _release_baselines(history, cusip, selected_versions):
    """Rank a surviving revision using only earlier dates known at its release."""
    by_day = {}
    baselines = {}
    relevant = (record for record in history if record[0].cusip == cusip)
    for _, batch in groupby(relevant, key=lambda record: record[1].id):
        selected = set()
        for row, release, artifact in batch:
            by_source = by_day.setdefault(row.measurement_date, {})
            if row.values is None:
                by_source.pop(artifact.source_url, None)
            else:
                by_source[artifact.source_url] = ((release.observed_at, release.id), row.values["quantity"])
            if row.id in selected_versions:
                selected.add(row.measurement_date)
        if not selected:
            continue
        prior = []
        previous = None
        for day in sorted(by_day):
            if not by_day[day]:
                continue
            _, quantity = max(by_day[day].values())
            if day in selected:
                rank = 100 * bisect_right(prior, quantity) / len(prior) if prior else None
                baselines[day] = (rank, len(prior), previous)
            insort(prior, quantity)
            previous = quantity
    return baselines


def fails(db: Session, ticker: str, cusip: str | None = None, cutoff: datetime | None = None) -> FailsResponse:
    history = db.execute(version_query(ticker, "fails", cutoff)).all()
    active = active_versions(history)
    keys = sorted(active)
    cusips = sorted({key[1] for key in keys})
    selected = cusip if cusip in cusips else (keys[-1][1] if keys and cusip is None else None)
    selected_keys = [key for key in keys if key[1] == selected]
    quantities = sorted(active[key][0].values["quantity"] for key in selected_keys)
    historical = (_release_baselines(history, selected, {active[key][0].id for key in selected_keys})
                  if cutoff else {})
    points = []
    previous = None
    for key in selected_keys:
        version = active[key][0]
        quantity = version.values["quantity"]
        if cutoff:
            rank, count, previous = historical[key[0]]
        else:
            rank = 100 * bisect_right(quantities, quantity) / len(quantities)
            count = len(quantities)
        points.append(FailPoint(
            settlement_date=key[0], cusip=key[1], quantity=quantity,
            change=quantity - previous if previous is not None else None,
            percentile=rank, baseline_count=count, reference_price=version.values["reference_price"],
            version_id=version.id,
        ))
        previous = quantity
    return FailsResponse(
        ticker=ticker, cusips=cusips, selected_cusip=selected, records=points,
        sources=sources(db, ticker, ["fails"], cutoff), notes=[
            "Each value is the outstanding fail balance on a settlement date. Consecutive balances must not be summed.",
            "Changes compare reported observations, which may not be consecutive settlement days. Missing records remain unfilled.",
            "The reference price is the SEC file's previous-day closing price, when available.",
            "Balances do not reveal individual fail ages, short-seller identities, or evidence of naked shorting.",
            ("Ranks compare earlier settlement dates using revisions known when each balance version first appeared. A rank requires one prior observation."
             if cutoff else "Retrospective percentiles use every loaded observation, including later settlement dates."),
        ],
    )


def row_versions(db: Session, ticker: str, dataset: str, day: date, cusip: str | None, cutoff: datetime | None):
    query = version_query(ticker, dataset, cutoff).where(ResearchRowVersion.measurement_date == day)
    if cusip is not None:
        query = query.where(ResearchRowVersion.cusip == cusip)
    return [PublicRowVersion(
        version_id=version.id, release_id=release.id, dataset=dataset, ticker=ticker, measurement_date=day,
        cusip=version.cusip or None, status="withdrawn" if version.values is None else "reported",
        values=version.values, source_url=item.source_url, checksum=item.checksum,
        available_at=release.observed_at.replace(tzinfo=UTC), import_id=item.id, legacy=release.status == "legacy",
    ) for version, release, item in db.execute(query)]


def balance_evidence(db: Session, ticker: str, day: date, cusip: str, cutoff: datetime | None) -> BalanceEvidence:
    history = db.execute(version_query(ticker, "fails", cutoff).where(ResearchRowVersion.measurement_date == day)).all()
    active = active_versions(history)
    if (day, cusip) in active:
        row, release, artifact = active[(day, cusip)]
        return BalanceEvidence(status="reported", quantity=row.values["quantity"], version_id=row.id,
                               release_id=release.id, source_url=artifact.source_url, checksum=artifact.checksum)
    # Only a previous official assertion for the same ticker, CUSIP and exact
    # day supplies a dated identity here. Never use a current symbol lookup.
    identities = {v.cusip: v.id for v, r, _ in history if r.verified_days and v.values is not None}
    unknown = BalanceEvidence(status="unknown", quantity=None)
    if set(identities) != {cusip} or day < date(2008, 9, 16):
        return unknown
    stmt = (select(ResearchRelease, ResearchImport).join(ResearchImport)
            .where(ResearchImport.ticker == ticker, ResearchImport.dataset == "fails",
                   ResearchRelease.status.notin_(("error", "unchanged"))).order_by(ResearchRelease.observed_at.desc(), ResearchRelease.id.desc()))
    if cutoff:
        stmt = stmt.where(ResearchRelease.observed_at <= cutoff_utc(cutoff))
    seen = set()
    evidence = unknown
    for release, artifact in db.execute(stmt):
        if artifact.source_url in seen:
            continue
        seen.add(artifact.source_url)
        if day.isoformat() not in release.verified_days:
            continue
        # A CUSIP present under a different symbol also defeats an absence
        # inference. Recheck the complete archived file across all symbols.
        if not artifact.archive_path:
            return unknown
        try:
            raw = Path(artifact.archive_path).read_bytes()
            if hashlib.sha256(raw).hexdigest() != artifact.checksum:
                return unknown
            file = parse_fails_document(raw, artifact.source_url.rsplit("/", 1)[-1], ticker, check_cusip=cusip)
        except (OSError, ValueError):
            return unknown
        if day in file.cusip_days:
            return unknown
        if evidence.status == "unknown":
            evidence = BalanceEvidence(status="inferred_zero", quantity=0, release_id=release.id,
                                       identity_version_id=identities[cusip],
                                       source_url=artifact.source_url, checksum=artifact.checksum)
    return evidence
