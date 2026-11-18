from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Core
    app_name: str = "TTrader API"
    env: str = "dev"
    debug: bool = True
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173"
    cors_origin_regex: str = r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
    database_url: str = "sqlite:///./ttrader.db"
    default_data_provider: str = "yfinance"
    scanner_premarket_cron: str = "0 7 * * 1-5"
    scanner_intraday_cron: str = "*/15 9-16 * * 1-5"
    market_timezone: str = "America/New_York"

    # LLM provider keys (all optional; at least one required if any LLM feature is used)
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None
    gemini_api_key: str | None = None
    groq_api_key: str | None = None
    openrouter_api_key: str | None = None
    ollama_base_url: str | None = None

    # Model routing (LiteLLM provider/model format)
    llm_default_model: str = "openai/gpt-4.1-mini"
    llm_fallback_model: str = "openai/gpt-4o-mini"
    llm_triage_model: str = "groq/llama-3.3-70b-versatile"

    # Budgets — split so sentiment escalation can't starve briefs
    llm_sentiment_budget_daily_usd: float = 1.00
    llm_brief_budget_daily_usd: float = 2.00

    # On-disk LLM response cache
    llm_cache_enabled: bool = True
    llm_cache_dir: str = ".cache/llm"

    # Phase 2 — Local sentiment scoring
    sentiment_warmup_enabled: bool = False
    sentiment_social_model_id: str = "cardiffnlp/twitter-roberta-base-sentiment-latest"
    sentiment_news_model_id: str = "ProsusAI/finbert"
    huggingface_api_token: str | None = None

    # Phase 3 — Reddit ingestion
    # auth_mode: "public" uses reddit.com/r/X/new.json (no auth, ~60 req/min),
    #           "oauth" uses PRAW with client_id/secret (100 req/min).
    reddit_auth_mode: str = "public"
    reddit_client_id: str | None = None
    reddit_client_secret: str | None = None
    reddit_user_agent: str = "ttrader/0.1 by ttrader-dev"
    reddit_subreddits: str = "wallstreetbets,stocks,options,investing,StockMarket"
    reddit_fetch_limit: int = 100
    reddit_initial_lookback: int = 25
    sentiment_scrape_reddit_cron: str = "*/5 * * * *"

    # Phase 4 — Scoring pipeline + rollups
    reddit_high_signal_score_threshold: int = 50
    sentiment_pipeline_batch_size: int = 200
    sentiment_pipeline_cron: str = "*/1 * * * *"
    sentiment_rollup_short_cron: str = "*/1 * * * *"
    sentiment_rollup_medium_cron: str = "*/5 * * * *"
    sentiment_rollup_long_cron: str = "0 * * * *"

    # Phase 5a — Unusual options + local historical cache
    # Storage
    history_data_dir: str = "~/.ttrader/history"
    history_hot_retention_days: int = 30  # SQLite keeps last N days; older → Parquet

    # Options history provider + local model artifacts
    polygon_api_key: str | None = None
    options_history_provider: str = "yfinance"  # "polygon" enables historical options bars
    training_min_rows: int = 90
    training_min_trades: int = 8
    training_model_dir: str = "models"

    # Public research sources. SEC recommends an identifying User-Agent with contact details.
    fred_api_key: str | None = None
    sec_user_agent: str = "TTrader/0.1 personal research"
    research_tickers: str = ""
    research_provider_spacing_seconds: float = 1.0
    research_refresh_cron: str = "15 19 * * 1-5"

    # Nightly schedule
    options_snapshot_cron: str = "15 18 * * 1-5"  # 6:15pm ET, after close
    options_compaction_cron: str = "0 3 * * *"  # 3am daily, SQLite→Parquet
    options_snapshot_universe: str = "watchlist"  # "watchlist" | "sp100" (later)

    # Unusual-ness thresholds (tunable)
    unusual_vol_oi_ratio: float = 2.0
    unusual_min_volume: int = 500
    unusual_iv_z_sigma: float = 2.0
    unusual_pc_ratio_upper: float = 1.5
    unusual_pc_ratio_lower: float = 0.5
    unusual_single_contract_multiple: float = 10.0
    unusual_iv_baseline_days: int = 30

    @property
    def history_data_path(self) -> str:
        """Expanded absolute path for the historical data directory."""
        import os
        return os.path.expanduser(self.history_data_dir)

    @property
    def training_artifact_path(self) -> str:
        """Expanded absolute path for local model artifacts."""
        import os
        return os.path.join(self.history_data_path, self.training_model_dir)

    @property
    def reddit_subreddit_list(self) -> list[str]:
        return [s.strip() for s in self.reddit_subreddits.split(",") if s.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
