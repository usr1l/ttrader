from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from app.research.gme import diagnostics
from app.research.gme.features import FEATURE_SETS


def training_frame() -> pd.DataFrame:
    dates = pd.bdate_range("2023-01-02", "2026-03-01", name="date")
    frame = pd.DataFrame(0.1, index=dates, columns=FEATURE_SETS["market"])
    for horizon in (1, 5):
        frame[f"label_end_{horizon}"] = pd.Series(dates, index=dates).shift(-horizon)
    for target in diagnostics.TARGETS:
        frame[target.column] = (np.arange(len(frame)) % 3 == 0).astype(float)
    return frame


def predictions(dates, *, block: str, target: str = "direction_5") -> pd.DataFrame:
    return pd.DataFrame({"date": pd.to_datetime(dates), "target": target, "actual": [0, 1], "probability": [0.4, 0.6], "block": block})


def test_development_prevalence_uses_completed_preblock_labels_only() -> None:
    frame = training_frame()
    boundary = pd.Timestamp("2025-01-01")
    allowed = frame.loc[(frame.index < boundary) & (frame.label_end_5 < boundary)].index
    frame["y_direction_5"] = 1.0
    frame.loc[allowed[-252:], "y_direction_5"] = 0.0
    data = predictions(["2025-01-02", "2025-01-03"], block="2025-01-01")
    dated, metrics = diagnostics.prevalence_comparison(frame, data, stage="development")
    assert dated.trailing_252_prevalence_probability.eq(0).all()
    assert dated.trailing_training_rows.eq(252).all()
    assert (dated.trailing_last_label_end < boundary).all()
    assert dated.expanding_prevalence_probability.iloc[0] > 0
    assert len(metrics) == 3
    assert not metrics.used_for_model_selection.any()


def test_final_prevalence_is_frozen_despite_later_labels_and_blocks() -> None:
    frame = training_frame()
    data = predictions(["2026-01-05", "2026-02-05"], block="frozen_2026")
    before, before_metrics = diagnostics.prevalence_comparison(frame, data, stage="final")
    changed = frame.copy()
    forbidden = (changed.index >= "2026-01-01") | (changed.label_end_5 >= pd.Timestamp("2026-01-01"))
    changed.loc[forbidden, "y_direction_5"] = 1 - changed.loc[forbidden, "y_direction_5"]
    after, after_metrics = diagnostics.prevalence_comparison(changed, data, stage="final")
    assert_frame_equal(before, after)
    assert_frame_equal(before_metrics, after_metrics)
    assert before.training_boundary.eq(pd.Timestamp("2026-01-01")).all()
    assert before.trailing_252_prevalence_probability.nunique() == 1


def test_development_baseline_rejects_final_block_or_wrong_quarter() -> None:
    frame = training_frame()
    with pytest.raises(ValueError, match="final-period"):
        diagnostics.prevalence_comparison(frame, predictions(["2026-01-05", "2026-02-05"], block="2026-01-01"), stage="development")
    with pytest.raises(ValueError, match="outside its original quarterly"):
        diagnostics.prevalence_comparison(frame, predictions(["2025-01-02", "2025-05-05"], block="2025-01-01"), stage="development")


def protocol() -> dict:
    return {
        "recorded_at_utc": "2026-11-06T03:49:05+00:00",
        "recorded_before_final_evaluation_read": True,
        "counterfactual_thresholds": diagnostics.THRESHOLDS,
        "cost_bps_per_side": list(diagnostics.COSTS),
        "trailing_prevalence_sessions": 252,
    }


def test_diagnostics_require_final_completion_before_reading_predictions(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(diagnostics.pd, "read_csv", lambda *args, **kwargs: pytest.fail("Must not inspect predictions before final completes"))
    with pytest.raises(RuntimeError, match="Complete the frozen final"):
        diagnostics.run_diagnostics(tmp_path)


def test_protocol_refuses_threshold_change_or_post_open_registration(tmp_path) -> None:
    root = tmp_path / "research" / "gme"
    (root / "final").mkdir(parents=True)
    payload = protocol()
    payload["counterfactual_thresholds"] = {**diagnostics.THRESHOLDS, "pop_5": 0.9}
    path = root / "DIAGNOSTICS_PROTOCOL.json"
    path.write_text(json.dumps(payload))
    with pytest.raises(RuntimeError, match="differs"):
        diagnostics._validate_protocol(root)
    path.write_text(json.dumps(protocol()))
    (root / "final" / "opened.json").write_text(json.dumps({"opened_utc": "2026-11-06T03:48:00+00:00"}))
    with pytest.raises(RuntimeError, match="before final evaluation"):
        diagnostics._validate_protocol(root)


def test_writer_uses_only_declared_threshold_cost_pairs_and_preserves_freeze(tmp_path, monkeypatch) -> None:
    root = tmp_path / "research" / "gme"
    (root / "final").mkdir(parents=True)
    (root / "development").mkdir()
    (root / "final" / "complete.json").write_text("{}")
    (root / "DIAGNOSTICS_PROTOCOL.json").write_text(json.dumps(protocol()))
    freeze = root / "freeze.json"
    freeze.write_text(json.dumps({"fingerprints": {"synthetic": "unchanged"}, "selections": {"all": "NO_TRADE"}}))
    frozen_bytes = freeze.read_bytes()
    frame = training_frame()
    final = pd.concat([predictions(["2026-01-05", "2026-02-05"], block="frozen_2026", target=target.name) for target in diagnostics.TARGETS], ignore_index=True)
    development = pd.concat([predictions(["2025-01-02", "2025-01-03"], block="2025-01-01", target=target.name) for target in diagnostics.TARGETS], ignore_index=True)
    final.to_csv(root / "final" / "predictions.csv", index=False)
    development.to_csv(root / "development" / "predictions.csv", index=False)
    calls = []

    def evaluate(frame, probabilities, horizon, threshold, start, end, *, cost_bps):
        calls.append((horizon, threshold, cost_bps))
        return {"trades": pd.DataFrame({"net_return": [0.0]}), "equity": pd.DataFrame({"equity": [1.0]}), "metrics": {"cost_bps_per_side": cost_bps, "trades": 1, "total_return": 0.0}}

    monkeypatch.setattr(diagnostics, "fingerprints", lambda _: {"synthetic": "unchanged"})
    monkeypatch.setattr(diagnostics, "load_frame", lambda _: frame)
    monkeypatch.setattr(diagnostics, "evaluate_policy", evaluate)
    diagnostics.run_diagnostics(root)
    assert len(calls) == 20
    for target in diagnostics.TARGETS:
        for cost in diagnostics.COSTS:
            assert (target.horizon, diagnostics.THRESHOLDS[target.name], cost) in calls
            path = root / "final" / "rejected_policy_diagnostics" / target.name / f"cost_{cost}" / "metrics.json"
            result = json.loads(path.read_text())
            assert result["diagnostic_status"] == "unvalidated_rejected_policy"
            assert result["frozen_policy_unchanged"]
    assert freeze.read_bytes() == frozen_bytes
    assert (root / "final" / "benchmark_classification_predictions.csv").exists()
    assert (root / "development" / "benchmark_classification_metrics.csv").exists()
    with pytest.raises(RuntimeError, match="already exist"):
        diagnostics.run_diagnostics(root)
