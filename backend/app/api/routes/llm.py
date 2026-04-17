"""Dev-only diagnostics for the LLM facade.

All routes 404 when `settings.debug` is false so they never surface in prod.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.llm import complete
from app.llm.router import _any_provider_configured  # type: ignore
from app.models.db import LLMUsage

router = APIRouter()


def _require_debug() -> None:
    if not get_settings().debug:
        raise HTTPException(status_code=404)


class PingRequest(BaseModel):
    model: str | None = None
    prompt: str = "Reply with exactly: pong"


@router.post("/ping")
async def ping(payload: PingRequest | None = None) -> dict:
    _require_debug()
    body = payload or PingRequest()
    resp = await complete(
        [{"role": "user", "content": body.prompt}],
        task="dev.ping",
        caller="dev.ping",
        model=body.model,
        max_tokens=32,
        temperature=0.0,
        budget_kind="brief",
        use_disk_cache=True,
    )
    return {
        "text": resp.text,
        "model": resp.model,
        "prompt_tokens": resp.prompt_tokens,
        "completion_tokens": resp.completion_tokens,
        "cached_input_tokens": resp.cached_input_tokens,
        "cost_usd": resp.cost_usd,
        "latency_ms": resp.latency_ms,
        "cache_hit": resp.cache_hit,
    }


@router.get("/usage/today")
def usage_today(db: Session = Depends(get_db)) -> dict:
    _require_debug()
    since = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    rows = (
        db.query(
            LLMUsage.model,
            LLMUsage.task,
            LLMUsage.budget_kind,
            func.sum(LLMUsage.prompt_tokens).label("prompt_tokens"),
            func.sum(LLMUsage.completion_tokens).label("completion_tokens"),
            func.sum(LLMUsage.cached_input_tokens).label("cached_input_tokens"),
            func.sum(LLMUsage.cost_usd).label("cost_usd"),
            func.count(LLMUsage.id).label("calls"),
        )
        .filter(LLMUsage.created_at >= since)
        .group_by(LLMUsage.model, LLMUsage.task, LLMUsage.budget_kind)
        .order_by(desc("cost_usd"))
        .all()
    )
    recent = (
        db.query(LLMUsage)
        .filter(LLMUsage.created_at >= since)
        .order_by(desc(LLMUsage.created_at))
        .limit(20)
        .all()
    )
    return {
        "since": since.isoformat(),
        "rollup": [
            {
                "model": r.model,
                "task": r.task,
                "budget_kind": r.budget_kind,
                "prompt_tokens": int(r.prompt_tokens or 0),
                "completion_tokens": int(r.completion_tokens or 0),
                "cached_input_tokens": int(r.cached_input_tokens or 0),
                "cost_usd": float(r.cost_usd or 0.0),
                "calls": int(r.calls),
            }
            for r in rows
        ],
        "recent": [
            {
                "id": r.id,
                "at": r.created_at.isoformat(),
                "task": r.task,
                "caller": r.caller,
                "model": r.model,
                "budget_kind": r.budget_kind,
                "tokens": r.total_tokens,
                "cached": r.cached_input_tokens,
                "cost_usd": r.cost_usd,
                "latency_ms": r.latency_ms,
                "cache_hit": r.cache_hit,
                "status": r.status,
            }
            for r in recent
        ],
    }


@router.get("/usage/summary")
def usage_summary(
    since: Literal["today", "week", "month"] = "today",
    db: Session = Depends(get_db),
) -> dict:
    _require_debug()
    now = datetime.now(timezone.utc)
    if since == "today":
        cutoff = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif since == "week":
        cutoff = now - timedelta(days=7)
    else:
        cutoff = now - timedelta(days=30)
    rows = (
        db.query(
            LLMUsage.model,
            LLMUsage.budget_kind,
            func.sum(LLMUsage.cost_usd).label("cost_usd"),
            func.sum(LLMUsage.total_tokens).label("tokens"),
            func.count(LLMUsage.id).label("calls"),
        )
        .filter(LLMUsage.created_at >= cutoff)
        .group_by(LLMUsage.model, LLMUsage.budget_kind)
        .order_by(desc("cost_usd"))
        .all()
    )
    total = sum(float(r.cost_usd or 0.0) for r in rows)
    return {
        "since": cutoff.isoformat(),
        "total_cost_usd": total,
        "by_model": [
            {
                "model": r.model,
                "budget_kind": r.budget_kind,
                "cost_usd": float(r.cost_usd or 0.0),
                "tokens": int(r.tokens or 0),
                "calls": int(r.calls),
            }
            for r in rows
        ],
    }


@router.get("/models")
def list_models() -> dict:
    _require_debug()
    s = get_settings()
    return {
        "default": s.llm_default_model,
        "fallback": s.llm_fallback_model,
        "triage": s.llm_triage_model,
        "any_configured": _any_provider_configured(),
        "configured": {
            "openai": bool(s.openai_api_key),
            "anthropic": bool(s.anthropic_api_key),
            "gemini": bool(s.gemini_api_key),
            "groq": bool(s.groq_api_key),
            "openrouter": bool(s.openrouter_api_key),
            "ollama": bool(s.ollama_base_url),
        },
        "budgets": {
            "sentiment_daily_usd": s.llm_sentiment_budget_daily_usd,
            "brief_daily_usd": s.llm_brief_budget_daily_usd,
        },
    }
