from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.research.gme import study
from app.research.gme.data import sha256_file
from app.research.gme.features import add_targets, build_features
from app.research.gme.validation import Candidate, Target


def research_directory(tmp_path: Path) -> Path:
    root = tmp_path / "research" / "gme"
    (root / "data" / "processed").mkdir(parents=True)
    (root / "PROTOCOL.md").write_text("Fixed synthetic test protocol.\n")
    (root / "data" / "processed" / "GME.csv").write_text("date,close\n2025-12-30,20\n")
    return root


def test_freeze_refuses_changed_development_data_before_loading_frame(tmp_path, monkeypatch) -> None:
    root = research_directory(tmp_path)
    development = root / "development"
    for i in range(12):
        block = development / "blocks" / str(i)
        block.mkdir(parents=True)
        (block / "complete.json").write_text("{}")
    (development / "run_metadata.json").write_text(json.dumps({"fingerprints": study.fingerprints(root)}))
    (root / "data" / "processed" / "GME.csv").write_text("changed source\n")
    monkeypatch.setattr(study, "load_frame", lambda _: pytest.fail("Changed data must be rejected before loading"))
    with pytest.raises(RuntimeError, match="source/data changed"):
        study.freeze(root)
    assert not (root / "freeze.json").exists()
    assert not (root / "frozen_models.pkl").exists()


@pytest.mark.parametrize("changed", ["data", "model"])
def test_final_guard_refuses_changed_data_or_model_without_opening_test(tmp_path, monkeypatch, changed: str) -> None:
    root = research_directory(tmp_path)
    model_path = root / "frozen_models.pkl"
    model_path.write_bytes(b"synthetic invalid pickle never loaded")
    (root / "freeze.json").write_text(json.dumps({"fingerprints": study.fingerprints(root), "model_sha256": sha256_file(model_path)}))
    if changed == "data":
        (root / "data" / "processed" / "GME.csv").write_text("changed source\n")
    else:
        model_path.write_bytes(b"changed model")
    monkeypatch.setattr(study.pickle, "load", lambda _: pytest.fail("Fingerprint rejection must precede unpickling"))
    monkeypatch.setattr(study, "load_frame", lambda _: pytest.fail("Fingerprint rejection must precede final data loading"))
    with pytest.raises(RuntimeError, match="final evaluation refused"):
        study.final_test(root)
    assert not (root / "final").exists()


def test_final_guard_refuses_overwrite_of_existing_evaluation(tmp_path) -> None:
    root = research_directory(tmp_path)
    (root / "final").mkdir()
    evidence = root / "final" / "opened.json"
    evidence.write_text("existing evidence")
    with pytest.raises(RuntimeError, match="do not overwrite"):
        study.final_test(root)
    assert evidence.read_text() == "existing evidence"


class FixedClassifier:
    classes_ = np.asarray([0, 1])

    def __init__(self, **kwargs):
        pass

    def fit(self, x, y):
        assert np.isin(np.asarray(y), [0, 1]).all(), "Forbidden final-period sentinel reached fitting"
        return self

    def predict_proba(self, x):
        return np.tile([0.4, 0.6], (len(x), 1))


class FixedQuantiles:
    def __init__(self, features):
        self.features = features

    def fit(self, training, column):
        horizon = int(column.rsplit("_", 1)[-1])
        assert (training[f"label_end_{horizon}"] < pd.Timestamp("2026-01-01")).all()
        assert not (training[column] == 999).any(), "Forbidden final-period sentinel reached quantile fitting"
        return self

    def predict(self, test):
        assert (test.index < pd.Timestamp("2026-01-01")).all()
        return np.tile([-0.1, 0, 0.1], (len(test), 1)), 0


def test_development_never_fits_or_scores_final_period_outcomes(tmp_path, monkeypatch) -> None:
    root = research_directory(tmp_path)
    dates = pd.bdate_range("2019-01-02", "2026-02-10", name="date")
    close = 20 + np.arange(len(dates)) / 1000 + np.sin(np.arange(len(dates)) / 7)
    raw = pd.DataFrame({"open": close - 0.05, "high": close + 0.3, "low": close - 0.3, "close": close, "volume": 1000 + np.arange(len(dates)), "spy_close": 400 + np.arange(len(dates)) / 10, "vix_close": 20 + np.cos(np.arange(len(dates)) / 13)}, index=dates)
    frame = add_targets(build_features(raw)).loc["2020-11-05":]
    boundary = pd.Timestamp("2026-01-01")
    targets = (Target("direction_1", "y_direction_1", 1), Target("direction_5", "y_direction_5", 5))
    for target in targets:
        # Include December signal rows whose outcome crosses into January.
        forbidden = (frame[f"label_end_{target.horizon}"] >= boundary) | (frame.index >= boundary)
        frame.loc[forbidden, target.column] = 999
        frame.loc[forbidden, f"return_close_{target.horizon}"] = 999
    candidate = Candidate("synthetic_prior", "dummy")
    observed_blocks: list[str] = []

    def select(training, target, *, block):
        observed_blocks.append(block)
        assert (training[f"label_end_{target.horizon}"] < pd.Timestamp(block)).all()
        assert not (training[target.column] == 999).any()
        return candidate, pd.DataFrame({"block": [block], "brier": [0.25]}), pd.DataFrame({"candidate": [candidate.name], "brier": [0.25]})

    def fitted(candidate, training, target):
        model = FixedClassifier().fit(training, training[target.column])
        assert (training[f"label_end_{target.horizon}"] < boundary).all()
        return model, training

    real_metrics = study.classification_metrics

    def metrics(y, probability):
        assert np.isin(np.asarray(y), [0, 1]).all(), "Forbidden final-period sentinel reached scoring"
        return real_metrics(y, probability)

    monkeypatch.setattr(study, "load_frame", lambda _: frame.copy())
    monkeypatch.setattr(study, "TARGETS", targets)
    monkeypatch.setattr(study, "candidates", lambda: [candidate])
    monkeypatch.setattr(study, "select_classifier", select)
    monkeypatch.setattr(study, "fit_candidate", fitted)
    monkeypatch.setattr(study, "classification_metrics", metrics)
    monkeypatch.setattr(study, "QuantileModel", FixedQuantiles)
    monkeypatch.setattr(study, "DecisionTreeClassifier", FixedClassifier)
    monkeypatch.setattr(study, "select_quantiles", lambda training, horizon, *, block: ("empirical", pd.DataFrame({"horizon": [horizon], "block": [block], "pinball": [0.1]})))
    monkeypatch.setattr(study.importlib.metadata, "version", lambda _: "test-version")
    study.run_development(root)
    assert len(set(observed_blocks)) == 12
    assert len(observed_blocks) == 24
    predictions = pd.read_csv(root / "development" / "predictions.csv", parse_dates=["date", "label_end"])
    assert (predictions.date < boundary).all()
    assert (predictions.label_end < boundary).all()
    assert set(predictions.actual).issubset({0, 1})
    assert len(list((root / "development" / "blocks").glob("*/complete.json"))) == 12
    assert not (root / "final").exists()
