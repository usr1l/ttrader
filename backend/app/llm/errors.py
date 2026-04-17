"""Custom LLM-layer exceptions with typed detail for HTTP mapping."""
from __future__ import annotations


class LLMError(Exception):
    """Base for LLM-layer faults."""


class BudgetExceededError(LLMError):
    """Raised when a pre-call budget check would push today over the daily cap."""

    def __init__(self, kind: str, spent_usd: float, limit_usd: float, incremental_usd: float = 0.0):
        self.kind = kind
        self.spent_usd = spent_usd
        self.limit_usd = limit_usd
        self.incremental_usd = incremental_usd
        super().__init__(
            f"budget_exceeded (kind={kind}, spent={spent_usd:.4f}, limit={limit_usd:.4f})"
        )


class NoLLMProviderConfigured(LLMError):
    """Raised when complete() is called but no provider keys are set."""


class LLMProviderError(LLMError):
    """Wraps provider-side errors after retries + fallback are exhausted."""

    def __init__(self, message: str, *, model: str | None = None, wrapped: BaseException | None = None):
        self.model = model
        self.wrapped = wrapped
        super().__init__(message)
