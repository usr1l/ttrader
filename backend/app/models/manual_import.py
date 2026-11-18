from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

from app.market_structure.parsers import symbol

FileKind = Literal["print", "swap", "tariff", "news", "social", "spreadsheet"]
Classification = Literal["observation", "attributed_claim", "hypothesis"]
MAX_BYTES = 8 * 1024 * 1024


class CompleteCoverage(BaseModel):
    start: date
    end: date
    venue: str = Field(min_length=1, max_length=250)
    condition: str = Field(min_length=1, max_length=250)

    @model_validator(mode="after")
    def bounded(self):
        if self.start > self.end or (self.end - self.start).days > 3660:
            raise ValueError("Coverage must span at most ten years in chronological order")
        return self


class ManualFile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    filename: str = Field(min_length=1, max_length=255)
    content_base64: str = Field(min_length=1, max_length=4*((MAX_BYTES+2)//3))
    ticker: str
    dataset: FileKind
    source: str = Field(min_length=1, max_length=250)
    source_url: HttpUrl | None = None
    classification: Classification = "observation"
    unit: str = Field(min_length=1, max_length=64)
    mapping: dict[str, str] = Field(default_factory=dict, max_length=64)
    venue: str = Field("", max_length=250)
    condition: str = Field("", max_length=250)
    coverage: CompleteCoverage | None = None

    @field_validator("ticker")
    @classmethod
    def normalize_symbol(cls, value):
        return symbol(value)

    @model_validator(mode="after")
    def valid_coverage(self):
        if self.coverage and (self.classification != "observation" or not self.source_url
                              or self.venue != self.coverage.venue or self.condition != self.coverage.condition):
            raise ValueError("Complete coverage requires source observations, a source URL, and matching venue and condition")
        return self


class ConfirmFile(ManualFile):
    preview_token: str = Field(pattern="^[a-f0-9]{64}$")
