"""Shared test fixtures.

Each test gets a fresh SQLite DB + freshly-configured settings so state from
one test can't leak into another. Provider keys are set to synthetic values
so `_any_provider_configured()` returns True and we can reach the router's
provider-dispatch code paths (which the test then mocks).
"""
from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator

import pytest

from app.common import cost_meter


@pytest.fixture(autouse=True)
def _isolated_db_and_settings(monkeypatch, tmp_path) -> Iterator[None]:
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("LLM_CACHE_DIR", str(tmp_path / "llmcache"))
    # Reasonable defaults for tests unless overridden
    monkeypatch.setenv("LLM_DEFAULT_MODEL", "openai/gpt-4.1-mini")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "openai/gpt-4o-mini")
    monkeypatch.setenv("LLM_SENTIMENT_BUDGET_DAILY_USD", "1.00")
    monkeypatch.setenv("LLM_BRIEF_BUDGET_DAILY_USD", "2.00")
    # Synthetic provider keys so _any_provider_configured() is True
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    # Default tests to oauth mode so a test that forgets to mock httpx doesn't
    # accidentally call real Reddit. Public-path tests inject their own client.
    monkeypatch.setenv("REDDIT_AUTH_MODE", "oauth")
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)

    # Isolate settings from the committed backend/.env (which may hold real
    # provider keys in a dev environment). Point env_file at a nonexistent
    # path so only monkeypatched env vars feed into Settings.
    from app import config, database
    from pydantic_settings import SettingsConfigDict

    monkeypatch.setattr(
        config.Settings,
        "model_config",
        SettingsConfigDict(
            env_file=str(tmp_path / "__no_env__"),
            env_file_encoding="utf-8",
            extra="ignore",
        ),
    )

    config.get_settings.cache_clear()
    # Rebuild engine with the new URL
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    new_url = config.get_settings().database_url
    new_engine = create_engine(
        new_url,
        connect_args={"check_same_thread": False} if new_url.startswith("sqlite") else {},
    )
    database.engine = new_engine
    database.SessionLocal = sessionmaker(
        bind=new_engine, autoflush=False, autocommit=False, class_=database.Session
    )
    # Create all tables (tests don't need Alembic overhead)
    database.Base.metadata.create_all(bind=new_engine)

    # Stamp the DB at the current Alembic head so lifespan's upgrade_to_head
    # is a no-op when a test constructs the FastAPI app.
    from pathlib import Path
    from alembic import command
    from alembic.config import Config as AlembicConfig

    backend_root = Path(__file__).resolve().parents[1]
    alembic_cfg = AlembicConfig(str(backend_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", new_url)
    command.stamp(alembic_cfg, "head")

    cost_meter.clear_cache()
    yield
    cost_meter.clear_cache()
