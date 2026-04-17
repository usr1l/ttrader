"""Tests for app.llm.router.

We monkeypatch `litellm.acompletion` so no real HTTP calls are made.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app import database
from app.common import cost_meter
from app.llm import router as R
from app.llm.errors import (
    BudgetExceededError,
    LLMProviderError,
    NoLLMProviderConfigured,
)
from app.models.db import LLMUsage


# ---------- helpers ----------


def _mock_completion_ok(content: str = "hello world", prompt_tokens: int = 10, completion_tokens: int = 3):
    """Returns an async function that mimics a litellm.acompletion response."""

    async def _impl(**kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage={"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
        )

    return _impl


def _mock_completion_raises(exc: BaseException):
    async def _impl(**kwargs):
        raise exc

    return _impl


async def _collect_stream(gen):
    out = []
    async for event in gen:
        out.append(event)
    return out


def _count_rows(status: str | None = None) -> int:
    with database.SessionLocal() as db:
        q = db.query(LLMUsage)
        if status:
            q = q.filter(LLMUsage.status == status)
        return q.count()


@pytest.fixture
def _reset_litellm_init(monkeypatch):
    # Each test gets a fresh init since env/settings change per test
    import app.llm.router as routermod

    monkeypatch.setattr(routermod, "_LITELLM_INITIALIZED", False)
    yield


# ---------- tests ----------


@pytest.mark.asyncio
async def test_happy_path_records_usage(monkeypatch, _reset_litellm_init) -> None:
    monkeypatch.setattr(R.litellm, "acompletion", _mock_completion_ok(content="pong"))
    monkeypatch.setattr(R, "_compute_cost_usd", lambda *a, **k: 0.0005)

    resp = await R.complete(
        [{"role": "user", "content": "ping"}],
        task="dev.ping",
        caller="test",
        budget_kind="brief",
        use_disk_cache=False,
    )

    assert resp.text == "pong"
    assert resp.prompt_tokens == 10
    assert resp.completion_tokens == 3
    assert resp.cost_usd == pytest.approx(0.0005)
    assert resp.cache_hit is False
    assert _count_rows(status="ok") == 1


@pytest.mark.asyncio
async def test_budget_exceeded_blocks_call(monkeypatch, _reset_litellm_init) -> None:
    # pre-insert a row that uses most of the brief budget
    cost_meter.record_usage(
        task="t",
        caller="c",
        model="openai/gpt-4.1-mini",
        budget_kind="brief",
        cost_usd=1.99,
        status="ok",
    )
    cost_meter.clear_cache()

    called = False

    async def _should_not_be_called(**kwargs):
        nonlocal called
        called = True
        return SimpleNamespace(choices=[], usage={})

    monkeypatch.setattr(R.litellm, "acompletion", _should_not_be_called)

    with pytest.raises(BudgetExceededError):
        await R.complete(
            [{"role": "user", "content": "hi"}],
            task="test",
            caller="test",
            budget_kind="brief",
            estimated_cost_usd=0.05,
            use_disk_cache=False,
        )

    assert called is False
    # 1 preseed row + 1 budget_exceeded row
    assert _count_rows() == 2
    assert _count_rows(status="budget_exceeded") == 1


@pytest.mark.asyncio
async def test_disk_cache_hit_skips_provider(monkeypatch, _reset_litellm_init) -> None:
    calls = {"n": 0}

    async def _count_calls(**kwargs):
        calls["n"] += 1
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="cached-text"))],
            usage={"prompt_tokens": 5, "completion_tokens": 2},
        )

    monkeypatch.setattr(R.litellm, "acompletion", _count_calls)
    monkeypatch.setattr(R, "_compute_cost_usd", lambda *a, **k: 0.001)

    msgs = [{"role": "user", "content": "same prompt"}]
    first = await R.complete(msgs, task="t", caller="t", use_disk_cache=True)
    second = await R.complete(msgs, task="t", caller="t", use_disk_cache=True)

    assert calls["n"] == 1
    assert first.cache_hit is False
    assert second.cache_hit is True
    assert second.cost_usd == 0.0
    # two rows total — one real, one cache-hit audit
    assert _count_rows() == 2


@pytest.mark.asyncio
async def test_fallback_on_provider_error(monkeypatch, _reset_litellm_init) -> None:
    attempts = {"n": 0}

    async def _first_fails_then_succeeds(**kwargs):
        attempts["n"] += 1
        if attempts["n"] == 1:
            class _APIConnectionError(Exception):
                pass

            raise _APIConnectionError("flaky")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="fallback-ok"))],
            usage={"prompt_tokens": 4, "completion_tokens": 1},
        )

    monkeypatch.setattr(R.litellm, "acompletion", _first_fails_then_succeeds)
    monkeypatch.setattr(R, "_compute_cost_usd", lambda *a, **k: 0.0001)

    resp = await R.complete(
        [{"role": "user", "content": "hi"}],
        task="t",
        caller="t",
        use_disk_cache=False,
    )

    assert attempts["n"] == 2
    assert resp.text == "fallback-ok"
    assert resp.model == "openai/gpt-4o-mini"  # from settings llm_fallback_model
    # one error row, one ok row
    assert _count_rows(status="error") == 1
    assert _count_rows(status="ok") == 1


@pytest.mark.asyncio
async def test_fallback_result_is_not_cached_under_primary_key(monkeypatch, _reset_litellm_init) -> None:
    attempts = {"n": 0}

    async def _primary_fails_then_fallback_succeeds(**kwargs):
        attempts["n"] += 1
        if attempts["n"] == 1:
            class _APIConnectionError(Exception):
                pass

            raise _APIConnectionError("flaky")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="fallback-ok"))],
            usage={"prompt_tokens": 4, "completion_tokens": 1},
        )

    monkeypatch.setattr(R.litellm, "acompletion", _primary_fails_then_fallback_succeeds)
    monkeypatch.setattr(R, "_compute_cost_usd", lambda *a, **k: 0.0001)

    messages = [{"role": "user", "content": "hi"}]
    first = await R.complete(messages, task="t", caller="t", use_disk_cache=True)

    assert first.model == "openai/gpt-4o-mini"
    assert attempts["n"] == 2

    async def _primary_now_succeeds(**kwargs):
        attempts["n"] += 1
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="primary-ok"))],
            usage={"prompt_tokens": 4, "completion_tokens": 1},
        )

    monkeypatch.setattr(R.litellm, "acompletion", _primary_now_succeeds)

    second = await R.complete(messages, task="t", caller="t", use_disk_cache=True)

    assert second.cache_hit is False
    assert second.model == "openai/gpt-4.1-mini"
    assert second.text == "primary-ok"
    assert attempts["n"] == 3


@pytest.mark.asyncio
async def test_streaming_yields_chunks_then_done(monkeypatch, _reset_litellm_init) -> None:
    class _FakeStream:
        def __init__(self):
            self._chunks = [
                SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="foo "))],
                    usage=None,
                ),
                SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="bar"))],
                    usage=None,
                ),
                SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content=None))],
                    usage={"prompt_tokens": 7, "completion_tokens": 2},
                ),
            ]

        def __aiter__(self):
            return self

        async def __anext__(self):
            if not self._chunks:
                raise StopAsyncIteration
            return self._chunks.pop(0)

    async def _returns_stream(**kwargs):
        return _FakeStream()

    monkeypatch.setattr(R.litellm, "acompletion", _returns_stream)
    monkeypatch.setattr(R, "_compute_cost_usd", lambda *a, **k: 0.0002)

    events = await _collect_stream(
        await R.complete_stream(
            [{"role": "user", "content": "write"}],
            task="brief.test",
            caller="test",
            budget_kind="brief",
        )
    )

    chunk_texts = [e.text for e in events if e.kind == "chunk" and e.text]
    done = [e for e in events if e.kind == "done"]
    assert chunk_texts == ["foo ", "bar"]
    assert len(done) == 1
    assert done[0].usage is not None
    assert done[0].usage.text == "foo bar"
    assert _count_rows(status="ok") == 1


@pytest.mark.asyncio
async def test_anthropic_prompt_cache_decorates_system(monkeypatch, _reset_litellm_init) -> None:
    captured = {}

    async def _capture(**kwargs):
        captured["messages"] = kwargs.get("messages")
        captured["model"] = kwargs.get("model")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
            usage={"prompt_tokens": 1, "completion_tokens": 1},
        )

    monkeypatch.setattr(R.litellm, "acompletion", _capture)
    monkeypatch.setattr(R, "_compute_cost_usd", lambda *a, **k: 0.0)

    await R.complete(
        [
            {"role": "system", "content": "you are a bot"},
            {"role": "user", "content": "hi"},
        ],
        task="t",
        caller="t",
        model="anthropic/claude-haiku-4-5",
        enable_prompt_cache=True,
        use_disk_cache=False,
    )

    sys_msg = captured["messages"][0]
    assert isinstance(sys_msg["content"], list)
    assert sys_msg["content"][0].get("cache_control") == {"type": "ephemeral"}


@pytest.mark.asyncio
async def test_stream_error_mid_flight(monkeypatch, _reset_litellm_init) -> None:
    class _ExplodingStream:
        def __init__(self):
            self._step = 0

        def __aiter__(self):
            return self

        async def __anext__(self):
            self._step += 1
            if self._step == 1:
                return SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content="partial"))],
                    usage=None,
                )
            raise RuntimeError("boom")

    async def _returns_stream(**kwargs):
        return _ExplodingStream()

    monkeypatch.setattr(R.litellm, "acompletion", _returns_stream)

    events = await _collect_stream(
        await R.complete_stream(
            [{"role": "user", "content": "x"}],
            task="brief.test",
            caller="test",
            budget_kind="brief",
        )
    )

    kinds = [e.kind for e in events]
    assert "chunk" in kinds
    assert kinds[-1] == "error"
    assert _count_rows(status="error") == 1


@pytest.mark.asyncio
async def test_split_budget_isolation(monkeypatch, _reset_litellm_init) -> None:
    # Fill the sentiment budget but leave brief alone
    cost_meter.record_usage(
        task="t",
        caller="c",
        model="openai/gpt-4.1-mini",
        budget_kind="sentiment",
        cost_usd=1.00,
        status="ok",
    )
    cost_meter.clear_cache()

    monkeypatch.setattr(R.litellm, "acompletion", _mock_completion_ok(content="brief-ok"))
    monkeypatch.setattr(R, "_compute_cost_usd", lambda *a, **k: 0.01)

    # Brief call should still succeed despite sentiment being full
    resp = await R.complete(
        [{"role": "user", "content": "hi"}],
        task="brief.t",
        caller="t",
        budget_kind="brief",
        use_disk_cache=False,
    )
    assert resp.text == "brief-ok"

    # But sentiment call is blocked
    with pytest.raises(BudgetExceededError):
        await R.complete(
            [{"role": "user", "content": "hi"}],
            task="sentiment.t",
            caller="t",
            budget_kind="sentiment",
            estimated_cost_usd=0.10,
            use_disk_cache=False,
        )


@pytest.mark.asyncio
async def test_no_provider_configured(monkeypatch, _reset_litellm_init) -> None:
    # Clear every provider key
    for k in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "OLLAMA_BASE_URL",
    ):
        monkeypatch.delenv(k, raising=False)
    # Force settings to reload so the cleared env is picked up
    from app import config as cfg

    cfg.get_settings.cache_clear()

    with pytest.raises(NoLLMProviderConfigured):
        await R.complete(
            [{"role": "user", "content": "hi"}],
            task="t",
            caller="t",
            use_disk_cache=False,
        )
