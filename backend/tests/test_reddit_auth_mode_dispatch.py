"""Dispatch via REDDIT_AUTH_MODE: public vs oauth."""
from __future__ import annotations

import pytest

from app import config as cfg
from app.sentiment.scrapers import (
    RedditPublicScraper,
    RedditScraper,
    build_reddit_scraper,
)


def test_default_mode_returns_public_scraper(monkeypatch) -> None:
    # conftest already unsets REDDIT_CLIENT_ID/SECRET
    monkeypatch.setenv("REDDIT_AUTH_MODE", "public")
    cfg.get_settings.cache_clear()

    scraper = build_reddit_scraper()
    assert isinstance(scraper, RedditPublicScraper)


def test_oauth_mode_without_creds_returns_none(monkeypatch) -> None:
    monkeypatch.setenv("REDDIT_AUTH_MODE", "oauth")
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)
    cfg.get_settings.cache_clear()

    assert build_reddit_scraper() is None


def test_oauth_mode_with_creds_returns_praw_scraper(monkeypatch) -> None:
    monkeypatch.setenv("REDDIT_AUTH_MODE", "oauth")
    monkeypatch.setenv("REDDIT_CLIENT_ID", "stub-id")
    monkeypatch.setenv("REDDIT_CLIENT_SECRET", "stub-secret")
    cfg.get_settings.cache_clear()

    scraper = build_reddit_scraper()
    assert isinstance(scraper, RedditScraper)


def test_unknown_mode_falls_back_to_public(monkeypatch) -> None:
    monkeypatch.setenv("REDDIT_AUTH_MODE", "gibberish")
    cfg.get_settings.cache_clear()

    # "public" is the safe default when the value isn't recognized
    scraper = build_reddit_scraper()
    assert isinstance(scraper, RedditPublicScraper)
