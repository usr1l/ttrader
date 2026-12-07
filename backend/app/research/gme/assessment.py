"""Scoring and uncertainty summaries for already recorded predictions only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from app.research.gme.data import research_root
from app.research.gme.study import save_json
from app.research.gme.validation import SEED, block_bootstrap, classification_metrics, quantile_metrics


def ratio_interval(numerator: np.ndarray, denominator: np.ndarray, samples: int = 2000):
    """Resample contiguous calendar observations, retaining abstained days."""
    n = len(numerator)
    if n == 0 or np.sum(denominator) == 0:
        return [None, None]
    size = min(20, n)
    rng = np.random.default_rng(SEED)
    starts = rng.integers(0, n-size+1, size=(samples, int(np.ceil(n/size))))
    indices = (starts[..., None] + np.arange(size)).reshape(samples, -1)[:, :n]
    count = denominator[indices].sum(axis=1)
    sums = numerator[indices].sum(axis=1)
    values = sums[count > 0] / count[count > 0]
    return np.quantile(values, [0.025, 0.975]).tolist()


def score_predictions(frame: pd.DataFrame, stage: str):
    metrics, coverage, years, nonoverlap = [], [], [], []
    for target, group in frame.groupby("target", sort=False):
        group = group.sort_values("date")
        y = group["actual"].to_numpy(dtype=int)
        p = group["probability"].to_numpy()
        base = group["baseline_probability"].to_numpy()
        correct = ((p >= 0.5) == y).astype(float)
        base_correct = ((base >= 0.5) == y).astype(float)
        for model, probability in (("selected", p), ("training_prevalence", base),
                                   ("always_up", np.ones(len(y))), ("always_down", np.zeros(len(y))),
                                   ("momentum", group["momentum"].to_numpy()), ("reversal", 1-group["momentum"].to_numpy())):
            row = {"stage": stage, "target": target, "model": model, **classification_metrics(y, probability)}
            if model == "selected":
                row.update({"accuracy_95_block_interval": block_bootstrap(correct),
                            "accuracy_gain_vs_prevalence": float(np.mean(correct-base_correct)),
                            "accuracy_gain_95_block_interval": block_bootstrap(correct-base_correct),
                            "brier_gain_vs_prevalence": float(np.mean((base-y)**2-(p-y)**2)),
                            "brier_gain_95_block_interval": block_bootstrap((base-y)**2-(p-y)**2)})
            metrics.append(row)
        for threshold in (0.5, 0.55, 0.6, 0.65, 0.7, 0.8, 0.9):
            selected = np.maximum(p, 1-p) >= threshold
            n_selected = int(selected.sum())
            positive = selected & (p >= 0.5)
            coverage.append({"stage": stage, "target": target, "threshold": threshold,
                             "n": len(y), "selected_n": n_selected, "coverage": float(selected.mean()),
                             "accuracy": float(correct[selected].mean()) if n_selected else None,
                             "accuracy_interval": ratio_interval(correct*selected, selected.astype(float)),
                             "positive_predictions": int(positive.sum()),
                             "positive_precision": float(y[positive].mean()) if positive.any() else None,
                             "negative_predictions": int((selected & (p < .5)).sum())})
        for year, annual in group.groupby(group["date"].dt.year):
            years.append({"stage": stage, "target": target, "year": int(year),
                          **classification_metrics(annual["actual"], annual["probability"]),
                          "prevalence_accuracy": float(((annual["baseline_probability"] >= 0.5) == annual["actual"]).mean())})
        if int(group["horizon"].iloc[0]) == 5:
            # Greedy non-overlap by actual end date; five starting offsets expose alignment dependence.
            for offset in range(5):
                last_end = pd.Timestamp.min
                keep = []
                for i, row in group.iloc[offset:].iterrows():
                    if row["date"] >= last_end:
                        keep.append(i)
                        last_end = pd.Timestamp(row["label_end"])
                sparse = group.loc[keep]
                nonoverlap.append({"stage": stage, "target": target, "starting_offset": offset,
                                   **classification_metrics(sparse["actual"], sparse["probability"])})
    return metrics, coverage, years, nonoverlap


def assess(root: Path):
    root = research_root(root)
    out = root / "report"
    out.mkdir(exist_ok=True)
    all_metrics, all_coverage, all_years, all_nonoverlap, regression = [], [], [], [], []
    for stage in ("development", "final"):
        frame = pd.read_csv(root / stage / "predictions.csv", parse_dates=["date", "label_end"])
        metrics, coverage, years, nonoverlap = score_predictions(frame, stage)
        all_metrics.extend(metrics)
        all_coverage.extend(coverage)
        all_years.extend(years)
        all_nonoverlap.extend(nonoverlap)
        qframe = pd.read_csv(root / stage / "regression_predictions.csv")
        for horizon, group in qframe.groupby("horizon"):
            for model, columns in (("selected", ["q10", "q50", "q90"]), ("trailing_empirical", ["empirical_q10", "empirical_q50", "empirical_q90"])):
                q = group[columns].to_numpy()
                regression.append({"stage": stage, "horizon": int(horizon), "model": model,
                                   **quantile_metrics(group["actual"], q),
                                   "dollar_mae": float(np.mean(np.abs(group["actual"].to_numpy()-q[:, 1])*group["close"].to_numpy()))})
    ablation = []
    candidates = pd.read_csv(root / "development" / "all_candidate_predictions.csv")
    for (target, candidate), group in candidates.groupby(["target", "candidate"]):
        ablation.append({"target": target, "candidate": candidate, **classification_metrics(group["actual"], group["probability"])})
    sensitivity = []
    data = pd.read_csv(root / "development" / "training_year_sensitivity.csv", dtype={"excluded_training_year": str})
    for (target, excluded), group in data.groupby(["target", "excluded_training_year"]):
        sensitivity.append({"target": target, "excluded_training_year": excluded, **classification_metrics(group["actual"], group["probability"])})
    summary = {"classification": all_metrics, "selective_predictions": all_coverage, "annual": all_years,
               "nonoverlapping_forecasts": all_nonoverlap, "price_targets": regression,
               "development_candidate_comparison": ablation, "training_year_sensitivity": sensitivity,
               "uncertainty_method": "2000 moving-block bootstrap resamples of 20 sequential observations; descriptive, not multiple-selection adjusted",
               "final_holdout": "2026 signal dates, frozen model fitted only with outcomes ending before 2026; no parameter tuning on this final period",
               "limitation": "Historical period already discussed by analyst; current vendor data lacks original vintages; no prospective live validation"}
    save_json(out / "assessment.json", summary)
    for name, rows in (("metrics", all_metrics), ("coverage", all_coverage), ("annual", all_years),
                       ("nonoverlapping", all_nonoverlap), ("price_targets", regression),
                       ("candidate_comparison", ablation), ("training_year_sensitivity", sensitivity)):
        pd.DataFrame(rows).to_csv(out / f"{name}.csv", index=False)
    print(json.dumps({"selected_final": [x for x in all_metrics if x["stage"] == "final" and x["model"] == "selected"],
                      "price_targets_final": [x for x in regression if x["stage"] == "final"]}, indent=2))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[4])
    assess(parser.parse_args().root)
