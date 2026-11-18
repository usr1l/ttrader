from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.common.time import utc_now
from app.database import Base


class Watchlist(Base):
    __tablename__ = "watchlist"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticker: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    sector: Mapped[str] = mapped_column(String(255), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class PriceHistory(Base):
    __tablename__ = "price_history"
    __table_args__ = (UniqueConstraint("ticker", "timestamp", "timeframe", name="uq_price_history"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[int] = mapped_column(Integer)
    timeframe: Mapped[str] = mapped_column(String(16), index=True)


class Signal(Base):
    __tablename__ = "signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    strategy_name: Mapped[str] = mapped_column(String(64), index=True)
    direction: Mapped[str] = mapped_column(String(16), index=True)
    confidence: Mapped[float] = mapped_column(Float)
    entry_price: Mapped[float] = mapped_column(Float)
    target_price: Mapped[float] = mapped_column(Float)
    stop_loss: Mapped[float] = mapped_column(Float)
    timeframe: Mapped[str] = mapped_column(String(16), index=True)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)


class StrategyConfig(Base):
    __tablename__ = "strategy_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    backtest_win_rate: Mapped[float] = mapped_column(Float, default=0.0)
    backtest_profit_factor: Mapped[float] = mapped_column(Float, default=0.0)
    last_backtested: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ScanResult(Base):
    __tablename__ = "scan_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    scan_type: Mapped[str] = mapped_column(String(32), index=True)
    scan_time: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)
    results: Mapped[dict] = mapped_column(JSON, default=dict)
    signals_generated: Mapped[int] = mapped_column(Integer, default=0)


class BacktestRun(Base):
    __tablename__ = "backtest_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    strategy_name: Mapped[str] = mapped_column(String(64), index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    period: Mapped[str] = mapped_column(String(16))
    interval: Mapped[str] = mapped_column(String(16))
    total_trades: Mapped[int] = mapped_column(Integer, default=0)
    wins: Mapped[int] = mapped_column(Integer, default=0)
    losses: Mapped[int] = mapped_column(Integer, default=0)
    win_rate: Mapped[float] = mapped_column(Float, default=0.0)
    profit_factor: Mapped[float] = mapped_column(Float, default=0.0)
    avg_return_pct: Mapped[float] = mapped_column(Float, default=0.0)
    avg_win: Mapped[float] = mapped_column(Float, default=0.0)
    avg_loss: Mapped[float] = mapped_column(Float, default=0.0)
    max_drawdown_pct: Mapped[float] = mapped_column(Float, default=0.0)
    sharpe_ratio: Mapped[float] = mapped_column(Float, default=0.0)
    total_return_pct: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)


class BacktestTrade(Base):
    __tablename__ = "backtest_trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("backtest_runs.id", ondelete="CASCADE"), index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    direction: Mapped[str] = mapped_column(String(16))
    entry_price: Mapped[float] = mapped_column(Float)
    exit_price: Mapped[float] = mapped_column(Float)
    target_price: Mapped[float] = mapped_column(Float)
    stop_loss: Mapped[float] = mapped_column(Float)
    return_pct: Mapped[float] = mapped_column(Float)
    bars_held: Mapped[int] = mapped_column(Integer)
    exit_reason: Mapped[str] = mapped_column(String(16))
    entry_time: Mapped[datetime] = mapped_column(DateTime)
    exit_time: Mapped[datetime] = mapped_column(DateTime)


class LLMUsage(Base):
    __tablename__ = "llm_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)
    task: Mapped[str] = mapped_column(String(64), index=True)
    caller: Mapped[str] = mapped_column(String(128))
    model: Mapped[str] = mapped_column(String(128), index=True)
    budget_kind: Mapped[str] = mapped_column(String(32), default="brief", index=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cached_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="ok", index=True)
    error_type: Mapped[str | None] = mapped_column(String(64), nullable=True)


class RawMention(Base):
    """One row per (submission, ticker) pair from any ingestion source.

    Multi-ticker posts fan out to N rows with the same `external_id` but
    different `ticker` values — hence the composite unique constraint.
    """

    __tablename__ = "raw_mentions"
    __table_args__ = (
        UniqueConstraint("source", "external_id", "ticker", name="uq_raw_mentions_source_extid_ticker"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    source: Mapped[str] = mapped_column(String(32), index=True)  # "reddit" in v1
    external_id: Mapped[str] = mapped_column(String(64), index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    author: Mapped[str] = mapped_column(String(128), default="")
    title: Mapped[str] = mapped_column(String(512), default="")
    text: Mapped[str] = mapped_column(String, default="")  # TEXT (title + selftext)
    url: Mapped[str] = mapped_column(String(512), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)  # source-reported time
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)
    raw_json: Mapped[dict] = mapped_column(JSON, default=dict)


class ScraperCursor(Base):
    """Per-source watermark + failure counters for incremental ingestion.

    `last_seen_id` is source-defined: for Reddit it's the max submission
    `created_utc` (as a string) observed during the last successful run.
    """

    __tablename__ = "scraper_cursor"

    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    last_seen_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)


class MentionScore(Base):
    """Final + base-model verdicts for one raw mention.

    Every row preserves BERT's original output in the `base_*` columns so we
    can audit BERT-vs-LLM disagreement and replay recalibration without
    re-scoring. When `escalated=True`, the scalar verdict fields are the
    LLM's output and `probabilities_json` is null (LLM doesn't return a
    distribution); the full BERT distribution lives in `base_probabilities_json`.
    """

    __tablename__ = "mention_scores"
    __table_args__ = (
        UniqueConstraint("mention_id", name="uq_mention_scores_mention_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    mention_id: Mapped[int] = mapped_column(
        ForeignKey("raw_mentions.id", ondelete="CASCADE"), index=True
    )
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    source_kind: Mapped[str] = mapped_column(String(16))  # "social" | "news"

    # Final verdict (== base verdict unless escalated)
    label: Mapped[str] = mapped_column(String(16), index=True)
    polarity: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float] = mapped_column(Float)
    model: Mapped[str] = mapped_column(String(128), index=True)
    probabilities_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Base (BERT) verdict — always preserved for auditing
    base_label: Mapped[str] = mapped_column(String(16))
    base_polarity: Mapped[float] = mapped_column(Float)
    base_confidence: Mapped[float] = mapped_column(Float)
    base_model: Mapped[str] = mapped_column(String(128))
    base_probabilities_json: Mapped[dict] = mapped_column(JSON, default=dict)

    escalated: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    topic: Mapped[str] = mapped_column(String(32), default="other", index=True)
    keywords_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)


class SentimentRollup(Base):
    """Per-ticker, per-window aggregated sentiment snapshot."""

    __tablename__ = "sentiment_rollups"
    __table_args__ = (
        UniqueConstraint("ticker", "window", "as_of", name="uq_sentiment_rollups_ticker_window_as_of"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    window: Mapped[str] = mapped_column(String(8), index=True)  # "5m" | "1h" | "24h" | "7d"
    as_of: Mapped[datetime] = mapped_column(DateTime, index=True)

    mention_count: Mapped[int] = mapped_column(Integer, default=0)
    positive_pct: Mapped[float] = mapped_column(Float, default=0.0)
    negative_pct: Mapped[float] = mapped_column(Float, default=0.0)
    neutral_pct: Mapped[float] = mapped_column(Float, default=0.0)
    avg_polarity: Mapped[float] = mapped_column(Float, default=0.0)
    net_polarity: Mapped[float] = mapped_column(Float, default=0.0)
    velocity: Mapped[float] = mapped_column(Float, default=0.0)

    source_mix_json: Mapped[dict] = mapped_column(JSON, default=dict)
    top_posts_json: Mapped[dict] = mapped_column(JSON, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)


class OptionsHistory(Base):
    """Per-contract daily snapshot row.

    Hot layer only — rows older than `HISTORY_HOT_RETENTION_DAYS` are rolled
    out to Parquet partitions by the nightly compaction job.
    """

    __tablename__ = "options_history"
    __table_args__ = (
        UniqueConstraint(
            "ticker",
            "snapshot_date",
            "contract_symbol",
            name="uq_options_history_ticker_date_contract",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    snapshot_date: Mapped[datetime] = mapped_column(DateTime, index=True)
    contract_symbol: Mapped[str] = mapped_column(String(32), index=True)
    expiration: Mapped[str] = mapped_column(String(16))
    strike: Mapped[float] = mapped_column(Float)
    side: Mapped[str] = mapped_column(String(8))  # "call" | "put"
    bid: Mapped[float | None] = mapped_column(Float, nullable=True)
    ask: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    volume: Mapped[int | None] = mapped_column(Integer)
    open_interest: Mapped[int | None] = mapped_column(Integer)
    legacy_counts: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    iv: Mapped[float | None] = mapped_column(Float, nullable=True)
    in_the_money: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    spot_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_json: Mapped[dict] = mapped_column(JSON, default=dict)


class UnusualOption(Base):
    """One row per flagged unusual-options hit.

    Sparse by design — only contracts that trip a heuristic land here.
    """

    __tablename__ = "unusual_options"
    __table_args__ = (
        UniqueConstraint(
            "ticker",
            "as_of",
            "contract_symbol",
            name="uq_unusual_options_ticker_asof_contract",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    as_of: Mapped[datetime] = mapped_column(DateTime, index=True)
    contract_symbol: Mapped[str] = mapped_column(String(32))
    expiration: Mapped[str] = mapped_column(String(16))
    strike: Mapped[float] = mapped_column(Float)
    side: Mapped[str] = mapped_column(String(8))  # "call" | "put"
    volume: Mapped[int | None] = mapped_column(Integer)
    open_interest: Mapped[int | None] = mapped_column(Integer)
    legacy_counts: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    vol_oi_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    iv: Mapped[float | None] = mapped_column(Float, nullable=True)
    iv_z: Mapped[float | None] = mapped_column(Float, nullable=True)
    spot_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    unusual_reasons_json: Mapped[dict] = mapped_column(JSON, default=dict)  # list[str]
    score: Mapped[float] = mapped_column(Float, default=0.0)
    raw_json: Mapped[dict] = mapped_column(JSON, default=dict)


class DataCacheCursor(Base):
    """Per-(ticker, kind) watermark for resumable historical backfills.

    `kind` distinguishes equity OHLCV vs options-chain backfills so the two
    can progress independently.
    """

    __tablename__ = "data_cache_cursor"
    __table_args__ = (
        UniqueConstraint("ticker", "kind", name="uq_data_cache_cursor_ticker_kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)  # "equity" | "options"
    earliest_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    latest_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    rows_written: Mapped[int] = mapped_column(Integer, default=0)


class TrainingRun(Base):
    __tablename__ = "training_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    years: Mapped[int] = mapped_column(Integer, default=1)
    provider: Mapped[str] = mapped_column(String(32), default="yfinance")
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    missing_data_json: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics_json: Mapped[dict] = mapped_column(JSON, default=dict)
    selected_model_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)


class TrainedModel(Base):
    __tablename__ = "trained_models"
    __table_args__ = (
        UniqueConstraint("ticker", "model_key", name="uq_trained_models_ticker_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("training_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    model_key: Mapped[str] = mapped_column(String(128), index=True)
    model_kind: Mapped[str] = mapped_column(String(64))
    artifact_path: Mapped[str] = mapped_column(String(512))
    feature_columns_json: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics_json: Mapped[dict] = mapped_column(JSON, default=dict)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    selected: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)


class OptionsOHLCV(Base):
    __tablename__ = "options_ohlcv"
    __table_args__ = (
        UniqueConstraint(
            "contract_symbol",
            "timestamp",
            "timeframe",
            name="uq_options_ohlcv_contract_timeframe",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    contract_symbol: Mapped[str] = mapped_column(String(32), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    timeframe: Mapped[str] = mapped_column(String(16), default="1d", index=True)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[int] = mapped_column(Integer, default=0)
    vwap: Mapped[float | None] = mapped_column(Float, nullable=True)
    transactions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    open_interest: Mapped[int | None] = mapped_column(Integer, nullable=True)
    iv: Mapped[float | None] = mapped_column(Float, nullable=True)
    delta: Mapped[float | None] = mapped_column(Float, nullable=True)
    gamma: Mapped[float | None] = mapped_column(Float, nullable=True)
    theta: Mapped[float | None] = mapped_column(Float, nullable=True)
    vega: Mapped[float | None] = mapped_column(Float, nullable=True)
    raw_json: Mapped[dict] = mapped_column(JSON, default=dict)


class OptionContractReference(Base):
    __tablename__ = "option_contract_reference"
    __table_args__ = (
        UniqueConstraint("contract_symbol", name="uq_option_contract_reference_symbol"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ticker: Mapped[str] = mapped_column(String(16), index=True)
    contract_symbol: Mapped[str] = mapped_column(String(32), index=True)
    expiration: Mapped[str] = mapped_column(String(16), index=True)
    strike: Mapped[float] = mapped_column(Float)
    side: Mapped[str] = mapped_column(String(8), index=True)
    exercise_style: Mapped[str] = mapped_column(String(32), default="")
    shares_per_contract: Mapped[int] = mapped_column(Integer, default=100)
    primary_exchange: Mapped[str] = mapped_column(String(32), default="")
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    raw_json: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, index=True)
