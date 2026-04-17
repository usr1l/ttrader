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

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
