"""Shared async HTTP client.

One pooled `httpx.AsyncClient` used by every outbound HTTP caller (scrapers,
LLM side-fetches, news providers). Lazily created on first use and closed in
app lifespan shutdown.
"""
from __future__ import annotations

import httpx

_client: httpx.AsyncClient | None = None

_DEFAULT_TIMEOUT = httpx.Timeout(
    connect=5.0,
    read=30.0,
    write=10.0,
    pool=5.0,
)
_DEFAULT_LIMITS = httpx.Limits(max_connections=50, max_keepalive_connections=20)


def get_http_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            http2=True,
            timeout=_DEFAULT_TIMEOUT,
            limits=_DEFAULT_LIMITS,
            follow_redirects=True,
            headers={"User-Agent": "ttrader/0.1"},
        )
    return _client


async def close_http_client() -> None:
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None
