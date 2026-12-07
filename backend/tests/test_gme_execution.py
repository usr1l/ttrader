from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.research.gme.execution import simulate_long_only


def _bars(prices: list[float]) -> pd.DataFrame:
    return pd.DataFrame({
        "open": prices, "high": prices, "low": prices, "close": prices,
        "volume": 100,
    }, index=pd.bdate_range("2024-01-02", periods=len(prices)))


def _predictions(bars: pd.DataFrame, positions=(0,), value=0.8) -> pd.Series:
    return pd.Series(value, index=bars.index[list(positions)], dtype=float)


def test_signal_close_enters_next_open_and_exits_hth_session_close():
    bars = _bars([100, 110, 121, 130])
    result = simulate_long_only(bars, _predictions(bars), horizon=2, cost_bps=0)
    trade = result["trades"].iloc[0]
    assert trade["entry_date"] == bars.index[1]
    assert trade["entry_raw"] == 110
    assert trade["exit_date"] == bars.index[2]
    assert trade["exit_raw"] == 121
    assert trade["bars_held"] == 2
    assert trade["net_return"] == pytest.approx(0.1)
    assert trade["reason"] == "horizon"


def test_skip_overlapping_signals_and_allow_signal_at_exit_close():
    bars = _bars([100] * 7)
    result = simulate_long_only(bars, _predictions(bars, range(7)), horizon=2, cost_bps=0)
    assert result["trades"]["entry_date"].tolist() == list(bars.index[[1, 3, 5]])
    assert result["trades"]["exit_date"].tolist() == list(bars.index[[2, 4, 6]])
    assert result["metrics"]["skipped_overlap"] == 3
    assert result["metrics"]["skipped_incomplete_horizon"] == 1


def test_incomplete_horizon_skips_trade_even_if_visible_bar_would_hit_target():
    bars = _bars([100, 150])
    result = simulate_long_only(bars, _predictions(bars), horizon=2, cost_bps=0)
    assert result["trades"].empty
    assert result["metrics"]["skipped_incomplete_horizon"] == 1
    assert result["metrics"]["total_return"] == 0


def test_gap_through_stop_fills_open_using_signal_date_atr():
    bars = _bars([100, 100, 80, 90])
    atr = pd.Series([10, 50, 50, 50], index=bars.index, dtype=float)
    result = simulate_long_only(
        bars, _predictions(bars), horizon=3, cost_bps=0, stop_atr=1, atr=atr,
    )
    trade = result["trades"].iloc[0]
    assert trade["stop"] == 90
    assert trade["exit_raw"] == 80
    assert trade["reason"] == "stop_gap"
    assert trade["net_return"] == pytest.approx(-0.2)


def test_gap_above_target_uses_target_conservatively():
    bars = _bars([100, 100, 130])
    result = simulate_long_only(
        bars, _predictions(bars), horizon=2, cost_bps=0,
        target_atr=1, atr=pd.Series(10.0, index=bars.index),
    )
    trade = result["trades"].iloc[0]
    assert trade["exit_raw"] == 110
    assert trade["reason"] == "target_gap"


def test_both_barriers_in_entry_bar_execute_stop_first():
    bars = _bars([100, 100, 100])
    bars.loc[bars.index[1], ["high", "low"]] = [120, 80]
    result = simulate_long_only(
        bars, _predictions(bars), horizon=2, cost_bps=0,
        stop_atr=1, target_atr=1, atr=pd.Series(10.0, index=bars.index),
    )
    trade = result["trades"].iloc[0]
    assert trade["exit_date"] == bars.index[1]
    assert trade["exit_raw"] == 90
    assert trade["reason"] == "stop_ambiguous"


def test_daily_mark_to_market_drawdown_includes_initial_equity():
    bars = _bars([100, 100, 100])
    bars.loc[bars.index[1], ["low", "close"]] = 80
    bars.loc[bars.index[2], ["low", "close"]] = 90
    result = simulate_long_only(bars, _predictions(bars), horizon=2, cost_bps=0)
    assert result["metrics"]["total_return"] == pytest.approx(-0.1)
    assert result["metrics"]["max_drawdown"] == pytest.approx(0.2)
    assert result["equity"].iloc[0]["is_initial"]
    assert result["equity"].loc[bars.index[1], "equity"] == pytest.approx(0.8)


def test_two_initial_losing_trades_drawdown_compounds_from_one():
    bars = _bars([100, 100, 100])
    bars.loc[bars.index[1:], ["low", "close"]] = 90
    result = simulate_long_only(bars, _predictions(bars, (0, 1)), horizon=1, cost_bps=0)
    assert result["metrics"]["max_drawdown"] == pytest.approx(0.19)


def test_cost_is_per_side_and_cash_allocation_includes_entry_cost():
    bars = _bars([100, 100])
    result = simulate_long_only(
        bars, _predictions(bars), horizon=1, cost_bps=10, capital_fraction=0.25,
    )
    trade = result["trades"].iloc[0]
    net = 99.9 / 100.1 - 1
    assert trade["entry"] == pytest.approx(100.1)
    assert trade["exit"] == pytest.approx(99.9)
    assert trade["net_return"] == pytest.approx(net)
    assert result["metrics"]["total_return"] == pytest.approx(0.25 * net)
    assert result["metrics"]["cost_bps_per_side"] == 10


def test_boundary_window_is_excluded_even_if_early_exit_possible():
    bars = _bars([100, 100, 100, 100])
    bars["corporate_boundary"] = [False, False, True, False]
    bars.loc[bars.index[1], "high"] = 120
    result = simulate_long_only(
        bars, _predictions(bars), horizon=3, cost_bps=0,
        target_atr=1, atr=pd.Series(10.0, index=bars.index),
    )
    assert result["trades"].empty
    assert result["metrics"]["skipped_corporate_boundary"] == 1


def test_missing_atr_skips_instead_of_imputing():
    bars = _bars([100, 100])
    result = simulate_long_only(
        bars, _predictions(bars), horizon=1, stop_atr=1,
        atr=pd.Series(np.nan, index=bars.index),
    )
    assert result["trades"].empty
    assert result["metrics"]["skipped_missing_atr"] == 1


def test_empty_predictions_cash_sessions_and_zero_variance_metrics():
    bars = _bars([100, 100, 100])
    result = simulate_long_only(
        bars, pd.Series(dtype=float, index=pd.DatetimeIndex([])), horizon=1,
    )
    assert result["metrics"]["trades"] == 0
    assert result["metrics"]["exposure"] == 0
    assert result["metrics"]["annualized_sharpe"] is None
    assert result["metrics"]["profit_factor"] is None
    assert len(result["equity"]) == len(bars) + 1


def test_sharpe_uses_daily_equity_returns_including_cash_sessions():
    bars = _bars([100, 100, 100, 100])
    bars.loc[bars.index[1], ["high", "close"]] = 110
    bars.loc[bars.index[2], ["low", "close"]] = 95
    result = simulate_long_only(bars, _predictions(bars, (0, 1)), horizon=1, cost_bps=0)
    daily = np.array([0, 0.1, -0.05, 0])
    expected = daily.mean() / daily.std(ddof=1) * np.sqrt(252)
    assert result["metrics"]["annualized_sharpe"] == pytest.approx(expected)
    assert result["metrics"]["exposure"] == 0.5


def test_profit_factor_uses_realized_cash_pnl_after_compounding():
    bars = _bars([100, 100, 100])
    bars.loc[bars.index[1], ["high", "close"]] = 110
    bars.loc[bars.index[2], ["low", "close"]] = 90
    result = simulate_long_only(bars, _predictions(bars, (0, 1)), horizon=1, cost_bps=0)
    # Gain 0.10 units, then lose 10% of the enlarged 1.10-unit capital.
    assert result["metrics"]["profit_factor"] == pytest.approx(0.10 / 0.11)


@pytest.mark.parametrize("change", ["duplicate", "unsorted", "missing", "bad_range", "zero_price"])
def test_invalid_bars_rejected(change):
    bars = _bars([100, 100])
    predictions = _predictions(bars)
    if change == "duplicate":
        bars.index = pd.DatetimeIndex([bars.index[0]] * 2)
    elif change == "unsorted":
        bars = bars.iloc[::-1]
    elif change == "missing":
        bars.loc[bars.index[1], "close"] = np.nan
    elif change == "bad_range":
        bars.loc[bars.index[1], "high"] = 99
    elif change == "zero_price":
        bars.loc[bars.index[1], "low"] = 0
    with pytest.raises(ValueError):
        simulate_long_only(bars, predictions, horizon=1)


@pytest.mark.parametrize("kwargs", [
    {"horizon": 0}, {"horizon": 1.5}, {"threshold": 1.1},
    {"cost_bps": -1}, {"capital_fraction": 1.1}, {"stop_atr": 1},
])
def test_invalid_parameters_rejected(kwargs):
    bars = _bars([100, 100])
    with pytest.raises(ValueError):
        simulate_long_only(bars, _predictions(bars), **{"horizon": 1, **kwargs})
