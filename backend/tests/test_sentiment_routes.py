"""Dev-only sentiment trigger route."""
from __future__ import annotations

import pytest
import httpx


def _app():
    # Import here so conftest fixtures have already patched settings
    from app.main import app

    return app


async def _post(path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.post(path)


@pytest.mark.asyncio
async def test_scrape_reddit_404_in_prod(monkeypatch) -> None:
    monkeypatch.setenv("DEBUG", "false")
    from app import config as cfg

    cfg.get_settings.cache_clear()

    resp = await _post("/api/sentiment/scrape/reddit")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_scrape_reddit_in_debug_returns_summary() -> None:
    # conftest already sets DEBUG=true-ish defaults via the isolated fixture
    resp = await _post("/api/sentiment/scrape/reddit")
    # No REDDIT_CLIENT_ID configured in tests → ok=false, missing_credentials
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) >= {
        "ok",
        "error",
        "fetched",
        "inserted",
        "skipped_duplicate",
        "cursor_before",
        "cursor_after",
    }
    assert body["ok"] is False
    assert body["error"] == "missing_credentials"
