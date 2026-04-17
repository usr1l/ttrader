"""Smoke tests for VADER polarity helper — baseline signs only.

We don't assert exact scores (VADER lexicon is opinionated on finance slang);
just that the sign is sensible on clearly positive/negative text.
"""
from __future__ import annotations

from app.sentiment.vader import vader_polarity, vader_scores


def test_vader_positive_strong() -> None:
    assert vader_polarity("This is absolutely fantastic news — great quarter!") > 0.5


def test_vader_negative_strong() -> None:
    assert vader_polarity("Terrible disaster, worst crash ever, stocks tanking") < -0.5


def test_vader_empty_is_zero() -> None:
    assert vader_polarity("") == 0.0
    assert vader_polarity("   ") == 0.0


def test_vader_scores_shape() -> None:
    out = vader_scores("good news")
    assert set(out.keys()) == {"pos", "neg", "neu", "compound"}
    for v in out.values():
        assert isinstance(v, float)


def test_vader_scores_empty_returns_neutral() -> None:
    out = vader_scores("")
    assert out["neu"] == 1.0
    assert out["compound"] == 0.0
