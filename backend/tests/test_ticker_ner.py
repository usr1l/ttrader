"""Cashtag-only ticker extraction with watchlist filtering."""
from __future__ import annotations

from app.sentiment.ticker_ner import extract_cashtags, extract_tickers


def test_cashtags_uppercased_and_deduped() -> None:
    text = "Bought $tsla, $NVDA, $tsla again, and $MSFT"
    assert extract_cashtags(text) == ["TSLA", "NVDA", "MSFT"]


def test_cashtags_ignore_prose() -> None:
    # Bare tokens (no $) must NOT match — cashtag-only policy in v1
    assert extract_cashtags("TSLA is ripping today, watch MSFT too") == []


def test_cashtags_ignore_prices() -> None:
    # $42 is a price, not a ticker (must start with a letter)
    assert extract_cashtags("$TSLA at $420, $NVDA at $180") == ["TSLA", "NVDA"]


def test_cashtags_handle_punctuation() -> None:
    assert extract_cashtags("long $AAPL! short $META.") == ["AAPL", "META"]


def test_extract_tickers_intersects_watchlist() -> None:
    text = "$TSLA $NVDA $UNKNOWN"
    assert extract_tickers(text, ["TSLA", "NVDA", "AAPL"]) == ["TSLA", "NVDA"]


def test_extract_tickers_case_insensitive_watchlist() -> None:
    # Watchlist entries in mixed case should still match
    assert extract_tickers("$tsla $nvda", ["tsla", "NVDA", "msft"]) == ["TSLA", "NVDA"]


def test_extract_tickers_empty_inputs() -> None:
    assert extract_tickers("", ["TSLA"]) == []
    assert extract_tickers("$TSLA", []) == []
    assert extract_tickers("$TSLA", [""]) == []


def test_extract_tickers_filters_non_watchlist() -> None:
    assert extract_tickers("$TSLA $XYZQQ", ["TSLA"]) == ["TSLA"]
