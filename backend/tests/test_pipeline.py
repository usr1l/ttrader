"""Scoring pipeline integration tests (DB + mocked scorer + mocked escalate)."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app import database
from app.models.db import MentionScore, RawMention
from app.models.schemas import SentimentScore
from app.sentiment import pipeline as pipeline_module
from app.sentiment.pipeline import score_new_mentions


class _FakeScorer:
    def __init__(self, base: SentimentScore):
        self._base = base
        self.calls: list[tuple[str, str]] = []

    def score(self, text: str, source_kind: str) -> SentimentScore:
        self.calls.append((text[:40], source_kind))
        return self._base


def _insert_raw(
    source: str = "reddit",
    ext_id: str = "p1",
    ticker: str = "NVDA",
    text: str = "Plain post about $NVDA",
    title: str = "$NVDA",
    raw_json: dict | None = None,
) -> int:
    with database.SessionLocal() as db:
        row = RawMention(
            source=source,
            external_id=ext_id,
            ticker=ticker,
            author="alice",
            title=title,
            text=text,
            url=f"https://reddit.com/{ext_id}",
            created_at=datetime(2026, 4, 17, 12, 0, 0),
            raw_json=raw_json or {"id": ext_id, "score": 1},
        )
        db.add(row)
        db.commit()
        return row.id


def _base_score(polarity: float = 0.8, label: str = "positive", confidence: float = 0.9) -> SentimentScore:
    return SentimentScore(
        label=label,  # type: ignore[arg-type]
        polarity=polarity,
        confidence=confidence,
        model="cardiffnlp/twitter-roberta-base-sentiment-latest",
        probabilities={"positive": 0.9, "neutral": 0.05, "negative": 0.05},
        source_kind="social",
    )


# ---------- tests ----------


@pytest.mark.asyncio
async def test_scores_unscored_mentions_and_records_base_fields() -> None:
    mention_id = _insert_raw(text="Clear positive post about NVDA")
    scorer = _FakeScorer(_base_score())

    with database.SessionLocal() as db:
        result = await score_new_mentions(db, scorer=scorer, allow_escalation=False)

    assert result.fetched == 1
    assert result.scored == 1
    assert result.escalated == 0

    with database.SessionLocal() as db:
        row = db.query(MentionScore).one()
    assert row.mention_id == mention_id
    assert row.label == "positive"
    assert row.base_label == "positive"
    assert row.base_polarity == pytest.approx(0.8)
    assert row.probabilities_json == {"positive": 0.9, "neutral": 0.05, "negative": 0.05}
    assert row.base_probabilities_json == {"positive": 0.9, "neutral": 0.05, "negative": 0.05}
    assert row.escalated is False
    assert row.topic == "other"
    assert row.source_kind == "social"


@pytest.mark.asyncio
async def test_rerun_is_idempotent() -> None:
    _insert_raw(ext_id="p1", text="Post p1")
    _insert_raw(ext_id="p2", text="Post p2")
    scorer = _FakeScorer(_base_score())

    with database.SessionLocal() as db:
        first = await score_new_mentions(db, scorer=scorer, allow_escalation=False)
    with database.SessionLocal() as db:
        second = await score_new_mentions(db, scorer=scorer, allow_escalation=False)

    assert first.scored == 2
    assert second.scored == 0
    assert second.fetched == 0

    with database.SessionLocal() as db:
        assert db.query(MentionScore).count() == 2


@pytest.mark.asyncio
async def test_escalation_overrides_final_verdict(monkeypatch) -> None:
    # Ambiguous base score → triggers escalation
    _insert_raw(text="Maybe good, maybe bad, hard to tell")
    scorer = _FakeScorer(
        _base_score(polarity=0.1, label="neutral", confidence=0.55)
    )

    # Stub out escalate() to return a definitive LLM verdict
    from app.sentiment import escalation as esc_module

    llm_verdict = SentimentScore(
        label="negative",
        polarity=-0.7,
        confidence=0.85,
        model="openai/gpt-4.1-mini",
        probabilities={"positive": 0.0, "neutral": 0.0, "negative": 0.0},
        source_kind="social",
    )

    async def _fake_escalate(text, ticker, *, caller="sentiment.pipeline"):
        return esc_module.EscalationOutcome(
            escalated=True,
            budget_blocked=False,
            parse_failed=False,
            provider_failed=False,
            score=llm_verdict,
        )

    monkeypatch.setattr(pipeline_module, "escalate", _fake_escalate)

    with database.SessionLocal() as db:
        result = await score_new_mentions(db, scorer=scorer, allow_escalation=True)

    assert result.scored == 1
    assert result.escalated == 1

    with database.SessionLocal() as db:
        row = db.query(MentionScore).one()
    # Final verdict == LLM
    assert row.label == "negative"
    assert row.polarity == pytest.approx(-0.7)
    assert row.model == "openai/gpt-4.1-mini"
    assert row.escalated is True
    # probabilities_json null when escalated (LLM has no distribution)
    assert row.probabilities_json is None
    # Base (BERT) verdict preserved
    assert row.base_label == "neutral"
    assert row.base_polarity == pytest.approx(0.1)
    assert row.base_model.startswith("cardiffnlp/")
    assert row.base_probabilities_json == {"positive": 0.9, "neutral": 0.05, "negative": 0.05}


@pytest.mark.asyncio
async def test_escalation_failure_falls_back_to_bert(monkeypatch) -> None:
    _insert_raw(text="Ambiguous short text")
    scorer = _FakeScorer(_base_score(polarity=0.1, label="neutral", confidence=0.55))
    from app.sentiment import escalation as esc_module

    async def _fake_escalate(text, ticker, *, caller="sentiment.pipeline"):
        return esc_module.EscalationOutcome(
            escalated=False, budget_blocked=False, parse_failed=True,
            provider_failed=False, score=None,
        )

    monkeypatch.setattr(pipeline_module, "escalate", _fake_escalate)

    with database.SessionLocal() as db:
        result = await score_new_mentions(db, scorer=scorer, allow_escalation=True)

    assert result.scored == 1
    assert result.escalated == 0

    with database.SessionLocal() as db:
        row = db.query(MentionScore).one()
    # Final verdict == BERT because LLM parse failed
    assert row.label == "neutral"
    assert row.escalated is False
    assert row.probabilities_json == {"positive": 0.9, "neutral": 0.05, "negative": 0.05}


@pytest.mark.asyncio
async def test_budget_blocked_counts_but_does_not_escalate(monkeypatch) -> None:
    _insert_raw(text="Ambiguous", raw_json={"id": "p1", "score": 1})
    scorer = _FakeScorer(_base_score(polarity=0.1, label="neutral", confidence=0.55))
    from app.sentiment import escalation as esc_module

    async def _fake_escalate(text, ticker, *, caller="sentiment.pipeline"):
        return esc_module.EscalationOutcome(
            escalated=False, budget_blocked=True, parse_failed=False,
            provider_failed=False, score=None,
        )

    monkeypatch.setattr(pipeline_module, "escalate", _fake_escalate)

    with database.SessionLocal() as db:
        result = await score_new_mentions(db, scorer=scorer, allow_escalation=True)

    assert result.scored == 1
    assert result.escalated == 0
    assert result.budget_blocked == 1


@pytest.mark.asyncio
async def test_topic_detection_stored_with_keywords() -> None:
    _insert_raw(text="AAPL Q3 earnings beat estimates, guidance raised sharply")
    scorer = _FakeScorer(_base_score())

    with database.SessionLocal() as db:
        await score_new_mentions(db, scorer=scorer, allow_escalation=False)
        row = db.query(MentionScore).one()

    assert row.topic == "earnings"
    matches = (row.keywords_json or {}).get("matches", [])
    assert any("earnings" in m.lower() for m in matches)
