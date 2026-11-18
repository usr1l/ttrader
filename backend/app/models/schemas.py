from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


Direction = Literal["LONG", "SHORT", "NEUTRAL"]
Timeframe = Literal["SHORT_TERM", "LONG_TERM"]
SentimentLabel = Literal["positive", "neutral", "negative"]
SentimentSourceKind = Literal["social", "news"]


class SentimentScore(BaseModel):
    """Output of SentimentScorer.score().

    - `polarity` is derived from class probabilities as `P(positive) - P(negative)`.
    - `confidence` is the probability of the argmax class.
    - `probabilities` carries the full distribution so Phase 8 briefs can reason
      about near-miss classifications (e.g. 0.52 positive / 0.45 neutral).
    """

    label: SentimentLabel
    polarity: float = Field(ge=-1.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    model: str
    probabilities: dict[str, float]
    source_kind: SentimentSourceKind


SentimentWindow = Literal["5m", "1h", "24h", "7d"]
SentimentTopic = Literal["earnings", "fda", "macro", "rumor", "other"]


class MentionScoreRead(BaseModel):
    """Final + base verdicts persisted for a mention."""

    id: int
    mention_id: int
    ticker: str
    source_kind: SentimentSourceKind
    label: SentimentLabel
    polarity: float
    confidence: float
    model: str
    probabilities: dict[str, float] | None
    base_label: SentimentLabel
    base_polarity: float
    base_confidence: float
    base_model: str
    base_probabilities: dict[str, float]
    escalated: bool
    topic: SentimentTopic
    keywords: list[str]
    created_at: datetime

    model_config = {"from_attributes": True}


class SentimentMentionRead(BaseModel):
    """A raw mention joined to its score, for the mentions feed."""

    id: int
    source: str
    external_id: str
    ticker: str
    author: str
    title: str
    text: str
    url: str
    created_at: datetime

    label: SentimentLabel | None = None
    polarity: float | None = None
    confidence: float | None = None
    topic: SentimentTopic | None = None
    escalated: bool | None = None


class SentimentRollupRead(BaseModel):
    window: SentimentWindow
    as_of: datetime
    mention_count: int
    positive_pct: float
    negative_pct: float
    neutral_pct: float
    avg_polarity: float
    net_polarity: float
    velocity: float
    source_mix: dict[str, int] = Field(default_factory=dict)
    top_posts: dict[str, list[int]] = Field(default_factory=dict)

    model_config = {"from_attributes": True}


class SentimentTickerResponse(BaseModel):
    ticker: str
    last_updated: datetime | None = None
    windows: dict[str, SentimentRollupRead | None] = Field(default_factory=dict)


class SentimentVelocityPoint(BaseModel):
    as_of: datetime
    avg_polarity: float
    net_polarity: float
    mention_count: int
    velocity: float


class SentimentPipelineRunResponse(BaseModel):
    scored: int
    escalated: int
    budget_blocked: int
    errors: int
    fetched: int


class SentimentRollupRunResponse(BaseModel):
    tickers_rolled: int
    windows_processed: list[SentimentWindow]
    inserted: int
    updated: int


class WatchlistBase(BaseModel):
    ticker: str = Field(min_length=1, max_length=16)
    name: str = ""
    sector: str = ""
    active: bool = True

    @field_validator("ticker")
    @classmethod
    def normalize_ticker(cls, value: str) -> str:
        return value.strip().upper()


class WatchlistCreate(WatchlistBase):
    pass


class WatchlistUpdate(BaseModel):
    name: str | None = None
    sector: str | None = None
    active: bool | None = None


class WatchlistRead(WatchlistBase):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class PriceCandle(BaseModel):
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int


class Quote(BaseModel):
    ticker: str
    exchange: str | None = None
    price: float
    previous_close: float
    change: float
    change_percent: float
    volume: int
    timestamp: datetime


class TickerInfo(BaseModel):
    ticker: str
    name: str = ""
    exchange: str = ""
    currency: str = "USD"


class SecurityIdentifiers(BaseModel):
    ticker: str
    name: str | None = None
    exchange: str | None = None
    currency: str | None = None
    country: str | None = None
    sector: str | None = None
    security_type: str | None = None
    cik: str | None = None
    isin: str | None = None
    figi: str | None = None
    sources: list[str] = Field(default_factory=list)


class OptionContract(BaseModel):
    contract_symbol: str
    strike: float
    last_price: float | None = None
    bid: float | None = None
    ask: float | None = None
    volume: int | None = None
    open_interest: int | None = None
    implied_volatility: float | None = None
    in_the_money: bool | None = None
    last_trade_at: datetime | None = None


class OptionsChain(BaseModel):
    ticker: str
    expiration: str
    calls: list[OptionContract]
    puts: list[OptionContract]


class SignalBase(BaseModel):
    ticker: str
    strategy_name: str
    direction: Direction
    confidence: float = Field(ge=0.0, le=1.0)
    entry_price: float
    target_price: float
    stop_loss: float
    timeframe: Timeframe
    metadata: dict[str, Any] = Field(default_factory=dict)


class SignalCreate(SignalBase):
    pass


class SignalRead(SignalBase):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class StrategyConfigRead(BaseModel):
    id: int
    name: str
    weight: float
    enabled: bool
    parameters: dict[str, Any]
    backtest_win_rate: float
    backtest_profit_factor: float
    last_backtested: datetime | None = None

    model_config = {"from_attributes": True}


class StrategyConfigUpdate(BaseModel):
    weight: float | None = None
    enabled: bool | None = None
    parameters: dict[str, Any] | None = None


class BacktestResult(BaseModel):
    strategy_name: str
    ticker: str
    total_trades: int
    wins: int
    losses: int
    win_rate: float
    profit_factor: float
    avg_return_pct: float
    avg_win: float
    avg_loss: float
    max_drawdown_pct: float
    sharpe_ratio: float
    total_return_pct: float


class BacktestRequest(BaseModel):
    strategy_name: str
    ticker: str
    period: str = "6mo"
    interval: str = "1d"


class BacktestRunAllRequest(BaseModel):
    tickers: list[str] = Field(default_factory=list)
    period: str = "6mo"
    interval: str = "1d"


class BacktestRunRead(BacktestResult):
    id: int
    period: str
    interval: str
    created_at: datetime

    model_config = {"from_attributes": True}


class BacktestTradeRead(BaseModel):
    id: int
    run_id: int
    ticker: str
    direction: Direction
    entry_price: float
    exit_price: float
    target_price: float
    stop_loss: float
    return_pct: float
    bars_held: int
    exit_reason: Literal["target", "stop", "timeout"]
    entry_time: datetime
    exit_time: datetime

    model_config = {"from_attributes": True}


class CalibratedWeight(BaseModel):
    strategy_name: str
    old_weight: float
    new_weight: float
    avg_win_rate: float
    avg_profit_factor: float


class CalibrateResponse(BaseModel):
    updated: list[CalibratedWeight]


class AggregatedSignal(BaseModel):
    ticker: str
    direction: Direction
    overall_score: float = Field(ge=0.0, le=1.0)
    recommendation: Literal["STRONG_BUY", "BUY", "HOLD", "SELL", "STRONG_SELL"]
    contributing_signals: list[SignalBase] = Field(default_factory=list)
    estimated_success_pct: float = Field(ge=0.0, le=100.0)
    suggested_lot_size: int = Field(ge=0)


class ScannerRunResponse(BaseModel):
    scan_type: str
    scanned_count: int
    generated_signals: int
    movers: list[str]


class ScanResultRead(BaseModel):
    id: int
    scan_type: str
    scan_time: datetime
    results: dict[str, Any]
    signals_generated: int

    model_config = {"from_attributes": True}


TrainingRunStatus = Literal["queued", "running", "completed", "failed", "blocked"]
ForecastLineStyle = Literal["solid", "dashed", "dotted"]


class ProviderStatusRead(BaseModel):
    provider: str
    configured: bool
    options_history_available: bool
    entitlement_status: Literal["available", "missing_key", "disabled", "unknown", "error"] = "unknown"
    messages: list[str] = Field(default_factory=list)


class TrainingRunCreate(BaseModel):
    ticker: str = Field(min_length=1, max_length=16)
    years: int = Field(default=2, ge=1, le=10)
    include_options: bool = True
    publish: bool = True

    @field_validator("ticker")
    @classmethod
    def normalize_training_ticker(cls, value: str) -> str:
        from app.market_structure.parsers import symbol

        return symbol(value)


class TrainingRunRead(BaseModel):
    id: int
    ticker: str
    status: TrainingRunStatus
    years: int
    provider: str
    started_at: datetime | None
    finished_at: datetime | None
    missing_data: list[str] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    selected_model_id: int | None = None
    error_message: str | None = None
    provider_status: ProviderStatusRead | None = None
    created_at: datetime
    updated_at: datetime


class ForecastLine(BaseModel):
    key: str
    label: str
    price: float
    color: str
    style: ForecastLineStyle = "solid"
    description: str = ""


class ForecastTradeSetup(BaseModel):
    direction: Direction
    entry_price: float
    buy_zone_low: float
    buy_zone_high: float
    target_price: float
    stop_loss: float
    exit_price: float
    reward_risk: float
    confidence: float = Field(ge=0.0, le=1.0)
    position_size_note: str


class ForecastFactor(BaseModel):
    name: str
    value: float
    score: float = Field(ge=-1.0, le=1.0)
    direction: Direction
    description: str


class ForecastModelStatus(BaseModel):
    status: Literal["ready", "no_model", "blocked", "stale", "error"]
    model_id: int | None = None
    ticker: str
    trained_at: datetime | None = None
    provider: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    missing_data: list[str] = Field(default_factory=list)
    message: str = ""


class StockForecastResponse(BaseModel):
    ticker: str
    as_of: datetime
    model_status: ForecastModelStatus
    lines: list[ForecastLine] = Field(default_factory=list)
    trade_setup: ForecastTradeSetup | None = None
    factors: list[ForecastFactor] = Field(default_factory=list)
