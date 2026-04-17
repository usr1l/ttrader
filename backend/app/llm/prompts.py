"""Versioned prompt templates.

Every entry is immutable — new behavior means a new version suffix (`.v2`).
Fields listed in `cacheable_prefix_fields` can be emitted inside an Anthropic
`cache_control={"type": "ephemeral"}` block so repeat calls get the prompt-
cache discount.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PromptTemplate:
    name: str
    system: str
    user_template: str
    cacheable_prefix_fields: tuple[str, ...] = field(default_factory=tuple)
    max_tokens: int = 512
    temperature: float = 0.2

    def render(self, **variables: Any) -> list[dict[str, str]]:
        """Return a messages list ready for `llm.complete()`."""
        return [
            {"role": "system", "content": self.system},
            {"role": "user", "content": self.user_template.format(**variables)},
        ]


PROMPTS: dict[str, PromptTemplate] = {
    "classify_post.v1": PromptTemplate(
        name="classify_post.v1",
        system=(
            "You are a classifier for social-media stock posts. "
            "Given a post and a ticker context, respond with a single JSON object "
            'with keys: "label" (positive|neutral|negative), "polarity" (float in [-1,1]), '
            '"confidence" (float in [0,1]), "topic" (earnings|fda|macro|rumor|other), '
            '"reasoning" (one short sentence). Respond ONLY with JSON.'
        ),
        user_template=(
            "Post:\n---\n{text}\n---\n"
            "Ticker context: {ticker}\n"
        ),
        cacheable_prefix_fields=("system",),
        max_tokens=200,
        temperature=0.0,
    ),
    "brief_ticker.v1": PromptTemplate(
        name="brief_ticker.v1",
        system=(
            "You are a concise trading analyst. Given a ticker digest (quote, history "
            "summary, signals, sentiment rollups, top mentions, unusual options, news), "
            "write a brief with the following markdown sections: "
            "## TL;DR, ## Price action, ## Sentiment, ## Flow, ## News, ## Risks, "
            "## What to watch. Be specific. Cite numbers from the digest. No fluff."
        ),
        user_template=(
            "Digest for {ticker} (as of {as_of}):\n\n```json\n{digest_json}\n```\n"
        ),
        cacheable_prefix_fields=("system", "digest_json"),
        max_tokens=1200,
        temperature=0.3,
    ),
    "brief_global.v1": PromptTemplate(
        name="brief_global.v1",
        system=(
            "You are a market-wide briefing analyst. Given a market digest, write a "
            "brief with markdown sections: ## Market snapshot, ## Top movers, "
            "## Sentiment trends, ## Unusual options, ## News, ## What to watch. "
            "Be specific."
        ),
        user_template=(
            "Market digest (as of {as_of}):\n\n```json\n{digest_json}\n```\n"
        ),
        cacheable_prefix_fields=("system", "digest_json"),
        max_tokens=1200,
        temperature=0.3,
    ),
}


def render(name: str, **variables: Any) -> list[dict[str, str]]:
    if name not in PROMPTS:
        raise KeyError(f"unknown prompt template: {name}")
    return PROMPTS[name].render(**variables)


def get_template(name: str) -> PromptTemplate:
    if name not in PROMPTS:
        raise KeyError(f"unknown prompt template: {name}")
    return PROMPTS[name]
