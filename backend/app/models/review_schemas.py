from datetime import date
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.market_structure.parsers import symbol


class StrictModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid", allow_inf_nan=False)


class Rules(StrictModel):
    version: int = Field(1, ge=1)
    daily_move_pct: float = Field(5, gt=0)
    five_minute_move_pct: float = Field(2, gt=0)
    volume_multiple: float = Field(2, gt=0)
    rsi_low: float = Field(30, gt=0, lt=100)
    rsi_high: float = Field(70, gt=0, lt=100)
    macd_cross: bool = True

    @model_validator(mode="after")
    def ordered(self):
        if self.rsi_low >= self.rsi_high:
            raise ValueError("The lower RSI threshold must precede the upper threshold")
        return self


Origin = Literal["current", "historical"]
Status = Literal["pending", "accepted", "dismissed"]


class Decision(StrictModel):
    status: Status | None = None
    annotation: str | None = Field(None, max_length=10000)

    @model_validator(mode="after")
    def has_change(self):
        if self.status is None and self.annotation is None:
            raise ValueError("Supply a status or annotation")
        return self


class EvidenceLink(StrictModel):
    entry_id: int = Field(gt=0)
    revision: int | None = Field(None, gt=0)
    stance: Literal["supports", "conflicts", "context"] = "context"


class SourceEvidenceLink(StrictModel):
    version_id: int = Field(gt=0)
    stance: Literal["supports", "conflicts", "context"] = "context"


class Exclusion(StrictModel):
    ticker: str
    date: date
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("ticker")
    @classmethod
    def normalize(cls, value: str):
        return symbol(value)


class InvestigationDefinition(StrictModel):
    question: str = Field(min_length=1, max_length=2000)
    event_type: Literal["price_move", "journal_category", "source_observation"]
    event_definition: str = Field(min_length=1, max_length=2000)
    category: str | None = Field(None, min_length=1, max_length=120)
    source: str | None = Field(None, min_length=1, max_length=250)
    venue: str | None = Field(None, min_length=1, max_length=250)
    condition: str | None = Field(None, min_length=1, max_length=250)
    match_fields: dict[str, str | int | float | bool] = Field(default_factory=dict, max_length=15)
    tickers: list[str] = Field(min_length=1, max_length=50)
    benchmark: str
    start: date
    end: date
    horizon_sessions: int = Field(1, ge=1, le=252)
    move_pct: float = Field(5, gt=0)
    event_move_pct: float | None = Field(None, gt=0)
    direction: Literal["up", "down", "either"] = "up"
    as_of: AwareDatetime | None = None
    evidence: list[EvidenceLink] = Field(default_factory=list, max_length=1000)
    source_evidence: list[SourceEvidenceLink] = Field(default_factory=list, max_length=1000)
    exclusions: list[Exclusion] = Field(default_factory=list, max_length=1000)

    @field_validator("tickers")
    @classmethod
    def normalize_tickers(cls, values: list[str]):
        return list(dict.fromkeys(symbol(v) for v in values))

    @field_validator("benchmark")
    @classmethod
    def normalize_benchmark(cls, value: str):
        return symbol(value)

    @model_validator(mode="after")
    def valid(self):
        if self.end < self.start or (self.end - self.start).days > 3660:
            raise ValueError("Select a window of at most ten years in chronological order")
        if set(self.match_fields) & {
            "ticker",
            "source",
            "venue",
            "condition",
            "classification",
            "listing_id",
        }:
            raise ValueError("Use the dedicated source and scope filters for these fields")
        if self.event_type != "price_move" and not self.category:
            raise ValueError("Select an event category or dataset")
        return self
