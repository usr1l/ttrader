"""Public filings, reported market activity and release-aware macro observations."""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import json
import re
from urllib.parse import urlparse

from app.market_structure.parsers import discover_fails_files, parse_fails_document, parse_short_interest, parse_short_volume
from app.market_structure.revisions import ingest
from app.models.market_structure import ResearchImport
from app.research.collection_types import Outcome, SourceFailure
from app.research.public_sources.market import write_by_scope
from app.research.public_sources.requests import NY, PAGE_SIZE, SERIES, interest_start, today
from app.research.source_evidence import EvidenceRow, persist_rows

FACTS = {"Assets", "Liabilities", "StockholdersEquity", "CashAndCashEquivalentsAtCarryingValue",
         "RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
         "NetIncomeLoss", "EarningsPerShareBasic", "EarningsPerShareDiluted", "LongTermDebtCurrent",
         "LongTermDebtNoncurrent", "NetCashProvidedByUsedInOperatingActivities",
         "EntityCommonStockSharesOutstanding", "CommonStockSharesOutstanding"}


def _outcome(rows, message, children=()):
    days = [r.day for r in rows]
    return Outcome(detail=message, first=min(days, default=None), last=max(days, default=None),
                   count=len(rows), children=list(children))


def _mirror_reports(db, dataset, ticker, artifact, releases):
    digest = sha256(artifact.data).hexdigest()
    for release, versions in releases:
        source = db.get(ResearchImport, release.import_id)
        data = artifact.data
        if source.checksum != digest:
            data = Path(source.archive_path).read_bytes()
            if sha256(data).hexdigest() != source.checksum:
                raise ValueError("Archived report checksum mismatch")
        receipt = replace(artifact, data=data, retrieved_at=release.observed_at)
        points = []
        for row in versions:
            day, values = row.measurement_date, row.values
            key, unit = str(day), "shares"
            if dataset == "fails":
                filename = urlparse(source.source_url).path.rsplit("/", 1)[-1]
                key, unit = f"{filename}:{row.cusip}:{day}", "CNS balance shares"
                values = dict(values, cusip=row.cusip, research_version_id=row.id) if values is not None else None
            elif dataset == "short_volume":
                total = Decimal(values["total_volume"])
                values = dict(values, short_ratio=float(Decimal(values["short_volume"]) / total) if total else None)
            points.append(EvidenceRow(key, day, values, unit))
        write_by_scope(db, dataset, ticker, receipt, points)


def finra(db, batch, artifact, ticker):
    if batch.dataset == "short_interest":
        data = json.loads(artifact.data)
        if not isinstance(data, list) or len(data) >= 500:
            raise ValueError("Incomplete or invalid FINRA interest report")
        rows = parse_short_interest(data, ticker)
        date_field = "settlement_date"
        if any(not interest_start(batch) <= row[date_field] <= batch.end for row in rows):
            raise ValueError("FINRA returned an observation outside the requested settlement range")
    else:
        rows = parse_short_volume(artifact.data.decode("utf-8-sig"), ticker, batch.start)
        date_field = "trade_date"
    coverage = (interest_start(batch), batch.end) if batch.dataset == "short_interest" else (batch.start, batch.end)
    releases = []
    ingest(db, ticker, batch.dataset, artifact.source_url, artifact.data, rows, coverage, commit=False,
           retrieved_at=artifact.retrieved_at, mirrored_releases=releases)
    _mirror_reports(db, batch.dataset, ticker, artifact, releases)
    dates = [r[date_field] for r in rows]
    return Outcome(detail="FINRA reported observations; absence does not establish zero", count=len(rows),
                   first=min(dates, default=None), last=max(dates, default=None))


def fails(db, batch, artifact, ticker):
    if not batch.detail:
        suffix = "a" if batch.start.day <= 14 else "b"
        filename = f"cnsfails{batch.start:%Y%m}{suffix}.zip"
        urls = discover_fails_files(artifact.data.decode(), 240)
        if not urls:
            raise SourceFailure("retry", "SEC index contains no recognizable archive links")
        found = next((url for url in urls if url.endswith("/" + filename)), None)
        if not found:
            pending = batch.end >= today() - timedelta(days=35)
            return Outcome("pending" if pending else "gap", "SEC has no listed archive for this half-month",
                           retry_after=21600 if pending else None)
        return Outcome(detail="Located official SEC archive", children=[replace(batch, detail=found)])
    filename = urlparse(artifact.source_url).path.rsplit("/", 1)[-1]
    document = parse_fails_document(artifact.data, filename, ticker)
    if not document.settlement_days:
        raise SourceFailure("gap", "SEC archive contains no verifiable settlement days")
    releases = []
    ingest(db, ticker, "fails", artifact.source_url, artifact.data, document.rows, document.coverage,
           verified_days=document.settlement_days if document.verified_complete else (),
           replace_complete=document.verified_complete, commit=False, retrieved_at=artifact.retrieved_at,
           mirrored_releases=releases)
    _mirror_reports(db, "fails", ticker, artifact, releases)
    observed = [row["settlement_date"] for row in document.rows]
    verification = "Verified totals" if document.verified_complete else "Trailer completeness unverified"
    return Outcome(detail=f"{verification}; file covers {len(document.settlement_days)} distinct settlement dates",
                   first=min(observed, default=None), last=max(observed, default=None), count=len(observed))


def _filing_rows(columns, batch, cik):
    accessions = columns["accessionNumber"]
    required = ("filingDate", "form", "primaryDocument")
    if not all(len(columns.get(field, ())) == len(accessions) for field in required):
        raise ValueError("SEC submissions columns have different lengths")
    rows = []
    for i, accession in enumerate(accessions):
        day = date.fromisoformat(columns["filingDate"][i])
        if not batch.start <= day <= batch.end:
            continue
        values = {k: v[i] for k, v in columns.items() if isinstance(v, list) and len(v) == len(accessions)}
        if not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
            raise ValueError("Invalid SEC accession")
        values.update(cik=cik, identity_scope="issuer only", amended=values["form"].endswith("/A"),
                      filing_url=f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{values['primaryDocument']}")
        # EDGAR acceptance and public dissemination are distinct events.
        rows.append(EvidenceRow(accession, day, values, "filing", publication_day=day,
                                timezone="America/New_York", source_version=accession, verified_publication=True))
    return rows


def filings(db, batch, artifact, ticker):
    data = json.loads(artifact.data)
    if not batch.detail:
        matches = {str(record["cik_str"]).zfill(10) for record in data.values()
                   if str(record.get("ticker", "")).upper() in (ticker, ticker.replace(".", "-"))}
        if len(matches) != 1:
            return Outcome("gap", "SEC current ticker directory supplied no unique issuer match")
        cik = matches.pop()
        return Outcome(detail="Current symbol-to-issuer lookup; historical listing assignment unresolved",
                       children=[replace(batch, detail=f"{kind}:{cik}") for kind in ("submissions", "facts")])
    kind, cik, *_ = batch.detail.split(":")
    if "cik" in data and str(data["cik"]).zfill(10) != cik:
        raise ValueError("SEC response has a different issuer CIK")
    children = []
    if kind == "facts":
        points = []
        for taxonomy, tags in data["facts"].items():
            for tag in FACTS.intersection(tags):
                for unit, entries in tags[tag]["units"].items():
                    for fact in entries:
                        filed = date.fromisoformat(fact["filed"])
                        if not batch.start <= filed <= batch.end:
                            continue
                        end = date.fromisoformat(fact["end"])
                        key = f"{taxonomy}:{tag}:{unit}:{fact.get('start','')}:{end}"
                        accession = fact["accn"]
                        values = dict(fact, taxonomy=taxonomy, concept=tag, cik=cik, identity_scope="issuer only", amended=fact["form"].endswith("/A"))
                        points.append(EvidenceRow(key, end, values, unit, publication_day=filed,
                            timezone="America/New_York", source_version=accession, verified_publication=True))
        dataset = "company_facts"
    else:
        if kind == "submissions":
            files = data["filings"]
            for member in files.get("files", []):
                if date.fromisoformat(member["filingFrom"]) <= batch.end and date.fromisoformat(member["filingTo"]) >= batch.start:
                    children.append(replace(batch, detail=f"archive:{cik}:{member['name']}"))
            columns = files["recent"]
        else:
            columns = data
        points = _filing_rows(columns, batch, cik)
        dataset = "filings"
    persist_rows(db, dataset=dataset, scope=f"issuer:{cik}", artifact=artifact, rows=points, ticker=ticker)
    return _outcome(points, f"SEC {dataset} by issuer and filing date", children)


class _FedDocument(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.paragraphs = [], []
        self.link = None
        self.paragraph = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("ul", "div", "p"):
            self.handle_endtag("p")
        if tag == "a":
            self.link = [attrs.get("href", ""), ""]
        if tag == "p":
            self.paragraph = [attrs.get("class", ""), ""]

    def handle_data(self, text):
        if self.link is not None:
            self.link[1] += text
        if self.paragraph is not None:
            self.paragraph[1] += text

    def handle_endtag(self, tag):
        if tag == "a" and self.link is not None:
            self.links.append(self.link)
            self.link = None
        if tag == "p" and self.paragraph is not None:
            self.paragraphs.append((self.paragraph[0], " ".join(self.paragraph[1].split())))
            self.paragraph = None


def _target_range(paragraph):
    expanded = paragraph.replace("¼", " 1/4").replace("½", " 1/2").replace("¾", " 3/4")
    numeric = r"(?:\d+[ -])?\d+/\d+|\d+(?:\.\d+)?"
    match = re.search(rf"(?<![\d/])({numeric}) to ({numeric}) percent", expanded)
    if not match:
        return None
    def number(text):
        return float(sum(Fraction(part) for part in text.replace("-", " ").split()))
    return [number(match[1]), number(match[2])]


def fed(db, batch, artifact, ticker):
    document = _FedDocument()
    document.feed(artifact.data.decode("utf-8-sig"))
    if not batch.detail:
        found, children = False, []
        for href, label in document.links:
            match = re.fullmatch(r"/newsevents/pressreleases/monetary(\d{8})[a-z]\.htm", href)
            if not match or label.strip().lower() not in ("html", "statement", "fomc statement"):
                continue
            found = True
            day = datetime.strptime(match[1], "%Y%m%d").date()
            if batch.start <= day <= batch.end:
                children.append(replace(batch, start=day, end=day, detail=href))
        if not found:
            raise ValueError("Unrecognized FOMC calendar")
        return Outcome(detail="FOMC statement index", children=list(dict.fromkeys(children)))
    day = datetime.strptime(next(text for cls, text in document.paragraphs if "article__time" in cls), "%B %d, %Y").date()
    if day != batch.start:
        raise ValueError("Fed statement date differs from calendar")
    if batch.detail.endswith("1.htm"):
        directive = next((text for _, text in document.paragraphs if "effective" in text.lower()
                          and "federal funds rate" in text.lower()), "")
        match = re.search(r"effective (\w+ \d{1,2}, \d{4})", directive, re.I)
        if not match:
            return Outcome("gap", "Implementation note has no dated target-rate directive")
        effective = datetime.strptime(match[1], "%B %d, %Y").date()
        row = EvidenceRow(batch.detail, effective, {"kind": "implementation", "effective_date": str(effective),
                          "announcement_date": str(day), "target_range_percent": _target_range(directive),
                          "directive": directive, "statement_url": artifact.source_url.replace("1.htm", ".htm")},
                          "policy directive", publication_day=day, timezone="America/New_York", verified_publication=True)
        persist_rows(db, dataset="fed", scope="market", artifact=artifact, rows=[row])
        return _outcome([row], "Official effective date and policy directive")
    timing = next((text for cls, text in document.paragraphs if "releaseTime" in cls), "")
    clock = re.search(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?\s+(EST|EDT)", timing, re.I)
    instant = None
    if clock:
        hour = int(clock[1]) % 12 + (12 if clock[3].lower() == "p" else 0)
        instant = datetime(day.year, day.month, day.day, hour, int(clock[2] or 0), tzinfo=NY)
        if instant.tzname() != clock[4].upper():
            raise ValueError("Fed release timezone conflicts with calendar date")
    decisions = [text for _, text in document.paragraphs if "federal funds rate" in text.lower()
                 and re.search(r"decided|maintain|raise|lower|reduce", text, re.I)]
    if not decisions:
        return Outcome("gap", "Statement found; no target-rate decision text recognized")
    row = EvidenceRow(batch.detail, day, {"kind": "statement", "decision_text": decisions[0], "announcement": timing,
        "target_range_percent": _target_range(decisions[0]),
        "effective_date": None, "authority": "FOMC", "statement_url": artifact.source_url},
        "policy statement", published_at=instant, publication_day=day, timezone="America/New_York",
        verified_publication=True)
    persist_rows(db, dataset="fed", scope="market", artifact=artifact, rows=[row])
    notes = [replace(batch, detail=path) for path, label in document.links
             if "implementation note" in label.lower() and path == batch.detail.replace(".htm", "1.htm")]
    return _outcome([row], "Official policy statement", list(dict.fromkeys(notes)))


def macro(db, batch, artifact, ticker):
    series, offset = (batch.detail or "DFF:0").split(":")
    page = json.loads(artifact.data)
    if int(page["offset"]) != int(offset) or int(page.get("output_type", 1)) != 1:
        raise ValueError("ALFRED page does not match request")
    entries = page["observations"]
    if len(entries) > PAGE_SIZE or (not entries and int(offset) < int(page["count"])):
        raise ValueError("Incomplete or oversized ALFRED page")
    points = []
    for obs in entries:
        day, start = date.fromisoformat(obs["date"]), date.fromisoformat(obs["realtime_start"])
        points.append(EvidenceRow(f"{series}:{day}", day, {"series": series,
            "value": None if obs["value"] == "." else str(obs["value"]), "vintage_start": str(start)},
            SERIES[series], publication_day=start, timezone="America/Chicago",
            source_version=str(start), verified_publication=True))
    children = []
    if not batch.detail:
        children += [replace(batch, detail=f"{s}:0") for s in SERIES if s != series]
    following = int(offset) + len(entries)
    if following < int(page["count"]):
        children.append(replace(batch, detail=f"{series}:{following}"))
    persist_rows(db, dataset="macro", scope="market", artifact=artifact, rows=points)
    return _outcome(points, f"ALFRED {series} observation vintages", children)
