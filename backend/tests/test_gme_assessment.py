from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.research.gme.assessment import ratio_interval, score_predictions
from app.research.gme.validation import block_bootstrap, quantile_metrics


def _predictions(n=60, horizon=1, target="direction_1") -> pd.DataFrame:
    dates = pd.bdate_range("2024-01-02", periods=n + horizon)
    actual = np.arange(n) % 2
    return pd.DataFrame({
        "date": dates[:n], "label_end": dates[horizon:], "target": target,
        "horizon": horizon, "actual": actual,
        "probability": np.where(actual, 0.9, 0.1),
        "baseline_probability": 0.5, "momentum": np.arange(n) % 2,
    })


def test_paired_accuracy_and_brier_gain_signs_favor_the_better_model():
    frame = _predictions()
    metrics, _, _, _ = score_predictions(frame, "synthetic")
    selected = next(row for row in metrics if row["model"] == "selected")
    baseline = next(row for row in metrics if row["model"] == "training_prevalence")
    assert selected["accuracy"] == 1
    assert baseline["accuracy"] == 0.5
    assert selected["accuracy_gain_vs_prevalence"] == pytest.approx(0.5)
    assert selected["brier_gain_vs_prevalence"] == pytest.approx(0.25 - 0.01)
    assert selected["brier_gain_95_block_interval"] == pytest.approx([0.24, 0.24])
    frame["probability"] = 1 - frame["probability"]
    metrics, _, _, _ = score_predictions(frame, "synthetic")
    selected = next(row for row in metrics if row["model"] == "selected")
    assert selected["accuracy_gain_vs_prevalence"] == pytest.approx(-0.5)
    assert selected["brier_gain_vs_prevalence"] == pytest.approx(0.25 - 0.81)


def test_selective_accuracy_keeps_abstention_coverage_and_both_directions():
    frame = _predictions(80)
    frame["probability"] = np.repeat([0.9, 0.1, 0.6, 0.4], 20)
    frame["actual"] = (frame["probability"] >= 0.5).astype(int)
    _, coverage, _, _ = score_predictions(frame, "synthetic")
    row = next(row for row in coverage if row["threshold"] == 0.8)
    assert row["n"] == 80
    assert row["selected_n"] == 40
    assert row["coverage"] == 0.5
    assert row["accuracy"] == 1
    assert row["positive_predictions"] == 20
    assert row["negative_predictions"] == 20
    assert row["positive_precision"] == 1


def test_pop_abstention_accuracy_can_be_all_negative_predictions():
    frame = _predictions(60, horizon=5, target="pop_5")
    frame["actual"] = 0
    frame["probability"] = 0.05
    _, coverage, _, _ = score_predictions(frame, "synthetic")
    row = next(row for row in coverage if row["threshold"] == 0.9)
    assert row["accuracy"] == 1
    assert row["coverage"] == 1
    assert row["positive_predictions"] == 0
    assert row["positive_precision"] is None
    assert row["negative_predictions"] == 60


def test_ratio_bootstrap_preserves_spacing_of_abstained_sessions():
    outcomes = np.r_[np.ones(25), np.zeros(25)]
    clustered_denominator = np.r_[np.ones(50), np.zeros(50)]
    clustered_numerator = np.r_[outcomes, np.zeros(50)]
    spaced_denominator = np.tile([1.0, 0.0], 50)
    spaced_numerator = np.zeros(100)
    spaced_numerator[::2] = outcomes
    clustered = ratio_interval(clustered_numerator, clustered_denominator)
    spaced = ratio_interval(spaced_numerator, spaced_denominator)
    assert clustered != spaced
    assert 0 <= clustered[0] <= clustered[1] <= 1
    assert 0 <= spaced[0] <= spaced[1] <= 1


def test_ratio_without_abstention_matches_mean_bootstrap():
    values = np.tile([1.0, 0.0, 1.0], 30)
    assert ratio_interval(values, np.ones(len(values))) == pytest.approx(block_bootstrap(values))
    assert ratio_interval(np.zeros(80), np.zeros(80)) == [None, None]
    assert ratio_interval(np.array([]), np.array([])) == [None, None]


def test_small_perfect_sample_has_degenerate_descriptive_interval():
    # This records a limitation of empirical resampling, not a guarantee that
    # the next prediction succeeds. Reports must retain the selected count.
    denominator = np.zeros(60)
    denominator[30] = 1
    assert ratio_interval(denominator, denominator) == [1, 1]


def test_nonoverlapping_forecasts_allow_new_signal_at_previous_exit_close():
    frame = _predictions(30, horizon=5, target="direction_5")
    frame["actual"] = (np.arange(30) % 5 == 0).astype(int)
    frame["probability"] = 0.9
    # Retain nonsequential original row indexes and deliberately shuffle input.
    frame.index = np.arange(30) * 3
    frame = frame.sample(frac=1, random_state=7)
    _, _, _, nonoverlap = score_predictions(frame, "synthetic")
    assert len(nonoverlap) == 5
    assert [row["n"] for row in nonoverlap] == [6] * 5
    assert [row["accuracy"] for row in nonoverlap] == [1, 0, 0, 0, 0]


def test_nonoverlap_follows_actual_end_dates_across_missing_signal_sessions():
    frame = _predictions(30, horizon=5, target="direction_5")
    frame["probability"] = 0.9
    frame["actual"] = 0
    frame.loc[[0, 6, 11, 16, 21, 26], "actual"] = 1
    frame = frame.drop(index=5)
    _, _, _, nonoverlap = score_predictions(frame, "synthetic")
    # The second available signal at/after the first end is session six, so
    # subsequent disjoint windows begin 11, 16, 21 and 26, not every fifth row.
    assert nonoverlap[0]["n"] == 6
    assert nonoverlap[0]["accuracy"] == 1


def test_quantile_coverage_scores_terminal_values_against_nominal_bounds():
    actual = np.array([-0.2, 0, 0.2])
    predicted = np.tile([-0.1, 0, 0.1], (3, 1))
    metrics = quantile_metrics(actual, predicted)
    assert metrics["coverage_80"] == pytest.approx(1 / 3)
    assert metrics["below_lower"] == pytest.approx(1 / 3)
    assert metrics["above_upper"] == pytest.approx(1 / 3)
    assert metrics["mean_width"] == pytest.approx(0.2)
    assert metrics["mae"] == pytest.approx(0.4 / 3)
