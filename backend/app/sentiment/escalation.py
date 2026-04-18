"""Selective LLM escalation on top of BERT verdicts.

Phase 4 policy:
  - Ambiguous BERT verdict (|polarity| < 0.25 AND confidence < 0.65), OR
  - High-signal Reddit post (raw_json.score > threshold), OR
  - Sensitive topic (earnings / fda / macro)
→ call `llm.complete` with `classify_post.v1`, parse strict JSON, and use the
LLM verdict as the final one. On ANY failure (parse error, budget exceeded,
provider fault) we silently fall back to the BERT verdict.

Budget is split: this path uses `budget_kind="sentiment"`. When exhausted, the
predicate returns False so we never even call the LLM.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from app.common import cost_meter
from app.common.logging import get_logger
from app.config import get_settings
from app.llm import complete
from app.llm.errors import BudgetExceededError, LLMProviderError, NoLLMProviderConfigured
from app.llm.prompts import render
from app.models.schemas import SentimentLabel, SentimentScore
from app.sentiment.topics import SENSITIVE_TOPICS

log = get_logger("sentiment.escalation")

# Conservative cost ceiling per classify call — used for the pre-call budget check
_ESTIMATED_COST_USD = 0.002


@dataclass
class EscalationOutcome:
    escalated: bool
    budget_blocked: bool
    parse_failed: bool
    provider_failed: bool
    score: SentimentScore | None  # None if escalation didn't run or failed


def _is_ambiguous(base: SentimentScore) -> bool:
    return abs(base.polarity) < 0.25 and base.confidence < 0.65


def _is_high_signal(raw_json: dict[str, Any] | None, threshold: int) -> bool:
    if not raw_json:
        return False
    try:
        score = int(raw_json.get("score", 0) or 0)
    except (TypeError, ValueError):
        return False
    return score > threshold


def should_escalate(
    base: SentimentScore,
    raw_json: dict[str, Any] | None,
    topic: str,
) -> bool:
    """Pure policy check. Does NOT consider budget — callers do that separately
    so we can report budget_blocked distinctly from should-not-have-escalated.
    """
    return (
        _is_ambiguous(base)
        or _is_high_signal(raw_json, get_settings().reddit_high_signal_score_threshold)
        or topic in SENSITIVE_TOPICS
    )


async def escalate(text: str, ticker: str, *, caller: str = "sentiment.pipeline") -> EscalationOutcome:
    """Attempt an LLM-based re-classification. Safe: never raises.

    Returns an EscalationOutcome whose `.score` is the LLM verdict on success
    or None on any failure; callers use `budget_blocked`/`parse_failed`/
    `provider_failed` for telemetry.
    """
    # Pre-call budget check
    if cost_meter.would_exceed_budget("sentiment", _ESTIMATED_COST_USD):
        return EscalationOutcome(
            escalated=False,
            budget_blocked=True,
            parse_failed=False,
            provider_failed=False,
            score=None,
        )

    model = get_settings().llm_triage_model
    messages = render("classify_post.v1", text=text, ticker=ticker)

    try:
        response = await complete(
            messages,
            task="classify_post",
            caller=caller,
            model=model,
            budget_kind="sentiment",
            estimated_cost_usd=_ESTIMATED_COST_USD,
            max_tokens=200,
            temperature=0.0,
            use_disk_cache=False,
        )
    except BudgetExceededError:
        return EscalationOutcome(False, True, False, False, None)
    except (LLMProviderError, NoLLMProviderConfigured) as exc:
        log.debug("escalation.provider_error", error=type(exc).__name__, ticker=ticker)
        return EscalationOutcome(False, False, False, True, None)
    except Exception as exc:  # ANY other fault (DB lock, network, JSON) → fallback
        log.warning(
            "escalation.unexpected_error",
            error=type(exc).__name__,
            message=str(exc)[:200],
            ticker=ticker,
        )
        return EscalationOutcome(False, False, False, True, None)

    parsed = _parse_llm_output(response.text)
    if parsed is None:
        log.debug("escalation.parse_failed", ticker=ticker, preview=response.text[:120])
        return EscalationOutcome(False, False, True, False, None)

    score = SentimentScore(
        label=parsed["label"],
        polarity=max(-1.0, min(1.0, parsed["polarity"])),
        confidence=max(0.0, min(1.0, parsed["confidence"])),
        model=response.model,
        # LLM doesn't return a distribution — downstream pipeline sets
        # probabilities_json to None for escalated rows.
        probabilities={"positive": 0.0, "neutral": 0.0, "negative": 0.0},
        source_kind="social",  # Phase 4 is Reddit-only
    )
    log.debug(
        "escalation.ok",
        ticker=ticker,
        base_label=None,
        llm_label=score.label,
        llm_polarity=round(score.polarity, 3),
        llm_confidence=round(score.confidence, 3),
        cost_usd=round(response.cost_usd, 6),
    )
    return EscalationOutcome(
        escalated=True,
        budget_blocked=False,
        parse_failed=False,
        provider_failed=False,
        score=score,
    )


_VALID_LABELS: frozenset[str] = frozenset({"positive", "neutral", "negative"})


def _parse_llm_output(raw: str) -> dict[str, Any] | None:
    """Strict JSON parse with type + range validation. Returns None on any issue."""
    if not raw:
        return None
    # Strip common code-fence prefixes LLMs sometimes add despite instructions.
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        # Drop a leading "json\n" language tag if present
        if text.lower().startswith("json\n"):
            text = text[5:]
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None

    label = payload.get("label")
    if label not in _VALID_LABELS:
        return None
    try:
        polarity = float(payload.get("polarity"))
        confidence = float(payload.get("confidence"))
    except (TypeError, ValueError):
        return None
    if not (-1.0 <= polarity <= 1.0) or not (0.0 <= confidence <= 1.0):
        return None

    return {
        "label": label,
        "polarity": polarity,
        "confidence": confidence,
    }
