"""Preview mapped evidence and confirm the same proposal against the same prior versions."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import math
import re

from fastapi import HTTPException
from sqlalchemy import text

from app.market_structure.parsers import symbol
from app.models.manual_import import ConfirmFile, ManualFile
from app.research.collection_types import Artifact
from app.research.import_file import unpack
from app.research.journal_identity import alias_on, aliases_for
from app.research.source_evidence import EvidenceRow, persist_rows, source_versions

FIELDS = {"id", "date", "timestamp", "ticker", "description", "value", "size", "price",
          "venue", "condition", "published_at", "operation"}


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _current(db, dataset, scope, **params):
    offset = 0
    while True:
        rows = source_versions(db, dataset=dataset, scope=scope, limit=1000, offset=offset, **params)
        yield from rows
        if len(rows) < 1000:
            return
        offset += len(rows)


def covered_days(db, ticker, dataset, *, source, venue, condition, as_of=None):
    """Explicit exhaustive imports only, with the exact declared population."""
    result = {}
    for row in _current(db, "manual_coverage", f"provider-symbol:{ticker}", as_of=as_of):
        values = row["values"] or {}
        if all(values.get(k) == v for k, v in (
                ("dataset", dataset), ("source", source), ("venue", venue), ("condition", condition))):
            day = date.fromisoformat(row["day"])
            result.setdefault(day, []).append(row["id"])
    return result


def _moment(value):
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if moment.utcoffset() is None:
        raise ValueError("Timestamp needs a UTC offset")
    return moment


def _scalar(text_value):
    if re.fullmatch(r"-?(?:0|[1-9]\d*)", text_value):
        return int(text_value)
    if re.fullmatch(r"-?(?:\d+\.\d+|\d+(?:\.\d+)?[Ee][+-]?\d+)", text_value):
        result = float(text_value)
        if not math.isfinite(result):
            raise ValueError("Numeric field must be finite")
        return result
    return text_value


def _record(upload, mapped, aliases):
    ticker = symbol(mapped.pop("ticker", "") or upload.ticker)
    at = mapped.pop("timestamp", "")
    when = _moment(at) if at else None
    day_text = mapped.pop("date", "")
    day = date.fromisoformat(day_text) if day_text else (when.date() if when else None)
    if day is None:
        raise ValueError("Map a date or an exact timestamp")
    if when and day != when.date():
        raise ValueError("Date and timestamp disagree")
    raw_id = mapped.pop("id", "")
    published = mapped.pop("published_at", "")
    operation = mapped.pop("operation", "").lower() or "report"
    if operation not in {"report", "withdraw"} or (operation == "withdraw" and not raw_id):
        raise ValueError("Use report, or withdraw with a stable record ID")
    venue, condition = mapped.pop("venue", "") or upload.venue, mapped.pop("condition", "") or upload.condition
    if upload.coverage and (ticker != upload.ticker or venue != upload.venue or condition != upload.condition
                            or not upload.coverage.start <= day <= upload.coverage.end):
        raise ValueError("Row is outside the declared complete population")
    alias = alias_on(aliases(ticker), day)
    values = {name: val if name == "description" else _scalar(val) for name, val in mapped.items() if val}
    values.update(ticker=ticker, source=upload.source, venue=venue, condition=condition,
                  classification=upload.classification, record_id=raw_id or None,
                  timestamp=when.isoformat() if when else None,
                  listing_id=alias.listing_id if alias else None)
    # A claim with the same external ID cannot overwrite an observation.
    identity = raw_id or [day.isoformat(), {k: v for k, v in values.items() if k != "listing_id"}]
    key = digest([upload.source, upload.classification, identity])
    return ticker, EvidenceRow(key=key, day=day, values=None if operation == "withdraw" else values, unit=upload.unit,
                               published_at=_moment(published) if published else None)


def process(db, upload: ManualFile):
    raw, header, lines = unpack(upload)
    mapping = {h.lower(): h for h in header if h.lower() in FIELDS}
    mapping.update(upload.mapping)
    if any(col and col not in header for col in mapping.values()):
        raise ValueError("Mapped column is missing from the file")
    if any(not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", key) or key in {
            "source", "classification", "listing_id", "record_id"} for key in mapping):
        raise ValueError("Use distinct field names without reserved metadata keys")
    confirmed = isinstance(upload, ConfirmFile)
    if confirmed:
        # Own SQLite's write lock while checking preview revisions and publishing.
        db.execute(text("BEGIN IMMEDIATE"))
    evidence = defaultdict(dict)
    known = {}
    counts = Counter()
    sample = []
    errors = []
    checked = []
    alias_cache = {}
    def aliases(ticker):
        if ticker not in alias_cache:
            alias_cache[ticker] = aliases_for(db, ticker)
        return alias_cache[ticker]

    def previous(ticker, dataset):
        pair = (ticker, dataset)
        if pair not in known:
            known[pair] = {r["key"]: r for r in _current(db, dataset, f"provider-symbol:{ticker}")}
        return known[pair]

    def collect(ticker, dataset, row, line):
        prior = previous(ticker, dataset).get(row.key)
        old = evidence[(ticker, dataset)].get(row.key)
        if old is not None:
            if old != row:
                raise ValueError("Conflicting values for one record ID in this file")
            counts["duplicate"] += 1
            return
        same = prior and prior["values"] == row.values and prior["day"] == row.day.isoformat() and prior["unit"] == row.unit
        if same and row.published_at:
            same = bool(prior["published_at"] and datetime.fromisoformat(prior["published_at"]) == row.published_at)
        elif same:
            same = prior["published_at"] is None
        if row.values is None and (not prior or prior["status"] == "withdrawn") and not same:
            raise ValueError("Withdrawal has no current record")
        action = "duplicate" if same else "withdraw" if row.values is None else "revise" if prior else "add"
        evidence[(ticker,dataset)][row.key] = row
        checked.append([dataset,ticker,row.key,prior["id"] if prior else None,row.values])
        counts[action] += 1
        if len(sample) < 50 and dataset != "manual_coverage":
            sample.append(dict(line=line, ticker=ticker, date=row.day.isoformat(), action=action, unit=row.unit,
                               prior_version=prior["id"] if prior else None, values=row.values))

    for line, fields in lines:
        try:
            ticker, row = _record(upload, {field: fields[col] for field,col in mapping.items() if col}, aliases)
            collect(ticker, upload.dataset, row, line)
        except (TypeError, ValueError, OverflowError) as exc:
            errors.append({"line": line, "message": str(exc)})
    coverage = upload.coverage
    if coverage and not errors:
        population = {"dataset": upload.dataset, "source": upload.source, "venue": coverage.venue,
                      "condition": coverage.condition}
        captured = evidence[(upload.ticker, upload.dataset)]
        for key, prior in previous(upload.ticker, upload.dataset).items():
            values = prior["values"] or {}
            day = date.fromisoformat(prior["day"])
            if (key not in captured and coverage.start <= day <= coverage.end
                    and values.get("classification") == "observation"
                    and all(values.get(k) == population[k] for k in ("source", "venue", "condition"))):
                collect(upload.ticker, upload.dataset, EvidenceRow(key, day, None, prior["unit"]), None)
        day = coverage.start
        while day <= coverage.end:
            key = digest([population, day.isoformat()])
            collect(upload.ticker, "manual_coverage", EvidenceRow(key, day, population, "covered calendar day"), None)
            day += timedelta(days=1)
    if not lines and not coverage:
        errors.append({"line": 1, "message": "The file contains no evidence rows"})
    settings = upload.model_dump(mode="json", exclude={"content_base64","preview_token"})
    checksum = sha256(raw).hexdigest()
    token = digest([checksum, settings, checked])
    result = dict(headers=header, mapping=mapping, rows=len(lines), counts=counts, preview=sample, errors=errors[:50],
                  error_count=len(errors), preview_token=token, sha256=checksum)
    if confirmed:
        if errors:
            raise ValueError("Resolve all preview errors before confirming")
        if token != upload.preview_token and any(counts[k] for k in ("add","revise","withdraw")):
            raise HTTPException(409, "The file, mapping or prior evidence changed. Preview again.")
        url = str(upload.source_url) if upload.source_url else f"urn:sha256:{checksum}"
        artifact = Artifact(raw, url)
        for (ticker,dataset), group in evidence.items():
            persist_rows(db, dataset=dataset, scope=f"provider-symbol:{ticker}", artifact=artifact,
                         rows=list(group.values()), ticker=ticker)
        db.commit()
    return result
