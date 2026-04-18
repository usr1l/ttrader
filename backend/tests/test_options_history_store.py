"""IV baseline computation from options_history rows."""
from __future__ import annotations

from datetime import datetime, timedelta

from app import database
from app.models.db import OptionsHistory
from app.options.history_store import compute_iv_baseline


def _seed_ivs(ticker: str, per_day_iv: list[tuple[datetime, float]]) -> None:
    """Seed one OptionsHistory row per (date, iv) tuple."""
    with database.SessionLocal() as db:
        for i, (day, iv) in enumerate(per_day_iv):
            db.add(
                OptionsHistory(
                    ticker=ticker.upper(),
                    snapshot_date=day,
                    contract_symbol=f"{ticker}-{i}",
                    expiration="2026-05-01",
                    strike=100.0 + i,
                    side="call",
                    volume=10,
                    open_interest=100,
                    iv=iv,
                )
            )
        db.commit()


def test_no_rows_returns_no_baseline() -> None:
    baseline = compute_iv_baseline(
        next(iter([None])) or database.SessionLocal(), "XYZ"
    )
    assert baseline.days_observed == 0
    assert baseline.have_baseline is False


def test_baseline_computes_mean_and_std() -> None:
    ivs: list[tuple[datetime, float]] = []
    base_day = datetime(2026, 3, 1, 12, 0, 0)
    for i in range(40):  # 40 distinct days
        ivs.append((base_day + timedelta(days=i), 0.30 + (i % 3) * 0.02))
    _seed_ivs("NVDA", ivs)

    as_of = base_day + timedelta(days=45)
    with database.SessionLocal() as db:
        baseline = compute_iv_baseline(db, "NVDA", as_of=as_of)
    assert baseline.days_observed > 0
    assert baseline.mean > 0
    assert baseline.std >= 0


def test_have_baseline_requires_min_days() -> None:
    # Seed only 5 days of data — below default 30
    ivs = [(datetime(2026, 3, i + 1), 0.30) for i in range(5)]
    _seed_ivs("XYZ", ivs)
    with database.SessionLocal() as db:
        baseline = compute_iv_baseline(db, "XYZ", as_of=datetime(2026, 3, 6))
    assert baseline.have_baseline is False
