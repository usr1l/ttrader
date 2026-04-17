"""Escalation predicate + LLM-output parser."""
from __future__ import annotations

import pytest

from app import database
from app.common import cost_meter
from app.models.db import LLMUsage
from app.models.schemas import SentimentScore
from app.sentiment.escalation import (
    _parse_llm_output,
    escalate,
    should_escalate,
)


def _score(*, polarity: float, confidence: float, label: str = "neutral") -> SentimentScore:
    return SentimentScore(
        label=label,  # type: ignore[arg-type]
        polarity=polarity,
        confidence=confidence,
        model="bert-test",
        probabilities={"positive": 0.33, "neutral": 0.34, "negative": 0.33},
        source_kind="social",
    )


# ---------- should_escalate ----------


def test_ambiguous_triggers_escalation() -> None:
    assert should_escalate(_score(polarity=0.1, confidence=0.55), None, "other") is True


def test_clear_verdict_does_not_trigger() -> None:
    assert should_escalate(_score(polarity=0.8, confidence=0.9, label="positive"), None, "other") is False


def test_high_signal_reddit_score_triggers() -> None:
    clear = _score(polarity=0.8, confidence=0.9, label="positive")
    assert should_escalate(clear, {"score": 100}, "other") is True


def test_sensitive_topic_triggers() -> None:
    clear = _score(polarity=0.8, confidence=0.9, label="positive")
    assert should_escalate(clear, None, "earnings") is True
    assert should_escalate(clear, None, "fda") is True
    assert should_escalate(clear, None, "macro") is True


def test_low_signal_and_non_sensitive_topic_does_not_trigger() -> None:
    clear = _score(polarity=0.8, confidence=0.9, label="positive")
    assert should_escalate(clear, {"score": 5}, "rumor") is False


# ---------- _parse_llm_output ----------


def test_parse_valid_json() -> None:
    parsed = _parse_llm_output(
        '{"label":"positive","polarity":0.7,"confidence":0.9,"topic":"earnings"}'
    )
    assert parsed == {"label": "positive", "polarity": 0.7, "confidence": 0.9}


def test_parse_code_fenced_json() -> None:
    parsed = _parse_llm_output(
        '```json\n{"label":"negative","polarity":-0.5,"confidence":0.7}\n```'
    )
    assert parsed is not None
    assert parsed["label"] == "negative"


def test_parse_invalid_label_returns_none() -> None:
    assert _parse_llm_output('{"label":"maybe","polarity":0.7,"confidence":0.9}') is None


def test_parse_out_of_range_polarity_returns_none() -> None:
    assert _parse_llm_output('{"label":"positive","polarity":1.5,"confidence":0.9}') is None


def test_parse_malformed_json_returns_none() -> None:
    assert _parse_llm_output("definitely not json at all") is None


def test_parse_empty_returns_none() -> None:
    assert _parse_llm_output("") is None


# ---------- escalate() — budget blocked path ----------


@pytest.mark.asyncio
async def test_escalate_blocked_by_budget() -> None:
    # Set the sentiment budget near-zero via cost_meter state
    cost_meter.record_usage(
        task="t",
        caller="c",
        model="anything",
        budget_kind="sentiment",
        cost_usd=0.9999,
        status="ok",
    )
    cost_meter.clear_cache()

    outcome = await escalate("sample text", "AAPL")
    assert outcome.escalated is False
    assert outcome.budget_blocked is True
    assert outcome.score is None
