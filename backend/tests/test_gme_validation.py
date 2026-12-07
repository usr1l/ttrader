from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from app.research.gme import validation
from app.research.gme.features import FEATURE_SETS
from app.research.gme.validation import (
    Candidate, QuantileModel, Target, block_bootstrap, classification_metrics,
    eligible, fit_candidate, predict_up, purged_splits, quantile_metrics,
    select_classifier, training_before,
)


TARGET = Target("direction_5", "y_direction_5", 5)


def frame(rows: int = 440) -> pd.DataFrame:
    random = np.random.default_rng(711)
    dates = pd.bdate_range("2024-01-02", periods=rows, name="date")
    data = pd.DataFrame(random.normal(size=(rows, len(FEATURE_SETS["market"]))), index=dates, columns=FEATURE_SETS["market"])
    sessions = pd.Series(dates, index=dates)
    data["label_end_1"] = sessions.shift(-1)
    data["label_end_5"] = sessions.shift(-5)
    data["y_direction_5"] = random.integers(0, 2, rows).astype(float)
    data["return_close_5"] = random.normal(0, 0.1, rows)
    data.loc[dates[-5:], ["y_direction_5", "return_close_5"]] = np.nan
    return data


def test_purge_uses_actual_label_end_with_irregular_missing_sessions() -> None:
    data = eligible(frame(), TARGET).drop(index=frame().index[[14, 65, 101, 200]])
    first_validation_position = len(data) - 3 * 63
    first_boundary = data.index[first_validation_position]
    # An unusually long label must be purged even far from the row boundary.
    data.loc[data.index[10], "label_end_5"] = data.index[-1]
    data.loc[data.index[20], "label_end_5"] = first_boundary
    folds = list(purged_splits(data, 5))
    assert len(folds) == 3
    for train, test in folds:
        assert np.all(train < test[0])
        assert (data.iloc[train].label_end_5 < data.index[test[0]]).all()
        assert 10 not in train
    assert 20 not in folds[0][0]
    assert len(folds[0][1]) == 63


def test_training_before_excludes_signal_and_outcome_at_final_boundary() -> None:
    data = frame(620)
    boundary = pd.Timestamp("2026-01-01")
    original = training_before(data, TARGET, boundary)
    assert (original.index < boundary).all()
    assert (original.label_end_5 < boundary).all()
    assert (data.loc[data.index < boundary, "label_end_5"] >= boundary).any()
    assert data.loc[data.label_end_5 >= boundary].index.intersection(original.index).empty


def test_imputer_and_scaler_fit_only_training_rows() -> None:
    data = eligible(frame(), TARGET)
    training, later = data.iloc[:300].copy(), data.iloc[300:].copy()
    training.loc[training.index[::3], "vix_level"] = np.nan
    candidate = Candidate("test_market", "logit", "market", strength=0.1)
    model, used = fit_candidate(candidate, training, TARGET)
    imputer = model.named_steps["simpleimputer"]
    scaler = model.named_steps["standardscaler"]
    vix_position = FEATURE_SETS["market"].index("vix_level")
    assert imputer.statistics_[vix_position] == pytest.approx(used.vix_level.median())
    imputed_training = imputer.transform(used[FEATURE_SETS["market"]])
    np.testing.assert_allclose(scaler.mean_, imputed_training.mean(axis=0))
    imputer_before, scaler_before = imputer.statistics_.copy(), scaler.mean_.copy()
    later.loc[:, FEATURE_SETS["market"]] = 1e9
    predict_up(model, later[FEATURE_SETS["market"]])
    np.testing.assert_array_equal(imputer.statistics_, imputer_before)
    np.testing.assert_array_equal(scaler.mean_, scaler_before)


def test_final_period_mutations_cannot_change_selection_or_fit(monkeypatch) -> None:
    monkeypatch.setattr(validation, "candidates", lambda: [Candidate("prior", "dummy"), Candidate("logit", "logit", "market", 0.1)])
    original = frame(620)
    altered = original.copy()
    boundary = pd.Timestamp("2026-01-01")
    final_mask = altered.index >= boundary
    altered.loc[final_mask, FEATURE_SETS["market"]] *= 1e6
    altered.loc[final_mask, TARGET.column] = 1 - altered.loc[final_mask, TARGET.column]
    altered.loc[final_mask, "return_close_5"] = 999
    train_a = training_before(original, TARGET, boundary)
    train_b = training_before(altered, TARGET, boundary)
    assert_frame_equal(train_a, train_b)
    choice_a, trials_a, scores_a = select_classifier(train_a, TARGET, block="frozen")
    choice_b, trials_b, scores_b = select_classifier(train_b, TARGET, block="frozen")
    assert choice_a == choice_b
    assert_frame_equal(trials_a, trials_b)
    assert_frame_equal(scores_a, scores_b)
    fitted_a, _ = fit_candidate(choice_a, train_a, TARGET)
    fitted_b, _ = fit_candidate(choice_b, train_b, TARGET)
    probe = train_a.iloc[-15:][FEATURE_SETS[choice_a.features]]
    np.testing.assert_array_equal(predict_up(fitted_a, probe), predict_up(fitted_b, probe))


def test_local_and_market_candidates_share_target_row_universe(monkeypatch) -> None:
    data = frame()
    data.loc[data.index[50], FEATURE_SETS["local"][0]] = np.nan
    data.loc[data.index[80], "vix_level"] = np.nan
    universe = eligible(data, TARGET)
    assert data.index[50] not in universe.index
    assert data.index[80] in universe.index
    monkeypatch.setattr(validation, "candidates", lambda: [Candidate("local", "logit", "local"), Candidate("market", "logit", "market")])
    _, trials, _ = select_classifier(universe, TARGET, block="same-universe")
    for _, rows in trials.groupby("fold"):
        assert rows["n"].nunique() == 1
        assert rows.train_n.nunique() == 1
        assert rows.validation_start.nunique() == 1
        assert rows.validation_end.nunique() == 1


@pytest.mark.parametrize("constant", [0, 1])
def test_one_class_training_predicts_exact_constant(constant: int) -> None:
    training = eligible(frame(), TARGET).iloc[:150].copy()
    training[TARGET.column] = constant
    candidate = Candidate("single_class_logit", "logit", "market")
    model, _ = fit_candidate(candidate, training, TARGET)
    prediction = predict_up(model, training[FEATURE_SETS["market"]].iloc[:9])
    np.testing.assert_array_equal(prediction, np.full(9, constant))
    metrics = classification_metrics(np.full(9, constant), prediction)
    assert metrics["accuracy"] == 1
    assert metrics["brier"] == 0
    assert metrics["roc_auc"] is None


def test_classification_metrics_match_known_confusion_matrix_and_brier() -> None:
    metrics = classification_metrics([1, 0, 1, 0], [0.8, 0.6, 0.4, 0.1])
    assert metrics["accuracy"] == 0.5
    assert metrics["balanced_accuracy"] == 0.5
    assert metrics["brier"] == pytest.approx(0.1925)
    assert metrics["roc_auc"] == 0.75
    assert metrics["tp"] == metrics["tn"] == metrics["fp"] == metrics["fn"] == 1
    assert metrics["precision_up"] == metrics["recall_up"] == 0.5
    assert classification_metrics([], []) == {"n": 0}


class ConstantRegressor:
    def __init__(self, value: float):
        self.value = value

    def fit(self, x, y):
        return self

    def predict(self, x):
        return np.full(len(x), self.value)


def test_crossed_quantiles_sort_without_outcome_information() -> None:
    model = QuantileModel("local")
    model.models = [ConstantRegressor(0.3), ConstantRegressor(-0.1), ConstantRegressor(0.1)]
    data = frame(10)
    predictions, crossings = model.predict(data)
    assert crossings == 10
    np.testing.assert_allclose(predictions, np.tile([-0.1, 0.1, 0.3], (10, 1)))
    data["return_close_5"] = 999
    changed, _ = model.predict(data)
    np.testing.assert_array_equal(predictions, changed)


def test_empirical_quantiles_use_only_trailing_training_values() -> None:
    training = frame(300)
    training["return_close_5"] = np.arange(300, dtype=float)
    model = QuantileModel("empirical").fit(training, "return_close_5")
    forecast, crossings = model.predict(frame(3))
    expected = np.quantile(np.arange(48, 300, dtype=float), [0.1, 0.5, 0.9])
    np.testing.assert_allclose(forecast, np.tile(expected, (3, 1)))
    assert crossings == 0


def test_quantile_refit_resets_models_and_empirical_state(monkeypatch) -> None:
    monkeypatch.setattr(validation, "make_pipeline", lambda *steps: ConstantRegressor(steps[-1].quantile))
    training = eligible(frame(), TARGET)
    model = QuantileModel("local")
    model.fit(training, "return_close_5")
    assert len(model.models) == 3
    model.fit(training.iloc[100:], "return_close_5")
    assert len(model.models) == 3
    model.empirical = np.asarray([-99, 0, 99])
    model.fit(training, "return_close_5")
    assert model.empirical is None
    assert model.predict(training.iloc[:2])[0].shape == (2, 3)


def test_quantile_metrics_report_width_coverage_and_pinball() -> None:
    prediction = np.tile([-0.1, 0, 0.1], (3, 1))
    metrics = quantile_metrics([-0.2, 0, 0.2], prediction)
    assert metrics["coverage_80"] == pytest.approx(1 / 3)
    assert metrics["mean_width"] == pytest.approx(0.2)
    assert metrics["mae"] == pytest.approx(0.4 / 3)
    assert metrics["pinball"] == pytest.approx(0.46 / 9)
    assert metrics["below_lower"] == metrics["above_upper"] == pytest.approx(1 / 3)


def test_block_bootstrap_seed_reproduces_interval_and_handles_constants() -> None:
    values = np.r_[np.zeros(30), np.ones(40), np.full(30, 0.5)]
    first = block_bootstrap(values, block=10, samples=300)
    second = block_bootstrap(values, block=10, samples=300)
    assert first == second
    assert 0 <= first[0] < first[1] <= 1
    assert block_bootstrap(np.ones(5), block=20, samples=40) == (1.0, 1.0)
    assert all(np.isnan(value) for value in block_bootstrap(np.asarray([np.nan])))
