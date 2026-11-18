from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class SourceStatus(BaseModel):
    dataset: str
    source_url: str
    status: str
    first_seen_at: datetime
    retrieved_at: datetime
    published_at: datetime | None
    coverage_start: date | None
    coverage_end: date | None
    error: str | None

    model_config = {"from_attributes": True}


class ShortInterestPoint(BaseModel):
    version_id: int | None = None
    settlement_date: date
    shares_short: float
    previous_shares_short: float | None
    average_daily_volume: float | None
    days_to_cover: float | None
    revision: bool

    model_config = {"from_attributes": True}


class ShortVolumePoint(BaseModel):
    version_id: int | None = None
    trade_date: date
    short_volume: float
    short_exempt_volume: float
    total_volume: float
    short_ratio: float | None
    markets: str


class ShortActivityResponse(BaseModel):
    ticker: str
    short_interest: list[ShortInterestPoint]
    short_volume: list[ShortVolumePoint]
    sources: list[SourceStatus]
    notes: list[str]


class FailPoint(BaseModel):
    settlement_date: date
    cusip: str
    quantity: int
    change: int | None
    percentile: float | None
    baseline_count: int = 0
    version_id: int | None = None
    reference_price: float | None


class FailsResponse(BaseModel):
    ticker: str
    cusips: list[str]
    selected_cusip: str | None
    records: list[FailPoint]
    sources: list[SourceStatus]
    notes: list[str]


class RefreshRequest(BaseModel):
    datasets: list[Literal["short_interest", "short_volume", "fails"]] = Field(
        default_factory=lambda: ["short_interest", "short_volume", "fails"], min_length=1, max_length=3,
    )
    short_volume_days: int = Field(default=20, ge=1, le=90)
    fails_months: int = Field(default=6, ge=1, le=72)


class RefreshResponse(BaseModel):
    ticker: str
    results: list[dict[str, Any]]


class FailEvent(BaseModel):
    settlement_date: date
    anchor_date: date
    end_date: date
    quantity: int
    ticker_return_pct: float
    spy_return_pct: float
    excess_return_pct: float


class EventAnalysisResponse(BaseModel):
    ticker: str
    offset: int
    counting: Literal["calendar", "sessions"]
    horizon: int
    events: list[FailEvent]
    baseline_count: int
    mean_excess_return_pct: float | None
    baseline_mean_excess_return_pct: float | None
    notes: list[str]


class PublicRowVersion(BaseModel):
    version_id: int
    release_id: int
    import_id: int
    dataset: str
    ticker: str
    measurement_date: date
    cusip: str | None
    status: Literal["reported", "withdrawn"]
    values: dict | None
    source_url: str
    checksum: str
    available_at: datetime
    availability_basis: Literal["observed_utc"] = "observed_utc"
    legacy: bool


class BalanceEvidence(BaseModel):
    status: Literal["reported", "inferred_zero", "unknown"]
    quantity: int | None
    identity_version_id: int | None = None
    version_id: int | None = None
    release_id: int | None = None
    source_url: str | None = None
    checksum: str | None = None
