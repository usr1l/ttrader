from __future__ import annotations

from collections import Counter

import numpy as np
import pandas as pd
import pytest

from app.research.gme.execution import simulate_long_only
from app.research.gme.features import add_targets
from app.research.gme.round2.rules import (
    add_barrier_target, evaluate_rule, rule_registry, rule_signal,
)


def bars(n=8, start="2024-01-02"):
    frame = pd.DataFrame({
        "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0,
        "volume": 1000.0, "atr_14": 10.0, "spy_close": 400.0,
    }, index=pd.bdate_range(start, periods=n, name="date"))
    return add_targets(frame)


def config_for(family, **match):
    return next(c for c in rule_registry() if c["family"] == family and all(c[k] == v for k, v in match.items()))


def test_barrier_next_open_signal_atr_and_full_purge_end_are_explicit():
    frame = bars()
    frame.loc[frame.index[1], ["open", "high", "low", "close"]] = [110, 131, 109, 120]
    result = add_barrier_target(frame)
    row = result.iloc[0]
    assert row["y_barrier_5"] == 1
    assert row["barrier_exit_return"] == pytest.approx(130 / 110 - 1)
    assert row["barrier_exit_date"] == frame.index[1]
    assert row["barrier_exit_reason"] == "target"
    assert not row["barrier_ambiguous"]
    assert row["label_end_5"] == frame.index[5]
    pd.testing.assert_series_equal(result["label_end_5"], frame["label_end_5"])


@pytest.mark.parametrize("opening,high,low,close,reason,expected,label", [
    (80, 85, 75, 81, "stop_gap", -0.2, 0),
    (140, 145, 130, 135, "target_gap", 0.2, 1),
])
def test_barrier_gaps_use_the_frozen_execution_fill(opening, high, low, close, reason, expected, label):
    frame = bars()
    frame.loc[frame.index[2], ["open", "high", "low", "close"]] = [opening, high, low, close]
    row = add_barrier_target(frame).iloc[0]
    assert row["y_barrier_5"] == label
    assert row["barrier_exit_return"] == pytest.approx(expected)
    assert row["barrier_exit_reason"] == reason
    assert row["barrier_exit_date"] == frame.index[2]


def test_both_barriers_in_one_bar_count_as_stop_and_ambiguous():
    frame = bars()
    frame.loc[frame.index[1], ["high", "low"]] = [125, 85]
    row = add_barrier_target(frame).iloc[0]
    assert row["y_barrier_5"] == 0
    assert row["barrier_exit_return"] == pytest.approx(-0.1)
    assert row["barrier_exit_reason"] == "stop_ambiguous"
    assert row["barrier_ambiguous"]


def test_target_at_open_precedes_an_intraday_low_below_stop():
    frame = bars()
    frame.loc[frame.index[2], ["open", "high", "low", "close"]] = [130, 140, 80, 100]
    row = add_barrier_target(frame).iloc[0]
    assert row["y_barrier_5"] == 1
    assert row["barrier_exit_reason"] == "target_gap"
    assert not row["barrier_ambiguous"]


def test_timeout_is_not_a_target_success_even_when_profitable():
    frame = bars()
    frame.loc[frame.index[5], ["high", "close"]] = 105
    row = add_barrier_target(frame).iloc[0]
    assert row["y_barrier_5"] == 0
    assert row["barrier_exit_return"] == pytest.approx(0.05)
    assert row["barrier_exit_reason"] == "horizon"
    assert row["barrier_exit_date"] == frame.index[5]


def test_future_atr_changes_do_not_change_existing_signal_barriers():
    original = bars()
    original.loc[original.index[2], "high"] = 125
    altered = original.copy()
    altered.loc[altered.index[1:], "atr_14"] = 500
    columns = ["y_barrier_5", "barrier_exit_return", "barrier_exit_date", "barrier_exit_reason"]
    pd.testing.assert_series_equal(add_barrier_target(original).iloc[0][columns], add_barrier_target(altered).iloc[0][columns])


def test_incomplete_planned_window_is_missing_even_if_visible_bar_hits_target():
    frame = bars(4)
    frame.loc[frame.index[1], "high"] = 125
    result = add_barrier_target(frame)
    assert result["y_barrier_5"].isna().all()
    assert result["barrier_exit_return"].isna().all()
    assert result["barrier_exit_date"].isna().all()
    assert result["barrier_ambiguous"].isna().all()
    assert result["barrier_exit_reason"].eq("incomplete_horizon").all()


def test_boundary_anywhere_in_planned_window_excludes_early_target():
    frame = bars(10)
    frame["corporate_boundary"] = False
    frame.loc[frame.index[3], "corporate_boundary"] = True
    frame.loc[frame.index[1], "high"] = 125
    result = add_barrier_target(frame)
    assert pd.isna(result.iloc[0]["y_barrier_5"])
    assert result.iloc[0]["barrier_exit_reason"] == "corporate_boundary"
    assert pd.notna(result.iloc[3]["y_barrier_5"])


def test_known_warrant_boundary_is_excluded_without_explicit_flag():
    frame = bars(10, start="2025-10-01")
    result = add_barrier_target(frame)
    assert result.loc["2025-10-02", "barrier_exit_reason"] == "corporate_boundary"
    assert pd.isna(result.loc["2025-10-02", "y_barrier_5"])
    assert pd.notna(result.loc["2025-10-03", "y_barrier_5"])


@pytest.mark.parametrize("atr,reason", [(np.nan, "missing_atr"), (0, "missing_atr"), (100, "invalid_stop")])
def test_missing_or_invalid_atr_never_becomes_a_negative_label(atr, reason):
    frame = bars()
    frame.loc[frame.index[0], "atr_14"] = atr
    row = add_barrier_target(frame).iloc[0]
    assert pd.isna(row["y_barrier_5"])
    assert pd.isna(row["barrier_exit_return"])
    assert row["barrier_exit_reason"] == reason


def test_misaligned_purge_end_is_rejected():
    frame = bars()
    frame.loc[frame.index[0], "label_end_5"] = frame.index[4]
    with pytest.raises(ValueError, match="fifth following session"):
        add_barrier_target(frame)


def test_barrier_labels_match_single_trade_simulator_on_distinct_paths():
    frame = bars(18)
    rng = np.random.default_rng(7)
    frame["open"] = rng.uniform(90, 115, len(frame))
    frame["close"] = frame["open"] * rng.uniform(0.95, 1.05, len(frame))
    frame["high"] = frame[["open", "close"]].max(axis=1) + rng.uniform(1, 20, len(frame))
    frame["low"] = frame[["open", "close"]].min(axis=1) - rng.uniform(1, 12, len(frame))
    frame = add_targets(frame)
    labels = add_barrier_target(frame)
    for i in range(10):
        chunk = frame.iloc[i:i + 6]
        result = simulate_long_only(chunk, pd.Series(1.0, index=chunk.index[:1]), horizon=5,
                                    stop_atr=1, target_atr=2, atr=chunk["atr_14"], cost_bps=0)
        trade = result["trades"].iloc[0]
        assert labels.iloc[i]["barrier_exit_return"] == pytest.approx(trade["net_return"])
        assert labels.iloc[i]["barrier_exit_date"] == trade["exit_date"]
        assert labels.iloc[i]["barrier_exit_reason"] == trade["reason"]
        assert labels.iloc[i]["y_barrier_5"] == int(trade["reason"].startswith("target"))


def test_registry_is_fixed_finite_unique_and_returns_fresh_configurations():
    registry = rule_registry()
    assert len(registry) == 40
    assert len({c["id"] for c in registry}) == len({c["name"] for c in registry}) == 40
    assert Counter(c["family"] for c in registry) == {
        "rsi_reversion": 16, "bollinger_reversion": 8, "gap_reversal": 8, "volume_breakout": 8,
    }
    assert {c["horizon"] for c in registry} == {1, 3, 5}
    assert all(c["stop_atr"] == 1 and c["target_atr"] == 2 for c in registry if c["exit_profile"] == "atr5")
    registry[0]["rsi_max"] = 999
    assert rule_registry()[0]["rsi_max"] == 10


def test_rsi_threshold_and_ema_trend_gate_are_distinct():
    frame = bars(220)
    frame["rsi_2"] = 5.0
    unfiltered = config_for("rsi_reversion", rsi_period=2, rsi_max=10, trend_filter=False, exit_profile="fixed3")
    filtered = config_for("rsi_reversion", rsi_period=2, rsi_max=10, trend_filter=True, exit_profile="fixed3")
    assert rule_signal(frame, unfiltered).iloc[-1] == 1
    assert rule_signal(frame, filtered).iloc[-1] == 0
    frame.loc[frame.index[-1], ["high", "close"]] = 102
    assert rule_signal(frame, filtered).iloc[-1] == 1


def test_bollinger_signal_uses_prior_and_current_completed_closes_only():
    frame = bars(220)
    frame.loc[frame.index[-1], ["low", "close"]] = 50
    unfiltered = config_for("bollinger_reversion", z_max=-2, spy_trend_filter=False, exit_profile="fixed3")
    filtered = config_for("bollinger_reversion", z_max=-2, spy_trend_filter=True, exit_profile="fixed3")
    assert rule_signal(frame, unfiltered).iloc[-1] == 1
    assert rule_signal(frame, filtered).iloc[-1] == 0


def test_gap_rule_uses_observed_gap_and_intraday_recovery():
    frame = bars()
    frame.loc[frame.index[1], ["open", "high", "low", "close"]] = [97, 99, 96, 98]
    config = config_for("gap_reversal", gap_max=-0.02, exit_profile="fixed1")
    signal = rule_signal(frame, config)
    assert signal.iloc[0] == 0
    assert signal.iloc[1] == 1
    assert signal.iloc[2] == 0


def test_breakout_compression_excludes_the_signal_bar():
    frame = bars(70)
    frame.loc[frame.index[-6:-1], ["high", "low"]] = [100.1, 99.9]
    frame.loc[frame.index[-1], ["open", "high", "low", "close", "volume"]] = [100, 110, 90, 105, 2000]
    config = config_for("volume_breakout", lookback=55, volume_min=1.2, compression_max=0.75, exit_profile="fixed5")
    assert rule_signal(frame, config).iloc[-1] == 1


def test_all_rule_signals_are_invariant_to_appended_or_mutated_future_rows():
    frame = bars(300)
    t = np.arange(len(frame))
    frame["close"] = 100 + 0.04 * t + 5 * np.sin(t / 7)
    frame["open"] = frame["close"] * (1 + 0.03 * np.sin(t / 3))
    frame["high"] = frame[["open", "close"]].max(axis=1) + 1
    frame["low"] = frame[["open", "close"]].min(axis=1) - 1
    frame["spy_close"] = 400 + 0.2 * t
    altered = frame.copy()
    altered.loc[altered.index[250:], ["open", "high", "low", "close", "volume", "spy_close"]] *= 3
    for config in rule_registry():
        expected = rule_signal(frame, config).iloc[:250]
        pd.testing.assert_series_equal(expected, rule_signal(altered, config).iloc[:250])
        pd.testing.assert_series_equal(expected, rule_signal(frame.iloc[:250], config))


def test_evaluation_enters_next_open_and_preserves_costs():
    frame = bars()
    frame["gap_return1"] = 0.0
    frame["intraday_return1"] = 0.0
    frame.loc[frame.index[0], ["gap_return1", "intraday_return1"]] = [-0.03, 0.01]
    frame.loc[frame.index[1], ["open", "high", "low", "close"]] = [110, 121, 110, 121]
    config = config_for("gap_reversal", gap_max=-0.02, exit_profile="fixed1")
    result = evaluate_rule(frame, config, frame.index[0], frame.index[-1], cost_bps=10)
    trade = result["trades"].iloc[0]
    assert trade["entry_date"] == frame.index[1]
    assert trade["entry"] == pytest.approx(110.11)
    assert trade["exit"] == pytest.approx(120.879)
    assert result["metrics"]["rule_id"] == config["id"]
    assert result["metrics"]["round2_exploratory"]


def test_evaluation_excludes_outside_signals_and_incomplete_exit_windows():
    frame = bars()
    frame["gap_return1"] = -0.03
    frame["intraday_return1"] = 0.01
    config = config_for("gap_reversal", gap_max=-0.02, exit_profile="fixed3")
    result = evaluate_rule(frame, config, frame.index[2], frame.index[4], cost_bps=0)
    assert result["trades"].empty
    assert result["metrics"]["skipped_incomplete_horizon"] == 3


def test_none_rule_explicitly_holds_cash():
    frame = bars()
    result = evaluate_rule(frame, None, frame.index[0], frame.index[-1])
    assert result["trades"].empty
    assert result["metrics"]["policy_gate"] == "NO_TRADE"
    assert result["metrics"]["total_return"] == 0


def test_unknown_rule_is_rejected():
    with pytest.raises(ValueError, match="Unknown round-two"):
        rule_signal(bars(), {"family": "invented"})
