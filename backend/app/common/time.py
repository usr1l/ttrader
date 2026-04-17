"""Time helpers.

The app currently stores naive UTC datetimes in SQLite. Keep that storage shape
for compatibility, but derive it from a timezone-aware clock so Python's
deprecated `datetime.utcnow()` path is not used.
"""
from __future__ import annotations

from datetime import UTC, datetime


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)
