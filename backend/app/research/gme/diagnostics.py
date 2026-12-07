"""Fixed, unvalidated post-evaluation comparisons; never change frozen policies."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.research.gme.data import research_root, sha256_file
from app.research.gme.strategies import evaluate_policy
from app.research.gme.study import (
    END, FINAL_START, fingerprints, load_frame, save_backtest, save_json,
)
from app.research.gme.validation import TARGETS, classification_metrics, training_before


THRESHOLDS = {"direction_1": 0.5, "direction_5": 0.5, "close_direction_1": 0.5, "pop_5": 0.3}
COSTS = (0, 5, 10, 25, 50)
TRAILING_SESSIONS = 252


def prevalence_comparison(
    frame: pd.DataFrame, predictions: pd.DataFrame, *, stage: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compare forecasts with class prevalence estimated only before each block.

    Development prevalence updates at original quarterly boundaries. Final
    prevalence stays fixed at the pre-2026 estimate throughout the entire test.
    This computes baseline probabilities; it neither fits nor selects models.
    """
    if stage not in {"development", "final"}:
        raise ValueError("stage must be development or final")
    required = {"date", "target", "actual", "probability", "block"}
    if not required.issubset(predictions.columns):
        raise ValueError(f"Missing prediction columns: {sorted(required.difference(predictions.columns))}")
    data = predictions.copy()
    data["date"] = pd.to_datetime(data["date"])
    if data.duplicated(["date", "target"]).any():
        raise ValueError("Prediction dates must be unique within each target")
    registry = {target.name: target for target in TARGETS}
    unknown = set(data.target).difference(registry)
    if unknown:
        raise ValueError(f"Unknown prediction targets: {sorted(unknown)}")
    output = []
    for (name, block), subset in data.groupby(["target", "block"], sort=True):
        target = registry[name]
        boundary = pd.Timestamp(FINAL_START) if stage == "final" else pd.Timestamp(block)
        if stage == "development" and boundary >= pd.Timestamp(FINAL_START):
            raise ValueError("Development baseline cannot estimate from final-period labels")
        if (subset.date < boundary).any():
            raise ValueError("Prediction precedes its declared training boundary")
        if stage == "development" and (subset.date >= boundary + pd.DateOffset(months=3)).any():
            raise ValueError("Development prediction lies outside its original quarterly block")
        training = training_before(frame, target, boundary)
        if training.empty:
            raise ValueError(f"No completed training labels before {boundary.date()} for {name}")
        trailing = training.tail(TRAILING_SESSIONS)
        rows = subset[["date", "target", "actual", "block"]].copy()
        rows["stage"] = stage
        rows["selected_probability"] = subset["probability"].to_numpy()
        rows["expanding_prevalence_probability"] = float(training[target.column].mean())
        rows["trailing_252_prevalence_probability"] = float(trailing[target.column].mean())
        rows["training_boundary"] = boundary
        rows["training_rows"] = len(training)
        rows["trailing_training_rows"] = len(trailing)
        rows["trailing_first_signal"] = trailing.index.min()
        rows["trailing_last_signal"] = trailing.index.max()
        rows["trailing_last_label_end"] = trailing[f"label_end_{target.horizon}"].max()
        output.append(rows)
    if not output:
        raise ValueError("No predictions to compare")
    dated = pd.concat(output, ignore_index=True).sort_values(["target", "date"])
    metrics = []
    for name, subset in dated.groupby("target", sort=True):
        for model, column in (
            ("selected", "selected_probability"),
            ("expanding_training_prevalence", "expanding_prevalence_probability"),
            ("trailing_252_training_prevalence", "trailing_252_prevalence_probability"),
        ):
            metrics.append({"stage": stage, "target": name, "model": model,
                            "comparison_only": True, "used_for_model_selection": False,
                            **classification_metrics(subset.actual, subset[column])})
    return dated, pd.DataFrame(metrics)


def _validate_protocol(root: Path) -> dict[str, Any]:
    protocol = json.loads((root / "DIAGNOSTICS_PROTOCOL.json").read_text())
    if (
        protocol.get("counterfactual_thresholds") != THRESHOLDS
        or protocol.get("cost_bps_per_side") != list(COSTS)
        or protocol.get("trailing_prevalence_sessions") != TRAILING_SESSIONS
        or protocol.get("recorded_before_final_evaluation_read") is not True
    ):
        raise RuntimeError("Diagnostics configuration differs from its predeclared protocol")
    opened_path = root / "final" / "opened.json"
    if opened_path.exists():
        opened = json.loads(opened_path.read_text())
        if pd.Timestamp(protocol["recorded_at_utc"]) >= pd.Timestamp(opened["opened_utc"]):
            raise RuntimeError("Diagnostics protocol was not recorded before final evaluation opened")
    return protocol


def run_diagnostics(root: Path) -> None:
    """Write counterfactual ledgers only after the frozen final test completes."""
    root = research_root(root)
    if not (root / "final" / "complete.json").exists():
        raise RuntimeError("Complete the frozen final evaluation before running diagnostics")
    protocol = _validate_protocol(root)
    lock = json.loads((root / "freeze.json").read_text())
    if lock["fingerprints"] != fingerprints(root):
        raise RuntimeError("Frozen source/data changed; diagnostics refused")
    destination = root / "final" / "rejected_policy_diagnostics"
    baseline_paths = [root / stage / name for stage in ("development", "final") for name in (
        "benchmark_classification_metrics.csv", "benchmark_classification_predictions.csv",
    )]
    if destination.exists() or any(path.exists() for path in baseline_paths):
        raise RuntimeError("Diagnostics already exist; preserve their recorded results")
    frame = load_frame(root)
    final_predictions = pd.read_csv(root / "final" / "predictions.csv", parse_dates=["date"])
    if set(final_predictions.target) != set(THRESHOLDS):
        raise ValueError("Final prediction target set differs from the declared diagnostics")
    if (final_predictions.date < pd.Timestamp(FINAL_START)).any() or (final_predictions.date > pd.Timestamp(END)).any():
        raise ValueError("Final predictions lie outside the frozen test window")
    pending: list[tuple[Path, dict[str, Any]]] = []
    metrics = []
    for target in TARGETS:
        subset = final_predictions.loc[final_predictions.target == target.name]
        probabilities = subset.set_index("date")["probability"]
        for cost in COSTS:
            result = evaluate_policy(
                frame, probabilities, target.horizon, THRESHOLDS[target.name],
                FINAL_START, END, cost_bps=cost,
            )
            result["metrics"].update({
                "target": target.name, "diagnostic_status": "unvalidated_rejected_policy",
                "frozen_policy_unchanged": True, "used_for_model_selection": False,
                "counterfactual_threshold": THRESHOLDS[target.name],
                "diagnostics_protocol_sha256": sha256_file(root / "DIAGNOSTICS_PROTOCOL.json"),
            })
            metrics.append(result["metrics"])
            pending.append((destination / target.name / f"cost_{cost}", result))
    baselines = {}
    for stage in ("development", "final"):
        predictions = final_predictions if stage == "final" else pd.read_csv(root / stage / "predictions.csv", parse_dates=["date"])
        baselines[stage] = prevalence_comparison(frame, predictions, stage=stage)
    for output_path, result in pending:
        save_backtest(output_path, result)
    pd.DataFrame(metrics).to_csv(destination / "diagnostic_costs.csv", index=False)
    for stage, (dated, scores) in baselines.items():
        dated.to_csv(root / stage / "benchmark_classification_predictions.csv", index=False)
        scores.to_csv(root / stage / "benchmark_classification_metrics.csv", index=False)
    save_json(destination / "complete.json", {
        "diagnostic_status": "unvalidated_rejected_policy", "frozen_policy_unchanged": True,
        "used_for_model_selection": False, "thresholds": THRESHOLDS, "cost_bps_per_side": COSTS,
        "protocol_recorded_at_utc": protocol["recorded_at_utc"],
        "diagnostics_source_sha256": sha256_file(Path(__file__)),
    })


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[4])
    args = parser.parse_args()
    run_diagnostics(args.root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
