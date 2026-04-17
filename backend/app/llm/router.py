"""Agent-agnostic LLM facade.

One function, `complete(...)`, that every caller in the app uses. Handles:
- Model routing (default / fallback via env)
- Anthropic ephemeral prompt caching
- On-disk response cache (by prompt hash)
- Split daily budget enforcement (sentiment vs. brief)
- Provider fallback on transient errors
- `llm_usage` accounting for every call

Streaming variant: `complete_stream(...)` returns an async iterator of
`LLMStreamEvent`.
"""
from __future__ import annotations

import os
import time
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Literal

import litellm

from app.common import cost_meter
from app.common.logging import get_logger
from app.config import get_settings
from app.llm import cache as llm_cache
from app.llm.errors import (
    BudgetExceededError,
    LLMProviderError,
    NoLLMProviderConfigured,
)

log = get_logger("llm.router")

BudgetKind = Literal["sentiment", "brief"]

# ------------------------ Return types ------------------------


@dataclass
class LLMResponse:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cached_input_tokens: int
    cost_usd: float
    latency_ms: int
    cache_hit: bool = False


@dataclass
class LLMStreamEvent:
    kind: Literal["chunk", "done", "error"]
    text: str | None = None
    usage: LLMResponse | None = None
    error: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


# ------------------------ LiteLLM init ------------------------

_LITELLM_INITIALIZED = False


def _init_litellm() -> None:
    """Copy settings provider keys into the env and set LiteLLM flags once."""
    global _LITELLM_INITIALIZED
    if _LITELLM_INITIALIZED:
        return
    s = get_settings()
    env_map = {
        "OPENAI_API_KEY": s.openai_api_key,
        "ANTHROPIC_API_KEY": s.anthropic_api_key,
        "GEMINI_API_KEY": s.gemini_api_key,
        "GROQ_API_KEY": s.groq_api_key,
        "OPENROUTER_API_KEY": s.openrouter_api_key,
    }
    for k, v in env_map.items():
        if v:
            os.environ.setdefault(k, v)
    if s.ollama_base_url:
        os.environ.setdefault("OLLAMA_API_BASE", s.ollama_base_url)

    # Some providers reject params LiteLLM forwards; drop them silently.
    litellm.drop_params = True
    # Keep noise down — structured logs handle observability.
    litellm.suppress_debug_info = True
    _LITELLM_INITIALIZED = True


def _any_provider_configured() -> bool:
    s = get_settings()
    return any(
        [
            s.openai_api_key,
            s.anthropic_api_key,
            s.gemini_api_key,
            s.groq_api_key,
            s.openrouter_api_key,
            s.ollama_base_url,
        ]
    )


def _resolve_model(model: str | None) -> str:
    return model or get_settings().llm_default_model


def _is_anthropic(model: str) -> bool:
    return model.startswith("anthropic/") or model.startswith("claude")


def _apply_prompt_cache(messages: list[dict[str, Any]], model: str) -> list[dict[str, Any]]:
    """Decorate the system message with Anthropic ephemeral cache markers.

    No-op for non-Anthropic models. Mutates a deep copy to keep the caller's
    messages list clean.
    """
    if not _is_anthropic(model):
        return messages
    out = deepcopy(messages)
    for msg in out:
        if msg.get("role") == "system":
            content = msg.get("content")
            if isinstance(content, str):
                msg["content"] = [
                    {
                        "type": "text",
                        "text": content,
                        "cache_control": {"type": "ephemeral"},
                    }
                ]
            elif isinstance(content, list) and content:
                # assume list-of-content-blocks; mark the first block
                first = content[0]
                if isinstance(first, dict):
                    first["cache_control"] = {"type": "ephemeral"}
            break
    return out


def _compute_cost_usd(model: str, usage: dict[str, Any]) -> float:
    try:
        return float(
            litellm.completion_cost(
                model=model,
                prompt_tokens=usage.get("prompt_tokens", 0),
                completion_tokens=usage.get("completion_tokens", 0),
            )
            or 0.0
        )
    except Exception:
        return 0.0


def _extract_usage(response: Any) -> dict[str, int]:
    """Pull prompt/completion/cached token counts out of a LiteLLM response."""
    u = getattr(response, "usage", None) or {}
    if not isinstance(u, dict):
        u = u.model_dump() if hasattr(u, "model_dump") else dict(u or {})
    prompt = int(u.get("prompt_tokens", 0) or 0)
    completion = int(u.get("completion_tokens", 0) or 0)
    # Anthropic reports cached tokens under different keys depending on SDK version
    details = u.get("prompt_tokens_details", {}) or {}
    if not isinstance(details, dict):
        details = details.model_dump() if hasattr(details, "model_dump") else {}
    cached = int(
        u.get("cache_read_input_tokens", 0)
        or u.get("cached_tokens", 0)
        or details.get("cached_tokens", 0)
        or 0
    )
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "cached_input_tokens": cached,
    }


# ------------------------ Main entry ------------------------


async def complete(
    messages: list[dict[str, Any]],
    *,
    task: str,
    caller: str,
    model: str | None = None,
    max_tokens: int = 512,
    temperature: float = 0.2,
    enable_prompt_cache: bool = False,
    budget_kind: BudgetKind = "brief",
    estimated_cost_usd: float = 0.01,
    use_disk_cache: bool = True,
    disk_cache_ttl_seconds: int | None = None,
) -> LLMResponse:
    """Non-streaming LLM call. Returns on success or raises."""
    if not _any_provider_configured():
        raise NoLLMProviderConfigured(
            "no LLM provider keys configured; set OPENAI_API_KEY or another provider"
        )
    _init_litellm()
    resolved = _resolve_model(model)

    # Disk cache check
    cache_key = llm_cache.make_key(resolved, messages, max_tokens, temperature)
    if use_disk_cache:
        cached = llm_cache.get(cache_key)
        if cached is not None:
            hit = LLMResponse(
                text=cached.text,
                model=cached.model,
                prompt_tokens=cached.prompt_tokens,
                completion_tokens=cached.completion_tokens,
                total_tokens=cached.total_tokens,
                cached_input_tokens=cached.cached_input_tokens,
                cost_usd=0.0,
                latency_ms=0,
                cache_hit=True,
            )
            cost_meter.record_usage(
                task=task,
                caller=caller,
                model=resolved,
                budget_kind=budget_kind,
                prompt_tokens=hit.prompt_tokens,
                completion_tokens=hit.completion_tokens,
                cached_input_tokens=hit.cached_input_tokens,
                cost_usd=0.0,
                latency_ms=0,
                cache_hit=True,
                status="ok",
            )
            log.info("llm.cache_hit", task=task, caller=caller, model=resolved)
            return hit

    # Budget check
    if cost_meter.would_exceed_budget(budget_kind, estimated_cost_usd):
        spent = cost_meter.today_spend_usd(budget_kind)
        s = get_settings()
        limit = (
            s.llm_sentiment_budget_daily_usd
            if budget_kind == "sentiment"
            else s.llm_brief_budget_daily_usd
        )
        cost_meter.record_usage(
            task=task,
            caller=caller,
            model=resolved,
            budget_kind=budget_kind,
            cost_usd=0.0,
            status="budget_exceeded",
            error_type="BudgetExceededError",
        )
        raise BudgetExceededError(
            kind=budget_kind,
            spent_usd=spent,
            limit_usd=limit,
            incremental_usd=estimated_cost_usd,
        )

    # Build per-provider message list (applies Anthropic prompt cache markers)
    payload = (
        _apply_prompt_cache(messages, resolved) if enable_prompt_cache else messages
    )

    # First attempt: configured model. On transient failure, try the fallback once.
    fallback_model = get_settings().llm_fallback_model
    tried_fallback = False
    attempt_model = resolved

    for attempt in (1, 2):
        start = time.perf_counter()
        try:
            response = await litellm.acompletion(
                model=attempt_model,
                messages=payload,
                max_tokens=max_tokens,
                temperature=temperature,
            )
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start) * 1000)
            err_name = type(exc).__name__
            cost_meter.record_usage(
                task=task,
                caller=caller,
                model=attempt_model,
                budget_kind=budget_kind,
                cost_usd=0.0,
                latency_ms=latency_ms,
                status="error",
                error_type=err_name,
            )
            log.warning(
                "llm.error", task=task, caller=caller, model=attempt_model, error=err_name
            )
            if attempt == 1 and fallback_model and fallback_model != attempt_model:
                tried_fallback = True
                attempt_model = fallback_model
                # Re-apply cache markers for the new model
                payload = (
                    _apply_prompt_cache(messages, attempt_model)
                    if enable_prompt_cache
                    else messages
                )
                continue
            raise LLMProviderError(
                f"{err_name}: {exc}", model=attempt_model, wrapped=exc
            ) from exc

        # Success
        latency_ms = int((time.perf_counter() - start) * 1000)
        usage = _extract_usage(response)
        text = ""
        try:
            text = response.choices[0].message.content or ""
        except (AttributeError, IndexError):
            pass
        cost_usd = _compute_cost_usd(attempt_model, usage)

        result = LLMResponse(
            text=text,
            model=attempt_model,
            prompt_tokens=usage["prompt_tokens"],
            completion_tokens=usage["completion_tokens"],
            total_tokens=usage["prompt_tokens"] + usage["completion_tokens"],
            cached_input_tokens=usage["cached_input_tokens"],
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            cache_hit=False,
        )

        cost_meter.record_usage(
            task=task,
            caller=caller,
            model=attempt_model,
            budget_kind=budget_kind,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cached_input_tokens=result.cached_input_tokens,
            cost_usd=result.cost_usd,
            latency_ms=result.latency_ms,
            cache_hit=False,
            status="ok",
        )
        log.info(
            "llm.ok",
            task=task,
            caller=caller,
            model=attempt_model,
            fell_back=tried_fallback,
            tokens=result.total_tokens,
            cached=result.cached_input_tokens,
            cost_usd=round(result.cost_usd, 6),
            latency_ms=result.latency_ms,
        )

        if use_disk_cache:
            result_cache_key = llm_cache.make_key(
                attempt_model, messages, max_tokens, temperature
            )
            llm_cache.put(result_cache_key, result, ttl_seconds=disk_cache_ttl_seconds)

        return result

    # Unreachable — loop always returns or raises
    raise LLMProviderError("unreachable", model=attempt_model)


async def complete_stream(
    messages: list[dict[str, Any]],
    *,
    task: str,
    caller: str,
    model: str | None = None,
    max_tokens: int = 1024,
    temperature: float = 0.2,
    enable_prompt_cache: bool = False,
    budget_kind: BudgetKind = "brief",
    estimated_cost_usd: float = 0.02,
) -> AsyncIterator[LLMStreamEvent]:
    """Streaming LLM call. Yields chunk events, then a final done event.

    If an error happens after the first chunk, yields an error event and
    records a failure row; caller should treat the stream as terminated.
    """
    if not _any_provider_configured():
        raise NoLLMProviderConfigured(
            "no LLM provider keys configured; set OPENAI_API_KEY or another provider"
        )
    _init_litellm()
    resolved = _resolve_model(model)

    if cost_meter.would_exceed_budget(budget_kind, estimated_cost_usd):
        spent = cost_meter.today_spend_usd(budget_kind)
        s = get_settings()
        limit = (
            s.llm_sentiment_budget_daily_usd
            if budget_kind == "sentiment"
            else s.llm_brief_budget_daily_usd
        )
        cost_meter.record_usage(
            task=task,
            caller=caller,
            model=resolved,
            budget_kind=budget_kind,
            cost_usd=0.0,
            status="budget_exceeded",
            error_type="BudgetExceededError",
        )
        raise BudgetExceededError(
            kind=budget_kind,
            spent_usd=spent,
            limit_usd=limit,
            incremental_usd=estimated_cost_usd,
        )

    payload = (
        _apply_prompt_cache(messages, resolved) if enable_prompt_cache else messages
    )

    async def _gen() -> AsyncIterator[LLMStreamEvent]:
        start = time.perf_counter()
        buffer_parts: list[str] = []
        final_usage: dict[str, Any] = {}
        try:
            stream = await litellm.acompletion(
                model=resolved,
                messages=payload,
                max_tokens=max_tokens,
                temperature=temperature,
                stream=True,
                stream_options={"include_usage": True},
            )
            # Announce the chosen model before the first token
            yield LLMStreamEvent(kind="chunk", text=None, meta={"model": resolved})

            async for chunk in stream:
                try:
                    delta = chunk.choices[0].delta  # type: ignore[index]
                    text = getattr(delta, "content", None)
                except (AttributeError, IndexError):
                    text = None
                # Usage sometimes ships on a terminal empty-delta chunk
                u = getattr(chunk, "usage", None)
                if u is not None:
                    if hasattr(u, "model_dump"):
                        final_usage = u.model_dump()
                    elif isinstance(u, dict):
                        final_usage = dict(u)
                if text:
                    buffer_parts.append(text)
                    yield LLMStreamEvent(kind="chunk", text=text)
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start) * 1000)
            err_name = type(exc).__name__
            cost_meter.record_usage(
                task=task,
                caller=caller,
                model=resolved,
                budget_kind=budget_kind,
                cost_usd=0.0,
                latency_ms=latency_ms,
                status="error",
                error_type=err_name,
            )
            yield LLMStreamEvent(kind="error", error=f"{err_name}: {exc}")
            return

        latency_ms = int((time.perf_counter() - start) * 1000)
        usage = {
            "prompt_tokens": int(final_usage.get("prompt_tokens", 0) or 0),
            "completion_tokens": int(final_usage.get("completion_tokens", 0) or 0),
        }
        cached_input = int(
            final_usage.get("cache_read_input_tokens", 0)
            or final_usage.get("cached_tokens", 0)
            or 0
        )
        cost_usd = _compute_cost_usd(resolved, usage)
        final_text = "".join(buffer_parts)
        result = LLMResponse(
            text=final_text,
            model=resolved,
            prompt_tokens=usage["prompt_tokens"],
            completion_tokens=usage["completion_tokens"],
            total_tokens=usage["prompt_tokens"] + usage["completion_tokens"],
            cached_input_tokens=cached_input,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            cache_hit=False,
        )
        cost_meter.record_usage(
            task=task,
            caller=caller,
            model=resolved,
            budget_kind=budget_kind,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cached_input_tokens=result.cached_input_tokens,
            cost_usd=result.cost_usd,
            latency_ms=result.latency_ms,
            cache_hit=False,
            status="ok",
        )
        log.info(
            "llm.stream.ok",
            task=task,
            caller=caller,
            model=resolved,
            tokens=result.total_tokens,
            cached=result.cached_input_tokens,
            cost_usd=round(result.cost_usd, 6),
            latency_ms=result.latency_ms,
        )
        yield LLMStreamEvent(kind="done", usage=result)

    return _gen()
