"""Equity bars, corporate actions, per-expiration snapshots and OCC FLEX reports."""
from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
import json
import re

import pandas as pd
from sqlalchemy import select

from app.models.db import OptionsHistory

from app.models.schemas import OptionContract, OptionsChain
from app.options.history_store import compute_iv_baseline
from app.options.snapshotter import _avg_volume_lookup, _chain_to_rows, _persist_options_history, _persist_unusual_hits
from app.options.unusual import detect
from app.research.collection_types import Outcome, SourceFailure
from app.research.journal_bars import capture, parse_provider_bars
from app.research.journal_identity import alias_on, aliases_for
from app.research.public_sources.requests import NY, yahoo_symbol
from app.research.sessions import market_bounds, sessions_between
from app.research.source_evidence import EvidenceRow, persist_rows, security_scope, source_versions


def aware(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def from_epoch(seconds):
    return datetime.fromtimestamp(int(seconds), UTC)


def write_by_scope(db, dataset, ticker, artifact, rows):
    aliases = aliases_for(db, ticker)
    grouped = {}
    for row in rows:
        assignment = alias_on(aliases, row.day)
        scope = f"listing:{assignment.listing_id}" if assignment else f"provider-symbol:{ticker}"
        grouped.setdefault(scope, []).append(row)
    for scope, members in grouped.items():
        persist_rows(db, dataset=dataset, scope=scope, ticker=ticker, artifact=artifact, rows=members)


def _withdraw_absent_actions(db, ticker, batch, dates, kinds, rows):
    if not dates or not kinds:
        return
    reported = {row.key for row in rows}
    aliases = aliases_for(db, ticker)
    scopes = {f"provider-symbol:{ticker}"} | {f"listing:{a.listing_id}" for a in aliases}
    for scope in scopes:
        offset = 0
        while True:
            page = source_versions(db, dataset="corporate_actions", scope=scope, start=batch.start, end=batch.end,
                                   limit=500, offset=offset)
            for old in page:
                day = date.fromisoformat(old["day"])
                if old["status"] == "reported" and day in dates and old["key"] not in reported:
                    if old["values"]["kind"] in kinds and security_scope(db, ticker, day) == scope:
                        rows.append(EvidenceRow(old["key"], day, None, old["unit"]))
            if len(page) < 500:
                break
            offset += len(page)


def prices(db, batch, artifact, ticker):
    chart = json.loads(artifact.data)["chart"]
    if chart.get("error") or not chart.get("result"):
        raise SourceFailure("gap", "No Yahoo chart for this range")
    source = chart["result"][0]
    meta = source["meta"]
    if meta["symbol"].upper() != yahoo_symbol(ticker) or meta.get("dataGranularity") != batch.interval:
        raise ValueError("Unexpected chart symbol or interval")
    stamps = source.get("timestamp", [])
    quote = source["indicators"]["quote"][0]
    cols = ("open", "high", "low", "close", "volume")
    if not all(len(quote.get(field, [])) == len(stamps) for field in cols):
        raise ValueError("Chart column length differs from timestamp count")
    seen = aware(artifact.retrieved_at)
    daily = batch.interval == "1d"
    records, dates = [], set()
    for i, stamp in enumerate(stamps):
        original = from_epoch(stamp)
        local = original.astimezone(NY)
        day = local.date()
        bounds = market_bounds(day)
        if not batch.start <= day <= batch.end or bounds is None:
            continue
        if daily:
            if bounds[1] > seen:
                continue
            instant = datetime.combine(day, time(), NY)
        else:
            if not bounds[0] <= original < bounds[1] or original + timedelta(minutes=int(batch.interval[:-1])) > seen:
                continue
            instant = original
        record = {field.title(): quote[field][i] for field in cols}
        records.append(dict(record, Datetime=instant))
    bars, skipped = parse_provider_bars(pd.DataFrame(records), batch.interval)
    if bars:
        capture(db, ticker, batch.interval, "regular", bars, seen,
                origin="historical" if batch.lane == "backfill" else "capture")
        dates = {datetime.fromisoformat(bar["timestamp"]).astimezone(NY).date() for bar in bars}
    expected = sessions_between(batch.start, batch.end)
    missing = [str(day) for day in expected if day not in dates and market_bounds(day)[1] <= seen]
    if not daily and expected:
        supplied = {datetime.fromisoformat(bar["timestamp"]) for bar in bars}
        step = timedelta(minutes=int(batch.interval[:-1]))
        for day in expected:
            opened, closed = market_bounds(day)
            end = min(closed, seen)
            gaps = sum(opened + i * step not in supplied for i in range(int((end - opened) / step)))
            if gaps:
                missing.append(f"{day}: {gaps} completed regular-session intervals missing")
    if skipped:
        missing.append(f"{skipped} invalid OHLCV records")
    if daily:
        actions = []
        source_events = source.get("events") or {}
        for kind, entries in source_events.items():
            for raw in entries.values():
                day = from_epoch(raw["date"]).astimezone(NY).date()
                if batch.start <= day <= batch.end:
                    unit = "split ratio" if kind == "splits" else f"{meta.get('currency', 'unknown currency')} per share"
                    actions.append(EvidenceRow(f"{kind}:{raw['date']}", day, {
                        **raw, "kind": kind, "effective_day": str(day), "announcement_time": None,
                        "basis": "Provider ex-date; distribution and split fields as reported"}, unit))
        # An omitted event category cannot withdraw an earlier distribution.
        # Reconcile only categories supplied as full maps on observed price days.
        _withdraw_absent_actions(db, ticker, batch, dates, set(source_events), actions)
        write_by_scope(db, "corporate_actions", ticker, artifact, actions)
    coverage = EvidenceRow(f"{batch.interval}:{batch.start}:{batch.end}", batch.start, {
        "start": str(batch.start), "end": str(batch.end), "interval": batch.interval, "session": "regular",
        "observed_bars": len(bars), "gaps": missing, "currency": meta.get("currency"),
        "volume_basis": "provider shares", "price_basis": "Yahoo quote OHLC; no cash-distribution adjustment",
        "first_trade_date": (from_epoch(meta["firstTradeDate"]).astimezone(NY).date().isoformat()
                             if meta.get("firstTradeDate") else None),
        "actions_requested": daily, "action_categories_supplied": sorted(source_events) if daily else [],
        "action_coverage": "Yahoo supplied events; independent completeness unverified" if daily else None,
    }, "bars")
    write_by_scope(db, batch.dataset, ticker, artifact, [coverage])
    if not bars and expected and market_bounds(expected[-1])[1] > seen and not missing:
        return Outcome("pending", "Waiting for a completed regular-session bar", retry_after=300)
    return Outcome("gap" if missing else "complete", "Completed regular-session price bars",
                   min(dates, default=None), max(dates, default=None), len(bars), missing)


def options(db, batch, artifact, ticker):
    doc = json.loads(artifact.data)["optionChain"]
    if doc.get("error") or not doc.get("result"):
        raise SourceFailure("gap", "Provider returned no option chain")
    item = doc["result"][0]
    if item.get("underlyingSymbol", "").upper() != yahoo_symbol(ticker):
        raise ValueError("Wrong option underlying")
    observed = aware(artifact.retrieved_at)
    if observed.astimezone(NY).date() != batch.start:
        raise SourceFailure("gap", "Retrieved snapshot belongs to another date")
    if not batch.detail:
        expirations = sorted({from_epoch(t).date().isoformat() for t in item["expirationDates"]})
        if not expirations:
            return Outcome("gap", "No expirations supplied for this security")
        write_by_scope(db, "option_expirations", ticker, artifact, [
            EvidenceRow(str(batch.start), batch.start, {"expirations": expirations}, "expiration dates")])
        return Outcome(detail="Expiration list only", children=[replace(batch, detail=exp) for exp in expirations])
    selected = next((entry for entry in item["options"] if str(from_epoch(entry["expirationDate"]).date()) == batch.detail), None)
    if not selected:
        return Outcome("gap", "Requested expiration missing")
    normalized, contracts = [], {"calls": [], "puts": []}
    for kind in contracts:
        for row in selected[kind]:
            last = from_epoch(row["lastTradeDate"]) if row.get("lastTradeDate") else None
            contract = OptionContract(contract_symbol=row["contractSymbol"], strike=row["strike"],
                bid=row.get("bid"), ask=row.get("ask"), volume=row.get("volume"), last_price=row.get("lastPrice"),
                open_interest=row.get("openInterest"), implied_volatility=row.get("impliedVolatility"),
                in_the_money=row.get("inTheMoney"), last_trade_at=last)
            contracts[kind].append(contract)
            values = dict(contract.model_dump(mode="json"), side=kind[:-1], expiration=batch.detail,
                          snapshot_at=observed.isoformat(), open_interest_reference_date=None,
                          currency=row.get("currency"), contract_size_label=row.get("contractSize"),
                          deliverable=row.get("deliverable"), multiplier=row.get("multiplier"),
                          terms_source="provider chain; adjusted deliverable unknown unless explicitly supplied")
            normalized.append(EvidenceRow(f"{observed.isoformat()}:{contract.contract_symbol}", batch.start, values, "contract snapshot"))
    if not normalized:
        return Outcome("gap", "Expiration returned no contracts")
    write_by_scope(db, "options", ticker, artifact, normalized)
    chain = OptionsChain(ticker=ticker, expiration=batch.detail, **contracts)
    as_of = observed.replace(tzinfo=None)
    rows = _chain_to_rows(chain, item.get("quote", {}).get("regularMarketPrice"), as_of)
    _persist_options_history(db, rows, commit=False)
    day_start = datetime.combine(batch.start, time(), NY).astimezone(UTC).replace(tzinfo=None)
    catalog = source_versions(db, dataset="option_expirations", scope=security_scope(db, ticker, batch.start),
                              start=batch.start, end=batch.start, limit=1)
    expected = set(catalog[0]["values"]["expirations"]) if catalog else set()
    observed_expirations = set(db.scalars(select(OptionsHistory.expiration).where(
        OptionsHistory.ticker == ticker, OptionsHistory.snapshot_date.between(day_start, as_of)).distinct()))
    complete = bool(expected and expected <= observed_expirations)
    if complete:
        # Each expiration was captured independently. Evaluate ticker-wide
        # put/call skew only after every expected expiration has a snapshot.
        snapshots = {}
        for item in db.scalars(select(OptionsHistory).where(
                OptionsHistory.ticker == ticker, OptionsHistory.expiration.in_(expected),
                OptionsHistory.snapshot_date.between(day_start, as_of)).order_by(OptionsHistory.snapshot_date)):
            if item.expiration not in snapshots or item.snapshot_date != snapshots[item.expiration][0]:
                snapshots[item.expiration] = (item.snapshot_date, [])
            snapshots[item.expiration][1].append({k: getattr(item, k) for k in rows[0]})
        rows = [r for _, contracts in snapshots.values() for r in contracts]
    baseline = compute_iv_baseline(db, ticker, as_of=day_start)
    flags = detect(pd.DataFrame(rows), iv_baseline=baseline, avg_volume_by_contract=_avg_volume_lookup(db, ticker, day_start),
                   complete_chain=complete)
    _persist_unusual_hits(db, ticker, as_of, flags.flagged, commit=False)
    return Outcome(detail=f"{batch.detail} captured", first=batch.start, last=batch.start, count=len(normalized))


def flex(db, batch, artifact, ticker):
    if batch.detail == "ESS":
        return deliverables(db, batch, artifact, ticker)
    text = artifact.data.decode("ascii")
    match = re.search(r"ACTIVITY DATE:?\s+(\d{2}/\d{2}/(?:\d{4}|\d{2}))\b", text)
    if not match:
        raise SourceFailure("gap", "OCC supplied no dated FLEX report")
    day = datetime.strptime(match[1], "%m/%d/%Y" if len(match[1]) == 10 else "%m/%d/%y").date()
    if day != batch.start:
        raise ValueError("OCC activity date differs from requested date")
    typ = batch.detail or "OI"
    if (typ == "OI" and "EQUITY FLEX OPEN INTEREST REPORT" not in text) or (
            typ == "PR" and "EQUITY OPTION PRICES" not in text):
        raise ValueError("Wrong OCC report type")
    rows = []
    reported = 0
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 2 or not re.fullmatch(r"[1-4][A-Z0-9.\-]+", fields[0]) or fields[1] not in ("C", "P"):
            continue
        reported += 1
        if fields[0][1:] != ticker:
            continue
        exp = date(int(fields[4]), int(fields[2]), int(fields[3]))
        if typ == "OI":
            if len(fields) != 9:
                raise ValueError("Unexpected OCC open-interest row")
            strike = f"{int(fields[5])}.{fields[6]}"
            mark, oi = float(fields[7]), int(fields[8])
        else:
            if len(fields) not in (7, 8):
                raise ValueError("Unexpected OCC price row")
            strike, mark, oi = fields[5], float(fields[-1]), None
        key = f"{day}:{typ}:{fields[0]}:{fields[1]}:{exp}:{float(strike):.3f}"
        rows.append(EvidenceRow(key, day, {"flex_symbol": fields[0], "side": fields[1], "expiration": str(exp),
            "strike": float(strike), "mark": mark, "open_interest": oi, "report_type": typ,
            "exercise_style": "American" if fields[0].startswith("1") else "European",
            "deliverable": None, "oi_reference_date": str(day) if typ == "OI" else None,
            "trade_time": None}, "contracts" if typ == "OI" else "USD"))
    if not reported:
        return Outcome("gap", "No recognizable OCC FLEX contract records")
    write_by_scope(db, "flex", ticker, artifact, rows)
    if not rows and ("." in ticker or "-" in ticker):
        return Outcome("gap", "No exact OCC root match; the share-class symbol mapping is unresolved",
                       children=[replace(batch, detail=t) for t in ("PR", "ESS")] if typ == "OI" else [])
    return Outcome(detail=f"OCC equity {typ} activity report", first=day if rows else None, last=day if rows else None,
                   count=len(rows), children=[replace(batch, detail=t) for t in ("PR", "ESS")] if typ == "OI" else [])


def deliverables(db, batch, artifact, ticker):
    text = artifact.data.decode("ascii")
    match = re.search(r"ACTIVITY DATE\s+(\d{2}/\d{2}/\d{2})\b", text)
    if not match or "NON-STANDARD SETTLEMENTS" not in text or datetime.strptime(match[1], "%m/%d/%y").date() != batch.start:
        raise SourceFailure("gap", "OCC supplied no matching dated special-settlements report")
    groups = {}
    for line in text.splitlines():
        if not line.startswith(("0706", " 706")):
            continue
        fields = line.split()
        if len(fields) != 14:
            raise ValueError("Unexpected OCC special-settlement component layout")
        _, root, product, currency, onn, total, component, symbol, units, method, pct, fixed, process, settlement = fields
        groups.setdefault(root, []).append(dict(component=int(component), total=int(total), underlying=symbol,
            product=product, strike_currency=currency, product_code=onn, deliverable_units=units,
            settlement_method=method, strike_percent=pct, fixed_amount=fixed,
            process_date=str(datetime.strptime(process, "%Y%m%d").date()),
            settlement_date=None if settlement == "00000000" else str(datetime.strptime(settlement, "%Y%m%d").date())))
    points = []
    for root, components in groups.items():
        if root != ticker and all(c["underlying"] != ticker for c in components):
            continue
        if {c["component"] for c in components} != set(range(1, components[0]["total"] + 1)):
            raise ValueError("OCC delivery group has missing components")
        points.append(EvidenceRow(f"{batch.start}:{root}", batch.start, {
            "option_root": root, "components": components, "report_date": str(batch.start)}, "per contract"))
    write_by_scope(db, "option_deliverables", ticker, artifact, points)
    return Outcome(detail="Dated OCC non-standard settlement components", first=batch.start if points else None,
                   last=batch.start if points else None, count=len(points))
