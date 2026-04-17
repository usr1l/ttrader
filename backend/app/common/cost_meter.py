"""Tracks LLM spend per budget kind.

- `record_usage(...)` inserts one `llm_usage` row.
- `today_spend_usd(kind)` returns today's OK-status spend for that budget.
- `would_exceed_budget(kind, incremental)` checks the matching daily cap.

The daily spend is cached in-process for 60s so a burst of classify calls
doesn't hammer SQLite.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import func

from app import database
from app.config import get_settings
from app.models.db import LLMUsage

BudgetKind = Literal["sentiment", "brief"]

_SPEND_CACHE: dict[tuple[str, str], tuple[float, float]] = {}  # (kind, date_str) -> (spend, ts)
_SPEND_TTL_SECONDS = 60.0


def _today_utc_midnight() -> datetime:
    now = datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _cache_key(budget_kind: str) -> tuple[str, str]:
    return (budget_kind, _today_utc_midnight().date().isoformat())


def _invalidate_cache(budget_kind: str) -> None:
    _SPEND_CACHE.pop(_cache_key(budget_kind), None)


def record_usage(
    *,
    task: str,
    caller: str,
    model: str,
    budget_kind: BudgetKind,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cached_input_tokens: int = 0,
    cost_usd: float = 0.0,
    latency_ms: int = 0,
    cache_hit: bool = False,
    status: str = "ok",
    error_type: str | None = None,
) -> None:
    row = LLMUsage(
        task=task,
        caller=caller,
        model=model,
        budget_kind=budget_kind,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=prompt_tokens + completion_tokens,
        cached_input_tokens=cached_input_tokens,
        cost_usd=cost_usd,
        latency_ms=latency_ms,
        cache_hit=cache_hit,
        status=status,
        error_type=error_type,
    )
    with database.SessionLocal() as db:
        db.add(row)
        db.commit()
    if status == "ok" and cost_usd > 0:
        _invalidate_cache(budget_kind)


def today_spend_usd(budget_kind: BudgetKind) -> float:
    key = _cache_key(budget_kind)
    now = time.monotonic()
    cached = _SPEND_CACHE.get(key)
    if cached is not None and (now - cached[1]) < _SPEND_TTL_SECONDS:
        return cached[0]

    since = _today_utc_midnight()
    with database.SessionLocal() as db:
        total = (
            db.query(func.coalesce(func.sum(LLMUsage.cost_usd), 0.0))
            .filter(LLMUsage.created_at >= since)
            .filter(LLMUsage.budget_kind == budget_kind)
            .filter(LLMUsage.status == "ok")
            .scalar()
        )
    spend = float(total or 0.0)
    _SPEND_CACHE[key] = (spend, now)
    return spend


def would_exceed_budget(budget_kind: BudgetKind, incremental_usd: float) -> bool:
    settings = get_settings()
    cap = (
        settings.llm_sentiment_budget_daily_usd
        if budget_kind == "sentiment"
        else settings.llm_brief_budget_daily_usd
    )
    return (today_spend_usd(budget_kind) + incremental_usd) > cap


def clear_cache() -> None:
    """Used in tests."""
    _SPEND_CACHE.clear()
