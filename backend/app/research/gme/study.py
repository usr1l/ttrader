"""Reproducible development, freeze, and single final evaluation commands.

Run from backend with OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 for this small dataset.
No application model, route, trading account, or database is mutated.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import importlib.metadata
import json
from pathlib import Path
import pickle
from typing import Any

import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeClassifier

from app.research.gme.data import load_bars, research_root, sha256_file
from app.research.gme.features import FEATURE_SETS, add_targets, build_features
from app.research.gme.validation import (
    SEED, TARGETS, Candidate, QuantileModel, candidates, classification_metrics,
    eligible, fit_candidate, predict_up, quantile_metrics, registry,
    select_classifier, select_quantiles, training_before,
)

START = "2020-11-05"
FINAL_START = "2026-01-01"
END = "2026-11-05"


def clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, (np.integer, np.bool_)):
        return value.item()
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, (pd.Timestamp, datetime, Path)):
        return str(value)
    return value


def save_json(path: Path, value: Any):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clean(value), indent=2, allow_nan=False) + "\n")


def load_frame(root: Path) -> pd.DataFrame:
    return add_targets(build_features(load_bars(root))).loc[START:END]


def fingerprints(root: Path) -> dict[str, str]:
    files = list((root / "data" / "processed").glob("*.csv"))
    files += [root / "PROTOCOL.md"]
    files += [Path(__file__).parent / f for f in ("data.py", "features.py", "validation.py", "study.py", "execution.py", "strategies.py")]
    return {str(p.relative_to(root)) if p.is_relative_to(root) else f"code/{p.name}": sha256_file(p) for p in files if p.exists()}


def prediction_frame(test: pd.DataFrame, target, candidate: Candidate, model, training: pd.DataFrame) -> pd.DataFrame:
    p = predict_up(model, test[FEATURE_SETS[candidate.features]])
    return pd.DataFrame({
        "date": test.index, "target": target.name, "horizon": target.horizon,
        "actual": test[target.column].astype(int).to_numpy(), "probability": p,
        "baseline_probability": float(training[target.column].mean()),
        "momentum": (test["return_1"] > 0).astype(int).to_numpy(),
        "candidate": candidate.name, "close": test["close"].to_numpy(),
        "entry_open": test["entry_open"].to_numpy(),
        "trade_return": test[f"return_trade_{target.horizon}"].to_numpy(),
        "close_return": test[f"return_close_{target.horizon}"].to_numpy(),
        "label_end": test[f"label_end_{target.horizon}"].to_numpy(),
    })


def regression_frame(test: pd.DataFrame, horizon: int, model: QuantileModel, empirical: QuantileModel) -> pd.DataFrame:
    p, crossings = model.predict(test)
    base, _ = empirical.predict(test)
    output = pd.DataFrame({"date": test.index, "horizon": horizon,
                           "actual": test[f"return_close_{horizon}"].to_numpy(),
                           "close": test["close"].to_numpy(), "selected": model.features,
                           "crossings_in_block": crossings})
    for i, q in enumerate((10, 50, 90)):
        output[f"q{q}"] = p[:, i]
        output[f"price_q{q}"] = test["close"].to_numpy() * (1+p[:, i])
        output[f"empirical_q{q}"] = base[:, i]
    return output


def run_development(root: Path):
    root = research_root(root)
    destination = root / "development"
    destination.mkdir(exist_ok=True)
    if (root / "freeze.json").exists():
        raise RuntimeError("Development is frozen. Create a separately documented research version for new tuning.")
    frame = load_frame(root)
    current_fingerprints = fingerprints(root)
    metadata = destination / "run_metadata.json"
    if metadata.exists() and json.loads(metadata.read_text())["fingerprints"] != current_fingerprints:
        raise RuntimeError("Source/data changed since development began; preserve previous run before restarting.")
    save_json(metadata, {"started_utc": datetime.now(timezone.utc), "fingerprints": current_fingerprints,
                         "versions": {p: importlib.metadata.version(p) for p in ("numpy", "pandas", "scikit-learn", "scipy", "matplotlib")}})
    save_json(root / "candidate_registry.json", registry())
    for start in pd.date_range("2023-01-01", "2025-10-01", freq="QS"):
        stop = start + pd.DateOffset(months=3)
        block = str(start.date())
        out = destination / "blocks" / block
        if (out / "complete.json").exists():
            print(f"Resume: {block} already complete", flush=True)
            continue
        out.mkdir(parents=True, exist_ok=True)
        predictions, trials, fitted_metrics, all_predictions, selections = [], [], [], [], []
        for target in TARGETS:
            training = training_before(frame, target, start)
            test = eligible(frame, target)
            test = test[(test.index >= start) & (test.index < stop) & (test[f"label_end_{target.horizon}"] < pd.Timestamp(FINAL_START))]
            winner, trial, scores = select_classifier(training, target, block=block)
            trials.append(trial)
            selections.append({"target": target.name, "candidate": asdict(winner), "scores": scores.to_dict("records")})
            for candidate in candidates():
                model, used = fit_candidate(candidate, training, target)
                predicted = prediction_frame(test, target, candidate, model, training)
                predicted["block"] = block
                all_predictions.append(predicted)
                train_p = predict_up(model, used[FEATURE_SETS[candidate.features]])
                fitted_metrics.append({"target": target.name, "candidate": candidate.name, "block": block,
                                       "stage": "training", **classification_metrics(used[target.column], train_p)})
                fitted_metrics.append({"target": target.name, "candidate": candidate.name, "block": block,
                                       "stage": "outer_test", **classification_metrics(test[target.column], predicted["probability"])})
                if candidate == winner:
                    predictions.append(predicted)
            print(f"Development {block} {target.name}: selected {winner.name}; {len(training)} training / {len(test)} test", flush=True)
        pd.concat(predictions).to_csv(out / "predictions.csv", index=False)
        pd.concat(all_predictions).to_csv(out / "all_candidate_predictions.csv", index=False)
        pd.concat(trials).to_csv(out / "inner_trials.csv", index=False)
        pd.DataFrame(fitted_metrics).to_csv(out / "fit_metrics.csv", index=False)
        save_json(out / "selections.json", selections)
        regressions, regression_trials = [], []
        for horizon in (1, 5):
            target = next(t for t in TARGETS if t.name == f"direction_{horizon}")
            training = training_before(frame, target, start).dropna(subset=[f"return_close_{horizon}"])
            test = eligible(frame, target)
            test = test[(test.index >= start) & (test.index < stop) & (test[f"label_end_{horizon}"] < pd.Timestamp(FINAL_START))]
            selected, trial = select_quantiles(training, horizon, block=block)
            model = QuantileModel(selected).fit(training, f"return_close_{horizon}")
            empirical = QuantileModel("empirical").fit(training, f"return_close_{horizon}")
            predictions_q = regression_frame(test, horizon, model, empirical)
            predictions_q["block"] = block
            regressions.append(predictions_q)
            regression_trials.append(trial)
        pd.concat(regressions).to_csv(out / "regression_predictions.csv", index=False)
        pd.concat(regression_trials).to_csv(out / "regression_trials.csv", index=False)
        save_json(out / "complete.json", {"completed_utc": datetime.now(timezone.utc)})
    for name in ("predictions", "all_candidate_predictions", "inner_trials", "fit_metrics", "regression_predictions", "regression_trials"):
        pd.concat([pd.read_csv(p) for p in sorted((destination / "blocks").glob(f"*/{name}.csv"))]).to_csv(destination / f"{name}.csv", index=False)
    run_controls(frame, destination)
    run_sensitivities(frame, destination)
    print("Development complete. Inspect development outputs, then freeze before final evaluation.", flush=True)


def run_controls(frame: pd.DataFrame, destination: Path):
    """Fixed memorizer and fixed shuffled-label controls, never select them for trading."""
    rows = []
    rng = np.random.default_rng(SEED)
    for target in TARGETS:
        training = training_before(frame, target, pd.Timestamp("2023-01-01"))
        test = eligible(frame, target)
        test = test[(test.index >= "2023-01-01") & (test[f"label_end_{target.horizon}"] < pd.Timestamp(FINAL_START))]
        columns = FEATURE_SETS["market"]
        tree = DecisionTreeClassifier(random_state=SEED).fit(training[columns], training[target.column].astype(int))
        for stage, data in (("training", training), ("later_2023_2025", test)):
            rows.append({"target": target.name, "control": "unrestricted_tree", "stage": stage,
                         **classification_metrics(data[target.column], predict_up(tree, data[columns]))})
        candidate = Candidate("fixed_hist_control", "hist", "market", leaf=20)
        for permutation in range(20):
            shuffled = training.copy()
            shuffled[target.column] = rng.permutation(shuffled[target.column].to_numpy())
            model, _ = fit_candidate(candidate, shuffled, target)
            rows.append({"target": target.name, "control": "shuffled_training_labels", "stage": "later_2023_2025",
                         "permutation": permutation,
                         **classification_metrics(test[target.column], predict_up(model, test[columns]))})
    pd.DataFrame(rows).to_csv(destination / "controls.csv", index=False)


def run_sensitivities(frame: pd.DataFrame, destination: Path):
    """Fixed logistic model with exceptional years removed from fitting only.

    This is a diagnostic of dependence on training episodes, not a new candidate
    selected using validation outcomes. All later outcomes remain in scoring.
    """
    rows = []
    candidate = Candidate("fixed_logit_market_C0.1", "logit", "market", 0.1)
    for start in pd.date_range("2023-01-01", "2025-10-01", freq="QS"):
        stop = start + pd.DateOffset(months=3)
        for target in TARGETS:
            original = training_before(frame, target, start)
            test = eligible(frame, target)
            test = test[(test.index >= start) & (test.index < stop) & (test[f"label_end_{target.horizon}"] < pd.Timestamp(FINAL_START))]
            for excluded in (None, 2021, 2024):
                training = original
                if excluded is not None:
                    training = training[(training.index.year != excluded) & (training[f"label_end_{target.horizon}"].dt.year != excluded)]
                model, _ = fit_candidate(candidate, training, target)
                result = prediction_frame(test, target, candidate, model, training)
                result["excluded_training_year"] = "none" if excluded is None else str(excluded)
                result["block"] = str(start.date())
                rows.append(result)
    pd.concat(rows).to_csv(destination / "training_year_sensitivity.csv", index=False)


def save_backtest(destination: Path, result: dict):
    destination.mkdir(parents=True, exist_ok=True)
    result["trades"].to_csv(destination / "trades.csv", index=False)
    result["equity"].to_csv(destination / "equity.csv", index=False)
    save_json(destination / "metrics.json", result["metrics"])


def freeze(root: Path):
    from app.research.gme.strategies import evaluate_rules, rule_registry, select_rule, select_threshold

    root = research_root(root)
    if (root / "freeze.json").exists():
        raise RuntimeError("A frozen model already exists; do not overwrite its experiment record.")
    dev = root / "development"
    if len(list((dev / "blocks").glob("*/complete.json"))) != 12:
        raise RuntimeError("Complete all declared development blocks before freezing.")
    original = json.loads((dev / "run_metadata.json").read_text())["fingerprints"]
    if original != fingerprints(root):
        raise RuntimeError("Development source/data changed. Audit and document the version before freezing.")
    frame = load_frame(root)
    dev_predictions = pd.read_csv(dev / "predictions.csv", parse_dates=["date"])
    models, thresholds, selections, fit_metrics, trials = {}, {}, {}, [], []
    for target in TARGETS:
        training = training_before(frame, target, pd.Timestamp(FINAL_START))
        candidate, trial, ranking = select_classifier(training, target, block="final_selection_pre_2026")
        model, used = fit_candidate(candidate, training, target)
        models[target.name] = {"candidate": candidate, "model": model, "baseline_probability": float(training[target.column].mean())}
        fit_metrics.append({"target": target.name, "candidate": candidate.name,
                            **classification_metrics(used[target.column], predict_up(model, used[FEATURE_SETS[candidate.features]]))})
        target_predictions = dev_predictions[dev_predictions["target"] == target.name].set_index("date")["probability"]
        threshold, threshold_trials, details = select_threshold(
            frame, target_predictions, target.name, target.horizon, "2023-01-01", "2025-12-31",
        )
        thresholds[target.name] = threshold
        threshold_trials.to_csv(dev / f"threshold_trials_{target.name}.csv", index=False)
        for name, backtest in details.items():
            save_backtest(dev / "thresholds" / target.name / str(name), backtest)
        selections[target.name] = {"candidate": asdict(candidate), "threshold": threshold,
                                    "training_rows": len(used), "last_training_signal": used.index.max(),
                                    "last_training_label_end": used[f"label_end_{target.horizon}"].max(),
                                    "ranking": ranking.to_dict("records")}
        trials.append(trial)
        print(f"Freeze {target.name}: {candidate.name}; trading threshold {threshold}", flush=True)
    regression_models = {}
    for horizon in (1, 5):
        target = next(t for t in TARGETS if t.name == f"direction_{horizon}")
        training = training_before(frame, target, pd.Timestamp(FINAL_START))
        features, trial = select_quantiles(training, horizon, block="final_selection_pre_2026")
        trial.to_csv(dev / f"final_regression_selection_{horizon}.csv", index=False)
        regression_models[horizon] = {"model": QuantileModel(features).fit(training, f"return_close_{horizon}"),
                                     "empirical": QuantileModel("empirical").fit(training, f"return_close_{horizon}")}
    rule_summary, rule_details = evaluate_rules(frame, "2023-01-01", "2025-12-31")
    selected_rule = select_rule(rule_summary)
    rule_summary.to_csv(dev / "rule_trials.csv", index=False)
    save_json(root / "rule_registry.json", rule_registry())
    for name, backtest in rule_details.items():
        save_backtest(dev / "rules" / name, backtest)
    pd.DataFrame(fit_metrics).to_csv(dev / "final_fit_metrics.csv", index=False)
    pd.concat(trials).to_csv(dev / "final_selection_trials.csv", index=False)
    with (root / "frozen_models.pkl").open("wb") as handle:
        pickle.dump({"models": models, "regression_models": regression_models, "thresholds": thresholds,
                     "selected_rule": selected_rule}, handle)
    save_json(root / "freeze.json", {"frozen_utc": datetime.now(timezone.utc), "fingerprints": fingerprints(root),
                                    "model_sha256": sha256_file(root / "frozen_models.pkl"), "selections": selections,
                                    "selected_rule": selected_rule, "test_start": FINAL_START, "test_end": END,
                                    "status": "frozen_before_final_evaluation", "final_test_never_used_for_tuning_in_this_run": True})


def final_test(root: Path):
    from app.research.gme.strategies import evaluate_policy, rule_signal

    root = research_root(root)
    out = root / "final"
    if out.exists():
        raise RuntimeError("Final evaluation directory exists. Inspect the recorded outcome; do not overwrite it.")
    lock = json.loads((root / "freeze.json").read_text())
    if lock["fingerprints"] != fingerprints(root) or lock["model_sha256"] != sha256_file(root / "frozen_models.pkl"):
        raise RuntimeError("Frozen sources, data or models have changed; final evaluation refused.")
    # Only load this repository's locally produced model artifact.
    with (root / "frozen_models.pkl").open("rb") as handle:
        frozen = pickle.load(handle)
    out.mkdir()
    save_json(out / "opened.json", {"opened_utc": datetime.now(timezone.utc), "freeze_sha256": sha256_file(root / "freeze.json")})
    frame = load_frame(root)
    predictions, regressions, metrics, costs = [], [], [], []
    for target in TARGETS:
        bundle = frozen["models"][target.name]
        test = eligible(frame, target)
        test = test[test.index >= FINAL_START]
        training = training_before(frame, target, pd.Timestamp(FINAL_START))
        predicted = prediction_frame(test, target, bundle["candidate"], bundle["model"], training)
        predicted["block"] = "frozen_2026"
        predictions.append(predicted)
        for label, p in (("selected", predicted["probability"]), ("training_prevalence", predicted["baseline_probability"]),
                         ("always_up", np.ones(len(test))), ("always_down", np.zeros(len(test))),
                         ("momentum", predicted["momentum"]), ("reversal", 1-predicted["momentum"])):
            metrics.append({"target": target.name, "model": label, **classification_metrics(test[target.column], p)})
        p_series = predicted.set_index("date")["probability"]
        for cost in (0, 5, 10, 25, 50):
            result = evaluate_policy(frame, p_series, target.horizon, frozen["thresholds"][target.name], FINAL_START, END, cost_bps=cost)
            costs.append({"target": target.name, "cost_bps_per_side": cost, **result["metrics"]})
            save_backtest(out / "policies" / target.name / f"cost_{cost}", result)
        # Always-long, same timing/holding horizon controls for executable return comparison.
        result = evaluate_policy(frame, pd.Series(1.0, index=test.index), target.horizon, 0.5, FINAL_START, END)
        save_backtest(out / "benchmarks" / f"always_long_{target.name}", result)
    for horizon in (1, 5):
        target = next(t for t in TARGETS if t.name == f"direction_{horizon}")
        test = eligible(frame, target)
        test = test[test.index >= FINAL_START]
        bundle = frozen["regression_models"][horizon]
        regressions.append(regression_frame(test, horizon, bundle["model"], bundle["empirical"]))
    config = frozen["selected_rule"]
    if config is not None:
        signals = rule_signal(frame, config)
        result = evaluate_policy(frame, signals, 5, 0.5, FINAL_START, END, config=config)
        save_backtest(out / "selected_rule", result)
    pd.concat(predictions).to_csv(out / "predictions.csv", index=False)
    pd.concat(regressions).to_csv(out / "regression_predictions.csv", index=False)
    pd.DataFrame(metrics).to_csv(out / "classification_metrics.csv", index=False)
    pd.DataFrame(costs).to_csv(out / "cost_sensitivity.csv", index=False)
    save_json(out / "complete.json", {"completed_utc": datetime.now(timezone.utc), "frozen_model_sha256": lock["model_sha256"]})
    print("Final evaluation recorded. Further changes require a new prospective test, not reuse as an unseen test.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("develop", "freeze", "final"))
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[4])
    args = parser.parse_args()
    {"develop": run_development, "freeze": freeze, "final": final_test}[args.phase](args.root)


if __name__ == "__main__":
    main()
