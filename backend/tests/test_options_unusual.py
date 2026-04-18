"""Detection math for unusual options."""
from __future__ import annotations

import pandas as pd

from app.options.history_store import IVBaseline
from app.options.unusual import detect


def _row(**kwargs):
    base = {
        "ticker": "AAPL",
        "contract_symbol": "AAPL-T",
        "side": "call",
        "strike": 100.0,
        "expiration": "2024-01-01",
        "volume": 100,
        "open_interest": 500,
        "iv": 0.30,
    }
    base.update(kwargs)
    return base


def test_sweep_trigger_volume_over_oi() -> None:
    df = pd.DataFrame([
        _row(contract_symbol="SWEEP", volume=1500, open_interest=500),
        _row(contract_symbol="NORMAL", volume=50, open_interest=500),
    ])
    result = detect(df)
    flagged = set(result.flagged["contract_symbol"])
    assert "SWEEP" in flagged
    # NORMAL may be flagged only for pc_skew; check reasons directly
    sweep_row = result.flagged[result.flagged["contract_symbol"] == "SWEEP"].iloc[0]
    assert "sweep_vol_oi" in list(sweep_row["unusual_reasons"])


def test_iv_spike_gated_on_baseline() -> None:
    df = pd.DataFrame([_row(contract_symbol="SPIKE", iv=0.80)])
    # No baseline → no iv_spike trigger
    result_nobase = detect(df, iv_baseline=None)
    if not result_nobase.flagged.empty:
        reasons = list(result_nobase.flagged.iloc[0]["unusual_reasons"])
        assert "iv_spike" not in reasons

    # With baseline (mean=0.30, std=0.02) → z = 25 → trigger
    baseline = IVBaseline(ticker="AAPL", mean=0.30, std=0.02, days_observed=45, have_baseline=True)
    result = detect(df, iv_baseline=baseline)
    reasons = list(result.flagged.iloc[0]["unusual_reasons"])
    assert "iv_spike" in reasons
    assert result.flagged.iloc[0]["iv_z"] == 25.0


def test_iv_spike_skipped_when_baseline_insufficient() -> None:
    df = pd.DataFrame([_row(contract_symbol="X", iv=0.80)])
    baseline = IVBaseline(ticker="AAPL", mean=0.30, std=0.02, days_observed=10, have_baseline=False)
    result = detect(df, iv_baseline=baseline)
    if not result.flagged.empty:
        reasons = list(result.flagged.iloc[0]["unusual_reasons"])
        assert "iv_spike" not in reasons


def test_pc_skew_fires_when_volume_tilts() -> None:
    df = pd.DataFrame([
        _row(contract_symbol="C1", side="call", volume=1000),
        _row(contract_symbol="P1", side="put", volume=10),
    ])
    # put/call = 0.01 which is below UNUSUAL_PC_RATIO_LOWER=0.5 → skew triggers on all
    result = detect(df)
    assert not result.flagged.empty
    for _, row in result.flagged.iterrows():
        assert "pc_skew" in list(row["unusual_reasons"])


def test_no_pc_skew_when_balanced() -> None:
    df = pd.DataFrame([
        _row(contract_symbol="C1", side="call", volume=100, open_interest=1000, iv=0.30),
        _row(contract_symbol="P1", side="put", volume=100, open_interest=1000, iv=0.30),
    ])
    result = detect(df)
    # Nothing should trip: pc=1.0 (balanced), no sweep, no iv baseline
    assert result.flagged.empty


def test_large_print_requires_history() -> None:
    df = pd.DataFrame([_row(contract_symbol="BIG", volume=10_000)])
    # No history → no large_print
    no_hist = detect(df)
    if not no_hist.flagged.empty:
        reasons = list(no_hist.flagged.iloc[0]["unusual_reasons"])
        assert "large_print" not in reasons

    # With history avg=100 → 10000 > 10*100=1000 → triggers
    avg_vol = {"BIG": 100.0}
    with_hist = detect(df, avg_volume_by_contract=avg_vol)
    assert "large_print" in list(with_hist.flagged.iloc[0]["unusual_reasons"])


def test_score_scales_with_reason_count() -> None:
    # Contract trips 3 triggers: sweep, iv_spike, pc_skew
    df = pd.DataFrame([
        _row(contract_symbol="TRIPLE", volume=10_000, open_interest=500, iv=1.0, side="call"),
        _row(contract_symbol="TINY_PUT", side="put", volume=1, open_interest=100, iv=0.3),
    ])
    baseline = IVBaseline(ticker="AAPL", mean=0.30, std=0.02, days_observed=45, have_baseline=True)
    result = detect(df, iv_baseline=baseline)
    triple_row = result.flagged[result.flagged["contract_symbol"] == "TRIPLE"].iloc[0]
    assert triple_row["score"] >= 0.75  # 3 of 4 triggers


def test_empty_input_returns_empty_result() -> None:
    result = detect(pd.DataFrame())
    assert result.contracts_scanned == 0
    assert result.flagged.empty
    assert result.reasons_counts == {}
