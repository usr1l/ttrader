"""VADER polarity — a lightweight rule-based sentiment score.

Standalone helper used by Phase 4's pipeline as a pre-filter. NOT embedded in
the scorer itself (keeps scoring deterministic and testable without VADER's
text-length heuristics interfering).
"""
from __future__ import annotations

from functools import lru_cache

from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer


@lru_cache(maxsize=1)
def _analyzer() -> SentimentIntensityAnalyzer:
    return SentimentIntensityAnalyzer()


def vader_polarity(text: str) -> float:
    """Return VADER `compound` score in [-1, 1]. Empty text returns 0.0."""
    if not text or not text.strip():
        return 0.0
    return float(_analyzer().polarity_scores(text)["compound"])


def vader_scores(text: str) -> dict[str, float]:
    """Return the full VADER score dict (compound + pos/neu/neg)."""
    if not text or not text.strip():
        return {"neg": 0.0, "neu": 1.0, "pos": 0.0, "compound": 0.0}
    return {k: float(v) for k, v in _analyzer().polarity_scores(text).items()}
