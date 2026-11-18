from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

from app.market_structure.parsers import symbol


Interval = Literal["1m", "2m", "5m", "15m", "30m", "1h", "1d", "5d", "1wk", "1mo", "3mo"]
Period = Literal["1d", "5d", "7d", "1mo", "60d", "3mo", "6mo", "1y", "2y", "5y", "max"]
SessionMode = Literal["regular", "extended"]
INTRADAY = {"1m", "2m", "5m", "15m", "30m", "1h"}
MAX_ATTACHMENT_BYTES = 8 * 1024 * 1024


class JournalView(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, allow_inf_nan=False)
    listing_id: int | None = Field(None, gt=0)
    interval: Interval = "1d"
    period: Period = "1y"
    session: SessionMode = "regular"
    mode: Literal["candle", "area"] = "candle"
    from_: float | None = Field(None, alias="from")
    to: float | None = None
    start: date | None = None
    end: date | None = None
    indicators: list[str] = Field(default_factory=list, max_length=4)
    as_of: AwareDatetime | None = None

    @model_validator(mode="after")
    def valid_window(self):
        if self.start and self.end and self.start > self.end:
            raise ValueError("Start must precede end")
        if self.from_ is not None and self.to is not None and self.from_ > self.to:
            raise ValueError("Chart range is reversed")
        if self.session == "extended" and self.interval not in INTRADAY:
            raise ValueError("Extended sessions require an intraday interval")
        return self


class AttachmentUpload(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    content_base64: str = Field(min_length=1, max_length=4 * ((MAX_ATTACHMENT_BYTES + 2) // 3))

    @field_validator("filename")
    @classmethod
    def valid_filename(cls, value: str) -> str:
        if any(ord(c) < 32 or ord(c) == 127 for c in value) or any(c in value for c in "/\\") or value in {".", ".."}:
            raise ValueError("Use a filename without a path or control characters")
        return value


class JournalDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    ticker: str
    request_id: UUID | None = None
    note: str = Field(min_length=1, max_length=40000)
    category: str = Field(default="Observation", min_length=1, max_length=120)
    scope: Literal["company", "multi", "market"] = "company"
    related_tickers: list[str] = Field(default_factory=list, max_length=50)
    source_urls: list[Annotated[HttpUrl, Field(max_length=2048)]] = Field(default_factory=list, max_length=20)
    event_date: date | None = None
    event_at: AwareDatetime | None = None
    view: JournalView
    bar_version_id: int | None = Field(None, gt=0)
    attachments: list[AttachmentUpload] | None = Field(None, max_length=8)

    @field_validator("ticker")
    @classmethod
    def ticker_symbol(cls, value: str) -> str:
        return symbol(value)

    @field_validator("related_tickers")
    @classmethod
    def related_symbols(cls, values: list[str]) -> list[str]:
        return list(dict.fromkeys(symbol(v) for v in values))

    @model_validator(mode="after")
    def valid_event(self):
        if self.event_date and self.event_at:
            raise ValueError("Choose a date-only event or a timestamp")
        if not (self.event_date or self.event_at or self.bar_version_id):
            raise ValueError("An event date, timestamp, or selected bar is required")
        if self.scope == "multi" and not set(self.related_tickers) - {self.ticker}:
            raise ValueError("Select another ticker for a multi-security note")
        if self.scope == "company" and set(self.related_tickers) - {self.ticker}:
            raise ValueError("Use multi-security scope for additional tickers")
        return self


class JournalEdit(JournalDraft):
    expected_revision: int = Field(ge=1)


class TrackingRequest(BaseModel):
    active: bool
    listing_date: date | None = None
    listing_source: HttpUrl | None = None

    @model_validator(mode="after")
    def date_evidence(self):
        if (self.listing_date is None) != (self.listing_source is None):
            raise ValueError("Supply a listing date together with its supporting URL")
        return self


class BarEvidence(BaseModel):
    version_id: int
    listing_id: int
    identity: str
    security_id: str | None
    identity_source: str | None
    ticker: str
    interval: Interval
    session: Literal["premarket", "regular", "after_hours", "overnight"]
    timestamp: AwareDatetime
    open: float
    high: float
    low: float
    close: float
    volume: int | None
    volume_status: Literal["reported", "missing", "ambiguous_provider_zero"]
    factors: dict[str, float | None]
    source: str
    basis: str
    first_seen_at: AwareDatetime
    retrieved_at: AwareDatetime
    revision: int
    input_checksum: str
    indicator_parameters: str


class JournalCandles(BaseModel):
    ticker: str
    candles: list[BarEvidence]
    notes: list[str]


class AttachmentInfo(BaseModel):
    filename: str
    sha256: str
    size: int
    url: str


class EntryResponse(BaseModel):
    id: int
    listing_id: int
    ticker: str
    note: str
    category: str
    scope: str
    related_tickers: list[str]
    source_urls: list[str]
    event_date: date | None
    event_at: AwareDatetime | None
    created_at: AwareDatetime
    edited_at: AwareDatetime
    revision: int
    view: JournalView
    saved_bar: BarEvidence | None
    latest_bar: BarEvidence | None
    attachments: list[AttachmentInfo]


class TrackedItem(BaseModel):
    ticker: str
    active: bool

class AliasEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    listing_key: str = Field(min_length=1, max_length=100)
    security_key: str = Field(min_length=1, max_length=128)
    exchange: str = Field(min_length=1, max_length=64)
    share_class: str | None = Field(None, max_length=128)
    start: date
    end: date
    source_url: HttpUrl

    @model_validator(mode="after")
    def valid_dates(self):
        if self.start > self.end:
            raise ValueError("Start must precede end")
        return self
