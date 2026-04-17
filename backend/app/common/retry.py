"""Retry/back-off helpers built on tenacity."""
from __future__ import annotations

import httpx
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)


def _is_retryable_http(exc: BaseException) -> bool:
    if isinstance(exc, (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in (408, 425, 429, 500, 502, 503, 504)
    return False


def _is_retryable_llm(exc: BaseException) -> bool:
    # LiteLLM/OpenAI/Anthropic raise a variety of exception types; we key on
    # class name so we don't force-import every provider SDK here.
    name = type(exc).__name__
    if name in {
        "RateLimitError",
        "APIConnectionError",
        "APITimeoutError",
        "Timeout",
        "ServiceUnavailableError",
        "InternalServerError",
    }:
        return True
    # Never retry auth or bad-request errors
    return False


def retry_http(max_attempts: int = 5):
    """Decorator for outbound HTTP calls — exp backoff w/ jitter, retries on 5xx/429/timeout."""
    return retry(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential_jitter(initial=0.5, max=30.0),
        retry=retry_if_exception(_is_retryable_http),
        reraise=True,
    )


def retry_llm(max_attempts: int = 3):
    """Decorator for LLM provider calls — short retry budget, provider-error aware."""
    return retry(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential_jitter(initial=1.0, max=10.0),
        retry=retry_if_exception(_is_retryable_llm),
        reraise=True,
    )
