"""Topic classifier — regex matching + precedence order."""
from __future__ import annotations

from app.sentiment.topics import SENSITIVE_TOPICS, classify_topic


def test_earnings_phrase() -> None:
    t, kw = classify_topic("AAPL Q3 2026 earnings beat estimates")
    assert t == "earnings"
    assert any("earnings" in k.lower() for k in kw)


def test_fda_phrase() -> None:
    t, kw = classify_topic("FDA approves Phase 3 trial for Moderna")
    assert t == "fda"
    assert any(k == "FDA" for k in kw) or any("Phase 3" in k for k in kw)


def test_macro_powell_mention() -> None:
    t, kw = classify_topic("Powell hints at a rate cut in December FOMC")
    assert t == "macro"


def test_rumor_phrase() -> None:
    t, kw = classify_topic("Rumor: buyout talks between TSLA and AAPL heating up")
    assert t == "rumor"


def test_other_for_vanilla_post() -> None:
    t, kw = classify_topic("Just watching my portfolio today, nothing notable")
    assert t == "other"
    assert kw == []


def test_empty_text() -> None:
    assert classify_topic("") == ("other", [])


def test_precedence_earnings_wins_over_macro() -> None:
    # Both earnings and inflation mentioned; earnings is first in priority
    t, _ = classify_topic("Earnings report today, also discussing inflation")
    assert t == "earnings"


def test_sensitive_topics_set() -> None:
    assert SENSITIVE_TOPICS == frozenset({"earnings", "fda", "macro"})
