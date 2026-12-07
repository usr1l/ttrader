"""Sentiment scoring pipeline.

Selects raw mentions that don't yet have a `MentionScore`, runs each through
local BERT, optionally escalates to the LLM per policy, and persists a
`MentionScore` row with both base (BERT) and final verdicts preserved.

Idempotent: the UNIQUE(mention_id) constraint + LEFT JOIN selection makes
repeat runs score zero additional rows.
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session

from app.common.logging import get_logger
from app.config import get_settings
from app.models.db import MentionScore, RawMention
from app.models.schemas import SentimentScore
from app.sentiment.escalation import escalate, should_escalate
from app.sentiment.factory import get_sentiment_scorer
from app.sentiment.scorer import SentimentScorer
from app.sentiment.topics import classify_topic

log = get_logger("sentiment.pipeline")

SourceKind = Literal["social", "news"]


@dataclass
class PipelineRunResult:
    scored: int = 0
    escalated: int = 0
    budget_blocked: int = 0
    errors: int = 0
    fetched: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "scored": self.scored,
            "escalated": self.escalated,
            "budget_blocked": self.budget_blocked,
            "errors": self.errors,
            "fetched": self.fetched,
        }


def _source_kind_for(source: str) -> SourceKind:
    # Phase 4 only has "reddit" scrapers → social. News sources map to "news" later.
    if source == "reddit":
        return "social"
    return "news"


async def _score_in_worker(
    scorer: SentimentScorer, text: str, source_kind: SourceKind
) -> SentimentScore:
    """Score off the event loop without reusing the process-wide executor."""
    loop = asyncio.get_running_loop()
    with ThreadPoolExecutor(max_workers=1) as executor:
        return await loop.run_in_executor(executor, scorer.score, text, source_kind)


async def score_new_mentions(
    db: Session,
    *,
    batch_size: int | None = None,
    scorer: SentimentScorer | None = None,
    allow_escalation: bool = True,
) -> PipelineRunResult:
    """Score every raw mention that doesn't yet have a `MentionScore`.

    Args:
        db: open SQLAlchemy session.
        batch_size: max mentions to process this call. Defaults to the
            setting-backed limit so one cron tick stays bounded.
        scorer: injectable for tests. Production callers pass None.
        allow_escalation: set False to force BERT-only (tests + dev).
    """
    settings = get_settings()
    limit = batch_size or settings.sentiment_pipeline_batch_size

    # LEFT JOIN: pick up mentions that have no score yet.
    unscored: list[RawMention] = (
        db.query(RawMention)
        .outerjoin(MentionScore, MentionScore.mention_id == RawMention.id)
        .filter(MentionScore.id.is_(None))
        .order_by(RawMention.id.asc())
        .limit(limit)
        .all()
    )

    result = PipelineRunResult(fetched=len(unscored))
    if not unscored:
        return result

    scorer = scorer or get_sentiment_scorer()

    for mention in unscored:
        try:
            source_kind = _source_kind_for(mention.source)
            text = mention.text or mention.title or ""

            # 1. BERT base verdict (sync) — run in a worker to keep the event loop free.
            base = await _score_in_worker(scorer, text, source_kind)

            # 2. Topic classification (cheap regex)
            topic, keywords = classify_topic(text)

            # 3. Optional LLM escalation
            escalated_score: SentimentScore | None = None
            was_budget_blocked = False
            if allow_escalation and should_escalate(base, mention.raw_json, topic):
                outcome = await escalate(text, mention.ticker, caller="sentiment.pipeline")
                if outcome.budget_blocked:
                    was_budget_blocked = True
                if outcome.escalated and outcome.score is not None:
                    escalated_score = outcome.score

            # 4. Persist one MentionScore row (base always; final == base unless escalated)
            final = escalated_score or base
            db.add(
                MentionScore(
                    mention_id=mention.id,
                    ticker=mention.ticker,
                    source_kind=source_kind,
                    label=final.label,
                    polarity=final.polarity,
                    confidence=final.confidence,
                    model=final.model,
                    probabilities_json=(
                        None if escalated_score is not None else dict(base.probabilities)
                    ),
                    base_label=base.label,
                    base_polarity=base.polarity,
                    base_confidence=base.confidence,
                    base_model=base.model,
                    base_probabilities_json=dict(base.probabilities),
                    escalated=escalated_score is not None,
                    topic=topic,
                    keywords_json={"matches": keywords},
                )
            )
            db.flush()

            result.scored += 1
            if escalated_score is not None:
                result.escalated += 1
            if was_budget_blocked:
                result.budget_blocked += 1
        except Exception as exc:  # one bad mention must not kill the batch
            db.rollback()
            result.errors += 1
            log.warning(
                "pipeline.mention.error",
                mention_id=mention.id,
                ticker=mention.ticker,
                error=type(exc).__name__,
                message=str(exc)[:1200],
            )

    db.commit()
    log.info(
        "pipeline.batch.done",
        fetched=result.fetched,
        scored=result.scored,
        escalated=result.escalated,
        budget_blocked=result.budget_blocked,
        errors=result.errors,
    )
    return result
