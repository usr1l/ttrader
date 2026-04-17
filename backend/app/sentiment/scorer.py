"""Local sentiment scorer.

Caller-driven model routing by `source_kind`:
  - "social" → Twitter-RoBERTa (default: cardiffnlp/twitter-roberta-base-sentiment-latest)
  - "news"   → FinBERT         (default: ProsusAI/finbert)

Lazy-loads pipelines on first use for each source_kind. Optional `warmup()`
method lets app startup preload both (Phase 2's lifespan wiring uses this only
when SENTIMENT_WARMUP_ENABLED is true).

Output contract: `SentimentScore` with full per-class probabilities preserved.
Polarity is derived from probs (P(positive) - P(negative)) in [-1, 1].
"""
from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from threading import Lock
from typing import Any, Literal

from app.common.logging import get_logger
from app.config import get_settings
from app.models.schemas import SentimentLabel, SentimentScore, SentimentSourceKind

log = get_logger("sentiment.scorer")

SourceKind = Literal["social", "news"]

# Map arbitrary model-emitted labels → our canonical set.
# Twitter-RoBERTa emits LABEL_0/1/2 or negative/neutral/positive depending on
# the config.id2label; normalize both.
_LABEL_ALIASES: dict[str, SentimentLabel] = {
    "LABEL_0": "negative",
    "LABEL_1": "neutral",
    "LABEL_2": "positive",
    "negative": "negative",
    "neutral": "neutral",
    "positive": "positive",
    "NEG": "negative",
    "NEU": "neutral",
    "POS": "positive",
}


def _normalize_label(raw: str) -> SentimentLabel:
    label = _LABEL_ALIASES.get(raw, _LABEL_ALIASES.get(raw.upper(), None))
    if label is None:
        raise ValueError(f"unknown sentiment label from model: {raw!r}")
    return label


def _score_from_pipeline_output(
    probs: list[dict[str, Any]],
    model_id: str,
    source_kind: SentimentSourceKind,
) -> SentimentScore:
    """Convert a transformers pipeline output (with return_all_scores=True) to SentimentScore."""
    normalized: dict[SentimentLabel, float] = {"positive": 0.0, "neutral": 0.0, "negative": 0.0}
    for item in probs:
        label = _normalize_label(str(item["label"]))
        normalized[label] = normalized.get(label, 0.0) + float(item["score"])

    # argmax with deterministic tiebreak order
    order: tuple[SentimentLabel, ...] = ("positive", "negative", "neutral")
    top_label: SentimentLabel = max(order, key=lambda k: normalized[k])
    confidence = normalized[top_label]
    polarity = normalized["positive"] - normalized["negative"]

    return SentimentScore(
        label=top_label,
        polarity=max(-1.0, min(1.0, polarity)),
        confidence=max(0.0, min(1.0, confidence)),
        model=model_id,
        probabilities={k: float(v) for k, v in normalized.items()},
        source_kind=source_kind,
    )


class SentimentScorer(ABC):
    @abstractmethod
    def score(self, text: str, source_kind: SourceKind) -> SentimentScore: ...

    async def score_async(self, text: str, source_kind: SourceKind) -> SentimentScore:
        """Default async wrapper — runs the sync `score` in a thread."""
        return await asyncio.to_thread(self.score, text, source_kind)

    @abstractmethod
    def warmup(self) -> None: ...


class LocalSentimentScorer(SentimentScorer):
    """HuggingFace transformers-based scorer, loaded lazily per source_kind."""

    def __init__(
        self,
        social_model_id: str | None = None,
        news_model_id: str | None = None,
    ) -> None:
        s = get_settings()
        self._social_model_id = social_model_id or s.sentiment_social_model_id
        self._news_model_id = news_model_id or s.sentiment_news_model_id
        self._huggingface_api_token = s.huggingface_api_token
        self._pipelines: dict[SourceKind, Any] = {}
        self._locks: dict[SourceKind, Lock] = {"social": Lock(), "news": Lock()}

    def _model_id(self, source_kind: SourceKind) -> str:
        if source_kind == "social":
            return self._social_model_id
        if source_kind == "news":
            return self._news_model_id
        raise ValueError(f"unknown source_kind: {source_kind!r}")

    def _get_pipeline(self, source_kind: SourceKind) -> Any:
        if source_kind not in self._locks:
            raise ValueError(f"unknown source_kind: {source_kind!r}")
        if source_kind in self._pipelines:
            return self._pipelines[source_kind]
        # Double-checked locking so concurrent callers don't load twice
        with self._locks[source_kind]:
            if source_kind in self._pipelines:
                return self._pipelines[source_kind]
            from transformers import pipeline as hf_pipeline

            model_id = self._model_id(source_kind)
            log.info("sentiment.pipeline.load", source_kind=source_kind, model=model_id)
            pipe = hf_pipeline(
                "sentiment-analysis",
                model=model_id,
                tokenizer=model_id,
                token=self._huggingface_api_token,
                top_k=None,  # return all class scores (replaces deprecated return_all_scores=True)
                device=-1,   # CPU
            )
            self._pipelines[source_kind] = pipe
            log.info("sentiment.pipeline.ready", source_kind=source_kind, model=model_id)
            return pipe

    def score(self, text: str, source_kind: SourceKind) -> SentimentScore:
        if not text or not text.strip():
            # Empty text — return neutral with uniform probs
            return SentimentScore(
                label="neutral",
                polarity=0.0,
                confidence=0.0,
                model=self._model_id(source_kind),
                probabilities={"positive": 0.0, "neutral": 1.0, "negative": 0.0},
                source_kind=source_kind,
            )
        pipe = self._get_pipeline(source_kind)
        # HF pipeline with top_k=None returns a list-of-lists; we feed one input so [0].
        raw = pipe(text, truncation=True, max_length=512)
        first = raw[0] if isinstance(raw, list) else raw
        if isinstance(first, list):
            probs = first
        else:
            probs = [first]
        return _score_from_pipeline_output(
            probs, model_id=self._model_id(source_kind), source_kind=source_kind
        )

    def warmup(self) -> None:
        """Load both pipelines eagerly. Safe to call multiple times."""
        for kind in ("social", "news"):
            try:
                self._get_pipeline(kind)  # type: ignore[arg-type]
            except Exception as exc:  # pragma: no cover — network/IO failure path
                log.warning("sentiment.warmup.failed", source_kind=kind, error=str(exc))
