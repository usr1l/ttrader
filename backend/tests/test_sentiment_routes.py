"""Dev-only sentiment trigger route."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def _client():
    # Import here so conftest fixtures have already patched settings
    from app.main import app

    return TestClient(app)


def test_scrape_reddit_404_in_prod(monkeypatch) -> None:
    monkeypatch.setenv("DEBUG", "false")
    from app import config as cfg

    cfg.get_settings.cache_clear()

    with _client() as client:
        resp = client.post("/api/sentiment/scrape/reddit")
    assert resp.status_code == 404


def test_scrape_reddit_in_debug_returns_summary() -> None:
    # conftest already sets DEBUG=true-ish defaults via the isolated fixture
    with _client() as client:
        resp = client.post("/api/sentiment/scrape/reddit")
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
