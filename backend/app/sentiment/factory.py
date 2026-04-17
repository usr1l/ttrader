"""Singleton factory for the sentiment scorer, mirroring `get_data_provider`."""
from __future__ import annotations

from functools import lru_cache

from app.sentiment.scorer import LocalSentimentScorer, SentimentScorer


@lru_cache(maxsize=1)
def get_sentiment_scorer() -> SentimentScorer:
    return LocalSentimentScorer()


def reset_sentiment_scorer() -> None:
    """Test helper — drops the cached instance."""
    get_sentiment_scorer.cache_clear()
