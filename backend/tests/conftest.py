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

    # Reload modules that cached settings at import time
    from app import config, database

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

    cost_meter.clear_cache()
    yield
    cost_meter.clear_cache()
