"""Strict source parsers. Missing coverage never becomes a zero observation."""
from __future__ import annotations

import csv
from dataclasses import dataclass
import io
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

SEC_INDEX = "https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data"
FINRA_INTEREST = "https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest"
FINRA_VOLUME = "https://cdn.finra.org/equity/regsho/daily/"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


def symbol(value: str) -> str:
    result = value.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-^]{0,15}", result):
        raise ValueError("Invalid ticker")
    return result


def number(value: object, *, optional: bool = False) -> Decimal | None:
    if value is None or str(value).strip() in {"", "."}:
        if optional:
            return None
        raise ValueError("Missing numeric value")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Invalid numeric value") from exc
    if not result.is_finite() or result < 0:
        raise ValueError("Expected a finite nonnegative value")
    return result


def parse_short_interest(payload: object, ticker: str) -> list[dict]:
    if not isinstance(payload, list):
        raise ValueError("FINRA returned an unexpected response")
    rows = []
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("Malformed FINRA row")
        if str(item.get("symbolCode", "")).upper() != ticker:
            continue
        days = number(item.get("daysToCoverQuantity"), optional=True)
        rows.append({
            "ticker": ticker,
            "settlement_date": date.fromisoformat(item["settlementDate"]),
            "shares_short": number(item.get("currentShortPositionQuantity")),
            "previous_shares_short": number(item.get("previousShortPositionQuantity"), optional=True),
            "average_daily_volume": number(item.get("averageDailyVolumeQuantity"), optional=True),
            "days_to_cover": float(days) if days is not None else None,
            "revision": item.get("revisionFlag") == "R",
        })
    if len({r["settlement_date"] for r in rows}) != len(rows):
        raise ValueError("Duplicate short-interest dates")
    return sorted(rows, key=lambda r: r["settlement_date"])


def parse_short_volume(text: str, ticker: str, expected_date: date) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), delimiter="|")
    required = {"Date", "Symbol", "ShortVolume", "ShortExemptVolume", "TotalVolume", "Market"}
    if not required.issubset(reader.fieldnames or []):
        raise ValueError("Unrecognized FINRA short-volume header")
    rows = []
    for row in reader:
        if (row.get("Symbol") or "").strip().upper() != ticker:
            continue
        trade_date = datetime.strptime(row["Date"], "%Y%m%d").date()
        if trade_date != expected_date:
            raise ValueError("Short-volume file date does not match requested date")
        short = number(row["ShortVolume"])
        total = number(row["TotalVolume"])
        exempt = number(row["ShortExemptVolume"])
        if short > total or exempt > short:
            raise ValueError("Inconsistent short-sale volume totals")
        rows.append(dict(ticker=ticker, trade_date=trade_date, short_volume=short,
                         short_exempt_volume=exempt, total_volume=total, markets=row["Market"]))
    if len(rows) > 1:
        raise ValueError("Duplicate ticker in consolidated short-volume file")
    return rows


def fails_period(filename: str) -> tuple[date, date]:
    import calendar

    match = re.fullmatch(r"cnsfails(\d{4})(\d{2})([ab])\.(?:zip|txt)", filename.lower())
    if not match:
        raise ValueError("Use the original SEC filename: cnsfailsYYYYMMa.zip or cnsfailsYYYYMMb.zip")
    year, month = int(match[1]), int(match[2])
    return (date(year, month, 1 if match[3] == "a" else 15),
            date(year, month, 15 if match[3] == "a" else calendar.monthrange(year, month)[1]))


@dataclass
class FailsFile:
    rows: list[dict]
    coverage: tuple[date, date]
    settlement_days: tuple[date, ...]
    cusip_days: set[date]
    verified_complete: bool


def parse_fails_document(data: bytes, filename: str, ticker: str, *, check_cusip: str | None = None) -> FailsFile:
    start, end = fails_period(filename)
    # SEC archives can overlap at midmonth. Validate the named month, then
    # derive coverage from actual file contents instead of guessing its split.
    month_start = start.replace(day=1)
    import calendar
    month_end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("SEC file exceeds 20 MB")
    if filename.lower().endswith(".zip"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                entries = [x for x in archive.infolist() if x.filename.lower().endswith(".txt")]
                if len(entries) != 1 or entries[0].file_size > 100 * 1024 * 1024:
                    raise ValueError("Expected one SEC text file, under 100 MB uncompressed")
                data = archive.read(entries[0])
        except zipfile.BadZipFile as exc:
            raise ValueError("Invalid SEC ZIP file") from exc
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig", errors="strict")), delimiter="|")
    if not {"SETTLEMENT DATE", "CUSIP", "SYMBOL", "QUANTITY (FAILS)", "DESCRIPTION", "PRICE"}.issubset(reader.fieldnames or []):
        raise ValueError("Unrecognized SEC fails header")
    rows = []
    seen = set()
    all_dates: set[date] = set()
    cusip_days = set()
    count = total = 0
    trailers = {}
    for item in reader:
        date_text = (item.get("SETTLEMENT DATE") or "").strip()
        trailer = re.fullmatch(r"Trailer (record count|total quantity of shares) ([0-9]+)", date_text, re.I)
        if not item.get("CUSIP") and trailer:
            field = trailer[1].lower()
            if field in trailers:
                raise ValueError("Duplicate SEC trailer")
            trailers[field] = int(trailer[2])
            continue
        if not item.get("CUSIP") and date_text.lower().startswith(("file creation", "total records")):
            continue
        if None in item or any(value is None for value in item.values()):
            raise ValueError("Incomplete SEC data row")
        settled = datetime.strptime(item["SETTLEMENT DATE"], "%Y%m%d").date()
        if not month_start <= settled <= month_end:
            raise ValueError("SEC row settlement date is outside the archive month")
        all_dates.add(settled)
        cusip = item["CUSIP"].strip()
        quantity = number(item["QUANTITY (FAILS)"])
        if not re.fullmatch(r"[A-Z0-9]{9}", cusip):
            raise ValueError("SEC row has an invalid settlement date or CUSIP")
        if quantity != quantity.to_integral_value():
            raise ValueError("SEC fail quantity must be an integer")
        count += 1
        total += int(quantity)
        if cusip == check_cusip:
            cusip_days.add(settled)
        if item["SYMBOL"].strip().upper() != ticker:
            continue
        key = (settled, cusip)
        if key in seen:
            raise ValueError("Duplicate SEC security/date row")
        seen.add(key)
        price = number(item["PRICE"], optional=True)
        rows.append(dict(ticker=ticker, cusip=cusip, settlement_date=settled, quantity=int(quantity),
                         description=(item.get("DESCRIPTION") or "").strip(),
                         reference_price=float(price) if price is not None else None))
    coverage = (min(all_dates), max(all_dates)) if all_dates else (start, end)
    if (("record count" in trailers and count != trailers["record count"])
            or ("total quantity of shares" in trailers and total != trailers["total quantity of shares"])):
        raise ValueError("SEC trailer totals differ from parsed records")
    return FailsFile(rows, coverage, tuple(sorted(all_dates)), cusip_days, len(trailers) == 2)


def parse_fails_file(data: bytes, filename: str, ticker: str) -> tuple[list[dict], tuple[date, date]]:
    file = parse_fails_document(data, filename, ticker)
    return file.rows, file.coverage


def parse_fails(data: bytes, filename: str, ticker: str) -> list[dict]:
    return parse_fails_file(data, filename, ticker)[0]


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.urls: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        href = dict(attrs).get("href") or ""
        url = urljoin(SEC_INDEX, href)
        parsed = urlparse(url)
        if parsed.scheme == "https" and parsed.netloc == "www.sec.gov" and re.search(r"/cnsfails\d{6}[ab]\.zip$", parsed.path):
            self.urls.add(url)


def discover_fails_files(html: str, months: int) -> list[str]:
    parser = _Links()
    parser.feed(html)
    return sorted(parser.urls, key=lambda u: u.rsplit("/", 1)[-1], reverse=True)[:months * 2]
