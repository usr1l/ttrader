from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from app.research.gme.benchmarks import build_benchmark, write_benchmarks
from app.research.gme.execution import simulate_long_only


def bars(prices: list[float], *, start: str = "2025-09-29") -> pd.DataFrame:
    index = pd.bdate_range(start, periods=len(prices), name="date")
    return pd.DataFrame({"open": prices, "high": prices, "low": prices, "close": prices, "volume": 1000.0, "corporate_boundary": False}, index=index)


def test_uninterrupted_benchmark_matches_engine_holding_period_exactly() -> None:
    frame = bars([100, 110, 121, 99, 130], start="2026-01-02")
    result = build_benchmark(frame, frame.index[0], frame.index[-1], cost_bps=10)
    expected = simulate_long_only(frame, pd.Series(1.0, index=frame.index[:1]), horizon=4, cost_bps=10)
    assert_frame_equal(result["equity"], expected["equity"])
    assert_frame_equal(result["trades"], expected["trades"])
    for key, value in expected["metrics"].items():
        if isinstance(value, float):
            assert result["metrics"][key] == pytest.approx(value)
        else:
            assert result["metrics"][key] == value
    assert result["trades"].iloc[0].entry_date == frame.index[1]
    assert result["trades"].iloc[0].exit_date == frame.index[-1]
    assert result["metrics"]["used_for_strategy_selection"] is False


def test_warrant_boundary_splits_hold_and_preserves_cash_session() -> None:
    frame = bars([100, 100, 110, 120, 50, 60, 66])
    frame.loc["2025-10-03", "corporate_boundary"] = True
    result = build_benchmark(frame, "2025-09-29", "2025-10-07", cost_bps=0)
    trades, equity = result["trades"], result["equity"]
    assert trades.entry_date.tolist() == [pd.Timestamp("2025-09-30"), pd.Timestamp("2025-10-06")]
    assert trades.exit_date.tolist() == [pd.Timestamp("2025-10-02"), pd.Timestamp("2025-10-07")]
    assert trades.iloc[1].shares == pytest.approx(1.2 / 60)
    assert trades.iloc[1].net_pnl == pytest.approx(0.12)
    assert result["metrics"]["total_return"] == pytest.approx(0.32)
    assert not equity.loc["2025-10-03", "exposed"]
    assert equity.loc["2025-10-03", "cash"] == pytest.approx(1.2)
    assert equity.loc["2025-10-03", "daily_return"] == 0
    assert equity.loc["2025-10-03", "shares"] == 0
    assert equity["is_initial"].sum() == 1
    assert equity.index.is_unique
    assert len(equity) == len(frame) + 1
    assert result["metrics"]["boundary_cash_sessions"] == 1
    assert result["metrics"]["benchmark"] == "buy_and_hold_with_warrant_boundary_cash"


def test_each_reentry_pays_costs_and_second_chunk_scales_cash_pnl() -> None:
    frame = bars([100] * 7)
    frame.loc["2025-10-03", "corporate_boundary"] = True
    cost_bps = 10
    result = build_benchmark(frame, frame.index[0], frame.index[-1], cost_bps=cost_bps)
    factor = 0.999 / 1.001
    assert result["metrics"]["total_return"] == pytest.approx(factor**2 - 1)
    assert result["metrics"]["max_drawdown"] == pytest.approx(1 - factor**2)
    assert result["trades"].iloc[1].entry_cost == pytest.approx(result["trades"].iloc[0].entry_cost * factor)
    assert result["metrics"]["total_execution_cost"] == pytest.approx(1 - factor**2)
    assert result["trades"].net_pnl.sum() == pytest.approx(factor**2 - 1)


def test_drawdown_and_sharpe_use_combined_curve_with_initial_and_cash_days() -> None:
    frame = bars([100, 100, 90, 90, 5, 100, 90])
    frame.loc["2025-10-03", "corporate_boundary"] = True
    result = build_benchmark(frame, frame.index[0], frame.index[-1], cost_bps=0)
    assert result["metrics"]["max_drawdown"] == pytest.approx(0.19)
    daily = np.asarray([0, 0, -0.1, 0, 0, 0, -0.1])
    expected_sharpe = daily.mean() / daily.std(ddof=1) * np.sqrt(252)
    assert result["metrics"]["annualized_sharpe"] == pytest.approx(expected_sharpe)
    assert result["metrics"]["exposure"] == pytest.approx(5 / 7)


def test_boundary_at_first_or_last_session_has_no_crossing_trade() -> None:
    frame = bars([100, 110, 120])
    frame.iloc[0, frame.columns.get_loc("corporate_boundary")] = True
    first = build_benchmark(frame, frame.index[0], frame.index[-1], cost_bps=0)
    assert first["metrics"]["trades"] == 1
    assert first["trades"].iloc[0].entry_date == frame.index[1]
    frame["corporate_boundary"] = [False, False, True]
    last = build_benchmark(frame, frame.index[0], frame.index[-1], cost_bps=0)
    assert last["trades"].iloc[0].exit_date == frame.index[1]
    assert not last["equity"].loc[frame.index[-1], "exposed"]


def test_requested_bounds_prevent_entry_or_exit_using_outside_prices() -> None:
    frame = bars([100, 200, 300, 400, 500])
    result = build_benchmark(frame, frame.index[1], frame.index[3], cost_bps=0)
    assert result["trades"].iloc[0].entry_raw == 300
    assert result["trades"].iloc[0].exit_raw == 400
    assert result["metrics"]["total_return"] == pytest.approx(1 / 3)
    assert result["metrics"]["sessions"] == 3


def test_empty_and_single_session_periods_remain_cash() -> None:
    frame = bars([100])
    single = build_benchmark(frame, frame.index[0], frame.index[0])
    assert single["metrics"]["trades"] == 0
    assert single["metrics"]["total_return"] == 0
    assert single["metrics"]["exposure"] == 0
    empty = build_benchmark(frame, "2026-01-01", "2026-01-02")
    assert empty["equity"].empty
    assert empty["metrics"]["sessions"] == 0


def test_writer_requires_completed_final_before_loading_data(tmp_path, monkeypatch) -> None:
    from app.research.gme import study
    monkeypatch.setattr(study, "load_frame", lambda _: pytest.fail("Must not load before final completes"))
    with pytest.raises(RuntimeError, match="Complete the frozen final"):
        write_benchmarks(tmp_path)


def test_writer_saves_both_comparisons_and_refuses_overwrite(tmp_path, monkeypatch) -> None:
    from app.research.gme import study
    root = tmp_path / "research" / "gme"
    (root / "final").mkdir(parents=True)
    (root / "final" / "complete.json").write_text("{}")
    frame = pd.concat([bars([10, 11, 12], start="2023-01-03"), bars([20, 21, 22], start="2026-01-02")])
    monkeypatch.setattr(study, "load_frame", lambda _: frame)
    write_benchmarks(root)
    for stage in ("development", "final"):
        directory = root / stage / "benchmarks" / "buy_hold"
        assert (directory / "trades.csv").exists()
        assert (directory / "equity.csv").exists()
        metrics = json.loads((directory / "metrics.json").read_text())
        assert metrics["trades"] == 1
        assert metrics["used_for_strategy_selection"] is False
        assert len(metrics["benchmark_source_sha256"]) == 64
    with pytest.raises(RuntimeError, match="already exists"):
        write_benchmarks(root)
