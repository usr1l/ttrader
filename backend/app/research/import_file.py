"""Bounded CSV and XLSX parsing for manual source evidence."""
import base64
import binascii
import csv
import io
from datetime import date, datetime
from pathlib import Path
import zipfile
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from app.models.manual_import import MAX_BYTES, ManualFile

MAX_ROWS = 5000
MAX_COLS = 100


def _cell(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return "" if value is None else str(value).strip()


def _sheet(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if sum(info.file_size for info in archive.infolist()) > 40 * 1024**2:
            raise ValueError("Workbook exceeds the decompressed size limit")
    book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        if len(book.worksheets) != 1:
            raise ValueError("Select one worksheet and export it as CSV or a single-sheet XLSX")
        sheet = book.worksheets[0]
        sheet.reset_dimensions()  # Producers may publish stale dimensions.
        for row in sheet.iter_rows():
            if len(row) > MAX_COLS:
                raise ValueError("Workbook exceeds 100 columns")
            if any(c.data_type == "f" for c in row):
                raise ValueError("Import values only; export calculated formulas as values")
            yield [_cell(c.value) for c in row]
    finally:
        book.close()


def unpack(upload: ManualFile):
    try:
        raw = base64.b64decode(upload.content_base64, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invalid file encoding") from exc
    if len(raw) > MAX_BYTES:
        raise ValueError("File exceeds 8 MiB")
    ext = Path(upload.filename).suffix.lower()
    if ext not in {".csv", ".tsv", ".xlsx"}:
        raise ValueError("Choose CSV, TSV or single-sheet XLSX")
    try:
        lines = (_sheet(raw) if ext == ".xlsx" else csv.reader(
            io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter="\t" if ext == ".tsv" else ",", strict=True))
        header = [v.strip() for v in next(lines, [])]
        if not header or not all(header) or len(header) != len(set(header)) or len(header) > MAX_COLS:
            raise ValueError("Use up to 100 distinct, nonempty column headers")
        rows = []
        for line, values in enumerate(lines, 2):
            if line > MAX_ROWS + 1:
                raise ValueError(f"File exceeds {MAX_ROWS} data rows")
            if not any(values):
                continue
            if len(values) > len(header):
                raise ValueError(f"Row {line} exceeds row or column limits")
            padded = [v.strip() for v in values] + [""] * (len(header) - len(values))
            rows.append((line, dict(zip(header, padded))))
    except (UnicodeError, csv.Error, zipfile.BadZipFile, InvalidFileException,
            ParseError, DefusedXmlException, KeyError, OSError) as exc:
        raise ValueError("Unreadable spreadsheet or non-UTF-8 text file") from exc
    return raw, header, rows
