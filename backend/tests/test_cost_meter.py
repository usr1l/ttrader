"""Tests for app.common.cost_meter."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app import database
from app.common import cost_meter
from app.models.db import LLMUsage


def _insert(
    *,
    budget_kind: str,
    cost_usd: float,
    status: str = "ok",
    created_at: datetime | None = None,
) -> None:
    with database.SessionLocal() as db:
        row = LLMUsage(
            task="t",
            caller="c",
            model="openai/gpt-4.1-mini",
            budget_kind=budget_kind,
            cost_usd=cost_usd,
            status=status,
        )
        if created_at is not None:
            row.created_at = created_at
        db.add(row)
        db.commit()


def test_today_spend_sums_only_ok_rows() -> None:
    _insert(budget_kind="brief", cost_usd=0.25)
    _insert(budget_kind="brief", cost_usd=0.10)
    _insert(budget_kind="brief", cost_usd=99.0, status="error")  # excluded
    _insert(budget_kind="sentiment", cost_usd=0.50)  # different kind
    cost_meter.clear_cache()

    assert round(cost_meter.today_spend_usd("brief"), 4) == 0.35
    assert round(cost_meter.today_spend_usd("sentiment"), 4) == 0.50


def test_today_spend_excludes_past_days() -> None:
    yesterday = datetime.now(timezone.utc) - timedelta(days=1)
    _insert(budget_kind="brief", cost_usd=5.0, created_at=yesterday)
    _insert(budget_kind="brief", cost_usd=0.10)
    cost_meter.clear_cache()

    assert round(cost_meter.today_spend_usd("brief"), 4) == 0.10


def test_would_exceed_budget() -> None:
    # brief cap is 2.00 (fixture), sentiment cap is 1.00
    _insert(budget_kind="brief", cost_usd=1.95)
    cost_meter.clear_cache()

    assert cost_meter.would_exceed_budget("brief", 0.10) is True
    assert cost_meter.would_exceed_budget("brief", 0.04) is False
    # sentiment untouched
    assert cost_meter.would_exceed_budget("sentiment", 0.50) is False
