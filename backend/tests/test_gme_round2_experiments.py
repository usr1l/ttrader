"""Orchestration boundaries using synthetic frames and mocked model fitting."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.research.gme.data import sha256_file
from app.research.gme.features import LOCAL_FEATURES
from app.research.gme.round2 import experiments
from app.research.gme.round2.models import Experiment
from app.research.gme.validation import Target


def frozen_directory(tmp_path: Path) -> Path:
    root = tmp_path / "research" / "gme"
    (root / "data/processed").mkdir(parents=True)
    (root / "PROTOCOL.md").write_text("Synthetic first-study protocol.\n")
    (root / "data/processed/GME.csv").write_text("date,close\n2022-12-30,20\n")
    (root / "frozen_models.pkl").write_bytes(b"Synthetic model; never unpickle")
    (root / "freeze.json").write_text(json.dumps({
        "fingerprints": experiments.original_fingerprints(root),
        "model_sha256": sha256_file(root / "frozen_models.pkl"),
    }))
    new = root / "round2"
    (new / "data/processed").mkdir(parents=True)
    (new / "data/raw/toy").mkdir(parents=True)
    (new / "PROTOCOL.md").write_text("Synthetic exploratory replay.\n")
    (new / "data/processed/XRT.csv").write_text("date,close\n2022-12-30,50\n")
    (new / "data/raw/toy/XRT.json").write_text('{"synthetic": true}\n')
    (new / "data/manifest.json").write_text('{"snapshot_id": "toy"}\n')
    (new / "data/audit.json").write_text('{"datasets": {}}\n')
    return root


@pytest.mark.parametrize("horizon", [1, 5])
def test_before_requires_signal_and_entire_label_strictly_before_boundary(horizon):
    dates = pd.to_datetime(["2022-12-27", "2022-12-28", "2022-12-29", "2022-12-30", "2023-01-03"])
    frame = pd.DataFrame(1.0, index=dates, columns=LOCAL_FEATURES)
    target = Target("toy", "y_toy", horizon)
    frame[target.column] = [0, 1, 1, 0, 1]
    frame[f"label_end_{horizon}"] = pd.to_datetime([
        "2022-12-28", "2023-01-01", "2023-01-04", None, "2022-12-30",
    ])
    kept = experiments.before(frame, target, pd.Timestamp("2023-01-01"))
    assert kept.index.tolist() == [dates[0]]


@pytest.mark.parametrize("path", ["data/processed/GME.csv", "frozen_models.pkl", "PROTOCOL.md"])
def test_replay_refuses_v1_mutation_before_loading_or_writing(tmp_path, monkeypatch, path):
    root = frozen_directory(tmp_path)
    (root / path).write_bytes(b"Changed first-study artifact")
    monkeypatch.setattr(experiments, "build_round2_frame", lambda _: pytest.fail("Must refuse before loading"))
    with pytest.raises(RuntimeError, match="First-study .* changed"):
        experiments.run(root)
    assert not (root / "round2/run_metadata.json").exists()
    assert not (root / "round2/candidate_registry.json").exists()


@pytest.mark.parametrize("path", [
    "data/processed/XRT.csv", "PROTOCOL.md", "data/raw/toy/XRT.json",
    "data/manifest.json", "data/audit.json",
])
def test_checkpoint_refuses_changed_source_or_provenance_before_loading(tmp_path, monkeypatch, path):
    root = frozen_directory(tmp_path)
    new = root / "round2"
    metadata = new / "run_metadata.json"
    metadata.write_text(json.dumps({"input_hashes": experiments.input_hashes(root)}))
    recorded = metadata.read_bytes()
    (new / path).write_text("Changed replay input\n")
    monkeypatch.setattr(experiments, "build_round2_frame", lambda _: pytest.fail("Must refuse changed checkpoint input"))
    with pytest.raises(RuntimeError, match="Inputs changed since replay began"):
        experiments.run(root)
    assert metadata.read_bytes() == recorded
    assert not (new / "complete.json").exists()


def test_completed_replay_cannot_be_overwritten(tmp_path, monkeypatch):
    root = frozen_directory(tmp_path)
    marker = root / "round2/complete.json"
    marker.write_text('{"preserved": true}\n')
    monkeypatch.setattr(experiments, "build_round2_frame", lambda _: pytest.fail("Completed replay must remain closed"))
    with pytest.raises(RuntimeError, match="Round2 complete"):
        experiments.run(root)
    assert marker.read_text() == '{"preserved": true}\n'


@pytest.mark.parametrize("mutate_during_run", [False, True])
def test_outer_fits_use_only_prior_completed_labels_and_common_target_universe(tmp_path, monkeypatch, mutate_during_run):
    root = frozen_directory(tmp_path)
    dates = pd.bdate_range("2019-01-02", "2023-04-10", name="date")
    frame = pd.DataFrame(1.0, index=dates, columns=LOCAL_FEATURES)
    targets = (Target("toy_1", "y_toy_1", 1), Target("toy_5", "y_toy_5", 5))
    for target in targets:
        frame[target.column] = np.arange(len(frame)) % 2
        frame[f"label_end_{target.horizon}"] = pd.Series(dates, index=dates).shift(-target.horizon)
        frame.loc[frame[f"label_end_{target.horizon}"].isna(), target.column] = np.nan
    # Missing optional input must not silently change one candidate's universe.
    optional_missing_date = pd.Timestamp("2023-02-01")
    frame["optional_extra"] = 1.0
    frame.loc[optional_missing_date, "optional_extra"] = np.nan
    excluded_date = pd.Timestamp("2023-02-02")
    frame.loc[excluded_date, LOCAL_FEATURES[0]] = np.nan
    configs = [Experiment("toy_baseline", "dummy"), Experiment("toy_extra", "dummy", "all")]
    current = {}
    fits = []

    def selection(training, target, block):
        current.update(target=target, boundary=pd.Timestamp(block))
        assert (training.index >= pd.Timestamp("2020-11-05")).all()
        assert (training.index < current["boundary"]).all()
        assert (training[f"label_end_{target.horizon}"] < current["boundary"]).all()
        return {"brier": configs[0].name, "accuracy": configs[1].name}, pd.DataFrame({"block": [block], "target": [target.name]})

    def fitted(config, training, target):
        assert target == current["target"]
        assert (training.index < current["boundary"]).all()
        assert (training[f"label_end_{target.horizon}"] < current["boundary"]).all()
        assert (training.index >= pd.Timestamp("2020-11-05")).all()
        fits.append((current["boundary"], target.name, config.name))
        return object(), training.tail(config.window)

    monkeypatch.setattr(experiments, "START", pd.Timestamp("2023-01-01"))
    monkeypatch.setattr(experiments, "END", pd.Timestamp("2023-04-10"))
    monkeypatch.setattr(experiments, "TARGETS", targets)
    monkeypatch.setattr(experiments, "build_round2_frame", lambda _: frame.copy())
    monkeypatch.setattr(experiments, "add_barrier_target", lambda value: value)
    monkeypatch.setattr(experiments, "registry", lambda: configs)
    monkeypatch.setattr(experiments, "serialize_registry", lambda: {"candidates": [c.name for c in configs]})
    monkeypatch.setattr(experiments, "rule_registry", lambda: [])
    monkeypatch.setattr(experiments, "select", selection)
    monkeypatch.setattr(experiments, "fit", fitted)
    monkeypatch.setattr(experiments, "predict", lambda model, data, config: np.full(len(data), 0.4 if config == configs[0] else 0.6))
    monkeypatch.setattr(experiments, "replay_rules", lambda frame, start, end: (
        pd.DataFrame({"block": [str(start)]}), pd.DataFrame({"block": [str(start)]}), {},
    ))
    monkeypatch.setattr(experiments, "save_backtest", lambda *args: None)
    def execution(frame, out):
        if mutate_during_run:
            (out / "data/raw/toy/XRT.json").write_text("Changed while running\n")

    monkeypatch.setattr(experiments, "execute_selected", execution)
    if mutate_during_run:
        with pytest.raises(RuntimeError, match="source/data changed during replay"):
            experiments.run(root)
        assert not (root / "round2/complete.json").exists()
        return
    experiments.run(root)

    assert len(fits) == 2 * len(targets) * len(configs)
    predictions = pd.read_csv(root / "round2/all_predictions.csv", parse_dates=["date"])
    for (block, target_name), group in predictions.groupby(["block", "target"]):
        subsets = [candidate.sort_values("date") for _, candidate in group.groupby("candidate")]
        assert len(subsets) == len(configs)
        assert subsets[0][["date", "actual"]].reset_index(drop=True).equals(
            subsets[1][["date", "actual"]].reset_index(drop=True)
        )
        if block == "2023-01-01":
            assert optional_missing_date in set(group.date)
            assert excluded_date not in set(group.date)
    metadata = json.loads((root / "round2/run_metadata.json").read_text())
    assert "previously inspected" in metadata["status"]
    complete = json.loads((root / "round2/complete.json").read_text())
    assert complete["new_unseen_test"] is False
    assert complete["original_preserved"] is True
    experiments.verify_original(root)
