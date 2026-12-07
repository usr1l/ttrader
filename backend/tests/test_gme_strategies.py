from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.research.gme.strategies import (
    evaluate_policy, evaluate_rules, rule_registry, rule_signal, select_rule, select_threshold,
)


def _frame(rows=210, start="2024-01-02") -> pd.DataFrame:
    dates = pd.bdate_range(start, periods=rows)
    frame = pd.DataFrame({
        "open": 100.0, "high": 101.0, "low": 100.0, "close": 101.0,
        "volume": 100.0, "atr_14": 1.0, "corporate_boundary": False,
        "breakout_distance_20": 0.01, "relative_volume_20": 2.0,
        "ema20_distance": 0.01, "ema50_distance": 0.02,
        "rsi_14": 20.0, "return_5": -0.3,
        "y_direction_1": 1.0, "y_pop_5": 0.0,
    }, index=dates)
    series = pd.Series(dates, index=dates)
    frame["label_end_1"] = series.shift(-1)
    frame["label_end_5"] = series.shift(-5)
    return frame


def test_registry_is_fixed_unique_and_independent_between_calls():
    registry = rule_registry()
    assert len(registry) == len({c["name"] for c in registry}) == 16
    assert {c["horizon"] for c in registry} == {5}
    assert sum(c["stop_atr"] is not None for c in registry) == 8
    registry[0]["volume_min"] = 999
    assert rule_registry()[0]["volume_min"] == 1.0


def test_breakout_strict_price_and_inclusive_volume_rules():
    frame = _frame(3)
    frame["breakout_distance_20"] = [0, 0.1, 0.1]
    frame["relative_volume_20"] = [2, 1.5, 1.49]
    config = next(c for c in rule_registry() if c.get("volume_min") == 1.5)
    assert rule_signal(frame, config).tolist() == [0, 1, 0]


def test_pullback_ema_order_and_strict_rsi():
    frame = _frame(4)
    frame["ema20_distance"] = [0.01, 0.03, 0.01, -0.03]
    frame["ema50_distance"] = [0.02, 0.02, 0.02, -0.02]
    frame["rsi_14"] = [39, 39, 40, 39]
    config = next(c for c in rule_registry() if c["family"] == "pullback")
    assert rule_signal(frame, config).tolist() == [1, 0, 0, 0]


def test_reversal_strict_thresholds_and_missing_features():
    frame = _frame(4)
    frame["return_5"] = [-0.1, -0.11, -0.11, np.nan]
    frame["rsi_14"] = [29, 29, 30, 20]
    config = next(c for c in rule_registry() if c["family"] == "reversal")
    assert rule_signal(frame, config).tolist() == [0, 1, 0, 0]


def test_future_rows_cannot_change_earlier_rule_signals():
    frame = _frame(20)
    changed = frame.copy()
    changed.loc[frame.index[10]:, changed.select_dtypes(include=np.number).columns] = 0.0
    for config in rule_registry():
        pd.testing.assert_series_equal(
            rule_signal(frame, config).iloc[:10], rule_signal(changed, config).iloc[:10],
        )


def test_policy_requires_signal_inside_period_and_never_exits_after_end():
    frame = _frame(12)
    predictions = pd.Series(0.8, index=frame.index)
    result = evaluate_policy(frame, predictions, 5, 0.5, frame.index[3], frame.index[9])
    assert len(result["trades"]) == 1
    trade = result["trades"].iloc[0]
    assert trade["signal_date"] == frame.index[3]
    assert trade["entry_date"] == frame.index[4]
    assert trade["exit_date"] == frame.index[8]
    assert result["equity"]["date"].max() == frame.index[9]


def test_disabled_policy_returns_cash_with_explicit_gate():
    frame = _frame(12)
    predictions = pd.Series(1.0, index=frame.index)
    result = evaluate_policy(frame, predictions, 1, None, frame.index[0], frame.index[-1])
    assert result["trades"].empty
    assert result["metrics"]["policy_gate"] == "NO_TRADE"
    assert result["metrics"]["total_return"] == 0
    assert result["metrics"]["signal_coverage"] == 0
    assert result["metrics"]["source_prediction_count"] == len(frame)


def test_rule_selection_keeps_all_trials_and_breaks_ties_by_registry_order():
    frame = _frame()
    summary, details = evaluate_rules(frame, frame.index[0], frame.index[-1])
    assert len(summary) == 16
    assert summary["gate_passed"].all()
    assert summary["selected"].sum() == 1
    assert select_rule(summary)["name"] == rule_registry()[0]["name"]
    assert select_rule(summary.iloc[::-1])["name"] == rule_registry()[0]["name"]
    assert len(details) == 16


def test_multiyear_gate_rejects_sparse_calendar_year():
    frame = _frame(start="2024-12-30")
    summary, details = evaluate_rules(frame, frame.index[0], frame.index[-1])
    assert (summary["trades"] >= 30).all()
    assert not summary["gate_passed"].any()
    assert select_rule(summary) is None
    assert summary["gate_reasons"].str.contains("fewer_than_5_trades_in_a_calendar_year").all()


def test_threshold_selection_uses_declared_grid_and_retains_failed_trials():
    frame = _frame()
    predictions = pd.Series(0.6, index=frame.index)
    selected, trials, details = select_threshold(
        frame, predictions, "direction_1", 1, frame.index[0], frame.index[-1],
    )
    assert selected == 0.5
    assert trials["threshold"].tolist() == [0.5, 0.55, 0.6, 0.65, 0.7, 0.8, 0.9]
    assert trials["gate_passed"].tolist() == [True, True, True, False, False, False, False]
    assert trials.iloc[0]["selected_label_accuracy"] == 1
    assert trials.iloc[0]["selected_label_coverage"] == 1
    assert len(details) == 7


def test_pop_threshold_grid_and_trade_win_rate_differ_from_target_accuracy():
    frame = _frame()
    predictions = pd.Series(0.3, index=frame.index)
    selected, trials, _ = select_threshold(
        frame, predictions, "pop_5", 5, frame.index[0], frame.index[-1],
    )
    assert selected == 0.1
    assert trials["threshold"].tolist() == [0.1, 0.2, 0.3, 0.4, 0.5]
    assert trials.iloc[0]["selected_label_accuracy"] == 0
    assert trials.iloc[0]["win_rate"] == 1


def test_later_test_values_do_not_change_development_selection():
    frame = _frame(300)
    predictions = pd.Series(0.6, index=frame.index)
    end = frame.index[209]
    selected, trials, _ = select_threshold(frame, predictions, "direction_1", 1, frame.index[0], end)
    changed = frame.copy()
    changed.loc[frame.index[210]:, ["open", "high", "low", "close"]] *= 100
    changed.loc[frame.index[210]:, "y_direction_1"] = 0
    altered = predictions.copy()
    altered.loc[frame.index[210]:] = 0
    selected_changed, trials_changed, _ = select_threshold(
        changed, altered, "direction_1", 1, frame.index[0], end,
    )
    assert selected_changed == selected
    pd.testing.assert_frame_equal(trials_changed, trials)


def test_no_gate_passes_returns_none_and_explicit_failure():
    frame = _frame(20)
    selected, trials, details = select_threshold(
        frame, pd.Series(0.6, index=frame.index), "direction_1", 1, frame.index[0], frame.index[-1],
    )
    assert selected is None
    assert not trials["selected"].any()
    assert len(details) == 7
    assert trials["gate_reasons"].str.contains("fewer_than_30_trades").all()


def test_frozen_configuration_horizon_cannot_change_silently():
    frame = _frame(20)
    with pytest.raises(ValueError, match="horizon"):
        evaluate_policy(
            frame, pd.Series(1.0, index=frame.index), 1, 0.5,
            frame.index[0], frame.index[-1], config=rule_registry()[0],
        )
