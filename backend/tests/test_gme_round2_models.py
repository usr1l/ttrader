from __future__ import annotations

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from app.research.gme.round2 import models
from app.research.gme.round2.features import FEATURE_SETS
from app.research.gme.validation import Target


TARGET = Target("synthetic", "label", 5)


def training(rows: int = 450) -> pd.DataFrame:
    rng = np.random.default_rng(41)
    dates = pd.bdate_range("2020-01-02", periods=rows+5)
    frame = pd.DataFrame(rng.normal(size=(rows, len(FEATURE_SETS["all"]))),
                         columns=FEATURE_SETS["all"], index=dates[:rows])
    frame.index.name = "date"
    frame["label"] = (frame["return_1"] + rng.normal(size=rows)*.4 > 0).astype(int)
    frame["label_end_5"] = dates[5:rows+5]
    return frame


def test_registry_has_42_unique_declared_candidates_and_ablation_pairs() -> None:
    configs = models.registry()
    assert len(configs) == len({item.name for item in configs}) == 42
    assert len(FEATURE_SETS) == 8
    assert {config.window for config in configs} == {63, 126, 252, 504}
    assert {config.feature_set for config in configs} == set(FEATURE_SETS)
    for feature_set in FEATURE_SETS:
        for window in (252, 504):
            pair = [config for config in configs if config.family == "logit" and config.feature_set == feature_set
                    and config.c == .1 and config.window == window and config.half_life is None]
            assert len(pair) == 1
    assert len([config for config in configs if config.half_life == 126]) == 3
    serialized = models.serialize_registry()
    assert serialized["selectors"] == ["brier", "accuracy"]
    assert "previously inspected" in serialized["status"]


def test_window_truncates_training_and_changes_historical_prevalence() -> None:
    frame = training(150)
    frame["label"] = 0
    frame.iloc[-30:, frame.columns.get_loc("label")] = 1
    short = models.Experiment("short", "dummy", window=63)
    long = replace(short, name="long", window=126)
    short_model, short_used = models.fit(short, frame, TARGET)
    long_model, long_used = models.fit(long, frame, TARGET)
    assert short_used.index.equals(frame.tail(63).index)
    assert long_used.index.equals(frame.tail(126).index)
    assert models.predict(short_model, frame.iloc[:2], short) == pytest.approx([30/63]*2)
    assert models.predict(long_model, frame.iloc[:2], long) == pytest.approx([30/126]*2)


def test_weighted_prevalence_matches_exact_half_life_weights() -> None:
    frame = training(20)
    frame["label"] = 0
    frame.iloc[-3:, frame.columns.get_loc("label")] = 1
    config = models.Experiment("weighted", "dummy", window=8, half_life=2)
    model, used = models.fit(config, frame, TARGET)
    weights = 2**(-np.arange(7, -1, -1)/2)
    expected = np.average(used["label"], weights=weights)
    prediction = models.predict(model, frame.iloc[:3], config)
    assert prediction == pytest.approx([expected]*3)
    assert expected > used["label"].mean()


@pytest.mark.parametrize("family", ["dummy", "logit", "hist", "knn"])
@pytest.mark.parametrize("label", [0, 1])
def test_one_class_fallback_is_safe_for_every_family(family: str, label: int) -> None:
    frame = training(90)
    frame["label"] = label
    config = models.Experiment("single", family, window=63, neighbors=75)
    model, _ = models.fit(config, frame, TARGET)
    assert models.predict(model, frame.iloc[-6:], config) == pytest.approx(np.full(6, label))


@pytest.mark.parametrize("family", ["dummy", "logit", "hist", "knn"])
def test_two_class_predictions_are_finite_probabilities(family: str) -> None:
    frame = training(200)
    config = models.Experiment("bounded", family, window=126, neighbors=25)
    model, _ = models.fit(config, frame.iloc[:170], TARGET)
    probability = models.predict(model, frame.iloc[170:], config)
    assert len(probability) == 30
    assert np.isfinite(probability).all()
    assert ((probability >= 0) & (probability <= 1)).all()


@pytest.mark.parametrize("family", ["logit", "knn"])
def test_imputer_and_scaler_use_training_only(family: str) -> None:
    frame = training(220)
    frame.iloc[60, frame.columns.get_loc("return_1")] = np.nan
    config = models.Experiment("transform", family, window=126)
    model, used = models.fit(config, frame.iloc[:180], TARGET)
    columns = FEATURE_SETS[config.feature_set]
    imputed = used[columns].fillna(used[columns].median()).to_numpy()
    assert model.named_steps["simpleimputer"].statistics_ == pytest.approx(used[columns].median().to_numpy())
    assert model.named_steps["standardscaler"].mean_ == pytest.approx(imputed.mean(axis=0))
    before_mean = model.named_steps["standardscaler"].mean_.copy()
    reference_prediction = models.predict(model, frame.iloc[180:185], config)
    changed = frame.iloc[185:].copy()
    changed[columns] *= 1e6
    models.predict(model, changed, config)
    assert np.array_equal(before_mean, model.named_steps["standardscaler"].mean_)
    assert models.predict(model, frame.iloc[180:185], config) == pytest.approx(reference_prediction)


def test_decay_changes_logistic_fit_under_a_known_regime_shift() -> None:
    frame = training(300)
    frame["label"] = (frame.return_1 > 0).astype(int)
    frame.loc[frame.index[-50:], "label"] = 1-frame.loc[frame.index[-50:], "label"]
    plain = models.Experiment("plain", "logit", window=300, c=1)
    decayed = replace(plain, name="decayed", half_life=10)
    plain_model, _ = models.fit(plain, frame, TARGET)
    decayed_model, _ = models.fit(decayed, frame, TARGET)
    assert plain_model.steps[-1][1].coef_[0, 0] > 0
    assert decayed_model.steps[-1][1].coef_[0, 0] < 0


def test_selection_purges_actual_label_ends_and_resolves_ties_by_registry_order(monkeypatch) -> None:
    frame = training().drop(training().index[[11, 33, 70]])
    forbidden = frame.index[230]
    frame.loc[forbidden, "label_end_5"] = pd.Timestamp("2030-01-01")
    configs = [models.Experiment("first", "dummy"), models.Experiment("second", "dummy")]
    monkeypatch.setattr(models, "registry", lambda: configs)
    original_fit = models.fit

    def checked_fit(config, train, target):
        assert forbidden not in train.index
        return original_fit(config, train, target)

    monkeypatch.setattr(models, "fit", checked_fit)
    names, trials = models.select(frame, TARGET, "synthetic")
    assert names == {"brier": "first", "accuracy": "first"}
    assert len(trials) == 6
    assert (trials.last_train_label < trials.test_start).all()


def test_accuracy_and_brier_selectors_can_choose_different_candidates(monkeypatch) -> None:
    frame = training()
    configs = [models.Experiment("accuracy_winner", "dummy"), models.Experiment("brier_winner", "dummy")]
    monkeypatch.setattr(models, "registry", lambda: configs)
    monkeypatch.setattr(models, "fit", lambda config, train, target: (config, train))

    def controlled_prediction(model, test, config):
        y = test["label"].to_numpy()
        if config.name == "accuracy_winner":
            p = np.where(y == 1, .51, .49)
            p[::4] = np.where(y[::4] == 1, .01, .99)
        else:
            p = np.where(y == 1, .6, .4)
            p[::2] = 1-p[::2]
        return p

    monkeypatch.setattr(models, "predict", controlled_prediction)
    names, trials = models.select(frame, TARGET, "synthetic")
    assert names["accuracy"] == "accuracy_winner"
    assert names["brier"] == "brier_winner"
    ranking = trials.groupby("candidate")[["accuracy", "brier"]].mean()
    assert ranking.loc["accuracy_winner", "accuracy"] > ranking.loc["brier_winner", "accuracy"]
    assert ranking.loc["accuracy_winner", "brier"] > ranking.loc["brier_winner", "brier"]
