"""Ticker mention extraction.

v1: cashtag-only (`$TSLA`, case-insensitive) intersected against a caller-
supplied watchlist. Bare uppercase tokens like "TSLA" without a dollar sign
are NOT matched — they produce too many false positives in prose. Widen later
(Phase 4+) if precision holds up.
"""
from __future__ import annotations

import re

# Cashtag: $ followed by 1–6 alnum chars (ticker symbols are 1-5 letters;
# allow 6 for edge cases like BRK.B → BRK-B / $BRKB).
_CASHTAG_RE = re.compile(r"\$([A-Za-z][A-Za-z0-9]{0,5})\b")


def extract_cashtags(text: str) -> list[str]:
    """Return uppercased cashtag symbols in the order they appear, deduplicated."""
    if not text:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for match in _CASHTAG_RE.finditer(text):
        sym = match.group(1).upper()
        if sym not in seen:
            seen.add(sym)
            out.append(sym)
    return out


def extract_tickers(text: str, watchlist: list[str]) -> list[str]:
    """Return cashtag matches that intersect the provided watchlist.

    Watchlist entries are uppercased and normalized before comparison so the
    caller can pass mixed-case lists without surprises.
    """
    if not text or not watchlist:
        return []
    allowed = {t.strip().upper() for t in watchlist if t and t.strip()}
    return [sym for sym in extract_cashtags(text) if sym in allowed]
