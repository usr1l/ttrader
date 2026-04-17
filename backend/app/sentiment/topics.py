"""Keyword-based topic classifier.

Phase 4 uses this to decide when to escalate ambiguous BERT verdicts to the
LLM — sensitive topics (earnings, FDA, macro) are worth the extra classify
cost. The classifier also returns matched keywords so `mention_scores.keywords_json`
carries an evidence trail for later review.
"""
from __future__ import annotations

import re
from typing import Literal

Topic = Literal["earnings", "fda", "macro", "rumor", "other"]

# Each pattern group contributes its topic if any of its regexes fire.
# Ordering matters — first match wins (earnings > fda > macro > rumor > other).
_TOPIC_PATTERNS: list[tuple[Topic, list[re.Pattern[str]]]] = [
    (
        "earnings",
        [
            re.compile(r"\bearnings\b", re.I),
            re.compile(r"\bQ[1-4]\s*(?:20)?\d{2}\b"),
            re.compile(r"\beps\b", re.I),
            re.compile(r"\brevenue beat\b", re.I),
            re.compile(r"\bguidance (?:raised|cut|lowered)\b", re.I),
            re.compile(r"\bbeats? estimates?\b", re.I),
            re.compile(r"\bmiss(?:es|ed)? estimates?\b", re.I),
            re.compile(r"\bafter[- ]hours? (?:move|surge|drop)\b", re.I),
        ],
    ),
    (
        "fda",
        [
            re.compile(r"\bFDA\b"),
            re.compile(r"\b(phase|ph)\s?[123]\b", re.I),
            re.compile(r"\bclinical trial\b", re.I),
            re.compile(r"\bapproval\b", re.I),
            re.compile(r"\bPDUFA\b"),
        ],
    ),
    (
        "macro",
        [
            re.compile(r"\bFed(?:eral Reserve)?\b", re.I),
            re.compile(r"\bFOMC\b"),
            re.compile(r"\brate (?:hike|cut|decision|pause)\b", re.I),
            re.compile(r"\b(?:CPI|PPI|PCE|NFP)\b"),
            re.compile(r"\bunemployment\b", re.I),
            re.compile(r"\binflation\b", re.I),
            re.compile(r"\brecession\b", re.I),
            re.compile(r"\bjobs report\b", re.I),
            re.compile(r"\bpowell\b", re.I),
        ],
    ),
    (
        "rumor",
        [
            re.compile(r"\brumou?r\b", re.I),
            re.compile(r"\bleak(?:ed)?\b", re.I),
            re.compile(r"\bbuyout\b", re.I),
            re.compile(r"\btakeover\b", re.I),
            re.compile(r"\bM&A\b"),
            re.compile(r"\bacquisition talks\b", re.I),
        ],
    ),
]


def classify_topic(text: str) -> tuple[Topic, list[str]]:
    """Return (topic, matched_keywords). Unmatched text classifies as `other`."""
    if not text:
        return "other", []
    matches: dict[Topic, list[str]] = {}
    for topic, patterns in _TOPIC_PATTERNS:
        hits: list[str] = []
        for pattern in patterns:
            for m in pattern.finditer(text):
                hits.append(m.group(0))
        if hits:
            matches[topic] = hits
    if not matches:
        return "other", []
    for topic, _ in _TOPIC_PATTERNS:
        if topic in matches:
            return topic, matches[topic]
    return "other", []


SENSITIVE_TOPICS: frozenset[Topic] = frozenset({"earnings", "fda", "macro"})
