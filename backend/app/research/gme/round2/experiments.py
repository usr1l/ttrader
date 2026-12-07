"""Checkpointed exploratory replay. The already inspected 2026 period is not a holdout."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

import numpy as np
import pandas as pd

from app.research.gme.data import research_root, sha256_file
from app.research.gme.features import LOCAL_FEATURES
from app.research.gme.study import fingerprints as original_fingerprints, save_json, save_backtest
from app.research.gme.validation import classification_metrics
from app.research.gme.execution import simulate_long_only
from app.research.gme.round2.features import build_round2_frame
from app.research.gme.round2.models import TARGETS, registry, serialize_registry, fit, predict, select
from app.research.gme.round2.rules import add_barrier_target, rule_registry, evaluate_rule

START = pd.Timestamp("2023-01-01")
END = pd.Timestamp("2026-11-05")


def verify_original(root: Path):
    lock = json.loads((root / "freeze.json").read_text())
    if lock["fingerprints"] != original_fingerprints(root):
        raise RuntimeError("First-study inputs/source changed")
    if lock["model_sha256"] != sha256_file(root / "frozen_models.pkl"):
        raise RuntimeError("First-study model changed")


def input_hashes(root: Path):
    new = root / "round2"
    files = list(Path(__file__).parent.glob("*.py")) + [p for p in (new / "data").rglob("*") if p.is_file()]
    files += [new / "PROTOCOL.md"]
    return {str(p): sha256_file(p) for p in files if p.name not in {"plots.py", "assessment.py"}}


def eligible(frame: pd.DataFrame, target):
    return frame.dropna(subset=[target.column, f"label_end_{target.horizon}", *LOCAL_FEATURES])


def before(frame: pd.DataFrame, target, boundary):
    data = eligible(frame, target)
    return data[(data.index < boundary) & (data[f"label_end_{target.horizon}"] < boundary)]


def run(root: Path):
    root = research_root(root)
    verify_original(root)
    out = root / "round2"
    if (out / "complete.json").exists():
        raise RuntimeError("Round2 complete; preserve this experiment rather than overwrite it")
    metadata = out / "run_metadata.json"
    hashes = input_hashes(root)
    if metadata.exists() and json.loads(metadata.read_text())["input_hashes"] != hashes:
        raise RuntimeError("Inputs changed since replay began; preserve and explicitly version a revised run")
    if not metadata.exists():
        save_json(metadata, {"started_utc": datetime.now(timezone.utc), "input_hashes": hashes,
                             "status": "exploratory; all outer history previously inspected",
                             "original_freeze_sha256": sha256_file(root / "freeze.json")})
    save_json(out / "candidate_registry.json", serialize_registry())
    save_json(out / "rule_registry.json", rule_registry())
    frame = add_barrier_target(build_round2_frame(root)).loc["2020-11-05":END]
    frame.to_csv(out / "features_targets.csv")
    for start in pd.date_range(START, END, freq="QS"):
        stop = start + pd.DateOffset(months=3)
        block = str(start.date())
        directory = out / "blocks" / block
        if (directory / "complete.json").exists():
            print(f"Resume completed {block}", flush=True)
            continue
        directory.mkdir(parents=True, exist_ok=True)
        trials, all_predictions, selected, metrics = [], [], [], []
        for target in TARGETS:
            train = before(frame, target, start)
            test = eligible(frame, target)
            test = test[(test.index >= start) & (test.index < stop) & (test.index <= END)]
            chosen, tuning = select(train, target, block)
            trials.append(tuning)
            for config in registry():
                fitted, used = fit(config, train, target)
                probability = predict(fitted, test, config)
                rows = pd.DataFrame({"date": test.index, "target": target.name, "horizon": target.horizon,
                                     "block": block, "candidate": config.name,
                                     "actual": test[target.column].to_numpy(), "probability": probability,
                                     "label_end": test[f"label_end_{target.horizon}"].to_numpy()})
                all_predictions.append(rows)
                metrics.append({"block": block, "target": target.name, "candidate": config.name,
                                "stage": "training", **classification_metrics(used[target.column], predict(fitted, used, config))})
                metrics.append({"block": block, "target": target.name, "candidate": config.name,
                                "stage": "outer", **classification_metrics(test[target.column], probability)})
                for objective, name in chosen.items():
                    if config.name == name:
                        selected.append(rows.assign(selector=objective))
            print(f"{block} {target.name}: {chosen}; train {len(train)}, later {len(test)}", flush=True)
        pd.concat(trials).to_csv(directory / "inner_trials.csv", index=False)
        pd.concat(all_predictions).to_csv(directory / "all_predictions.csv", index=False)
        pd.concat(selected).to_csv(directory / "selected_predictions.csv", index=False)
        pd.DataFrame(metrics).to_csv(directory / "fit_metrics.csv", index=False)
        rule_trial, rule_outer, best = replay_rules(frame, start, min(stop-pd.Timedelta(days=1), END))
        rule_trial.to_csv(directory / "rule_trials.csv", index=False)
        rule_outer.to_csv(directory / "rule_outer.csv", index=False)
        save_backtest(directory / "selected_rule", best)
        save_json(directory / "complete.json", {"completed_utc": datetime.now(timezone.utc)})
    for name in ("inner_trials", "all_predictions", "selected_predictions", "fit_metrics", "rule_trials", "rule_outer"):
        pd.concat([pd.read_csv(p) for p in sorted((out / "blocks").glob(f"*/{name}.csv"))]).to_csv(out / f"{name}.csv", index=False)
    execute_selected(frame, out)
    verify_original(root)
    if hashes != input_hashes(root):
        raise RuntimeError("Round2 source/data changed during replay; completion withheld")
    save_json(out / "complete.json", {"completed_utc": datetime.now(timezone.utc), "input_hashes": hashes,
                                      "original_preserved": True, "new_unseen_test": False})
    print("Round2 replay complete; all results exploratory, original study preserved", flush=True)


def replay_rules(frame: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp):
    history = frame[frame.index < start].tail(252)
    training_rows, later_rows, eligible_rules = [], [], []
    for order, config in enumerate(rule_registry()):
        train = evaluate_rule(frame, config, history.index.min(), history.index.max())
        metrics = train["metrics"]
        passes = (metrics["trades"] >= 12 and (metrics["average_trade_return"] or 0) > 0
                  and metrics["max_drawdown"] <= 0.30 and metrics["annualized_sharpe"] is not None)
        training_rows.append({"block": str(start.date()), "order": order, "name": config["name"],
                              "train_start": history.index.min(), "train_end": history.index.max(),
                              "passed": passes, **metrics})
        if passes:
            eligible_rules.append((metrics["annualized_sharpe"], -order, config))
        later = evaluate_rule(frame, config, start, end)
        later_rows.append({"block": str(start.date()), "name": config["name"], **later["metrics"]})
    winner = max(eligible_rules, key=lambda row: (row[0], row[1]))[2] if eligible_rules else None
    chosen = evaluate_rule(frame, winner, start, end)
    chosen["metrics"]["selected_rule"] = winner["name"] if winner else None
    return pd.DataFrame(training_rows), pd.DataFrame(later_rows), chosen


def execute_selected(frame: pd.DataFrame, out: Path):
    predictions = pd.read_csv(out / "selected_predictions.csv", parse_dates=["date"])
    bars = frame.loc[START:END]
    scores = []
    for (target, selector), group in predictions.groupby(["target", "selector"]):
        horizon = int(group["horizon"].iloc[0])
        p = group.set_index("date")["probability"].sort_index()
        threshold = 0.3 if target == "pop_5" else 0.35 if target == "barrier_5" else 0.5
        for cost in (0, 5, 10, 25, 50):
            kwargs = {"stop_atr": 1.0, "target_atr": 2.0, "atr": bars["atr_14"]} if target == "barrier_5" else {}
            result = simulate_long_only(bars, p, horizon=horizon, threshold=threshold, cost_bps=cost, **kwargs)
            scores.append({"target": target, "selector": selector, "threshold": threshold,
                           "cost_bps": cost, **result["metrics"]})
            save_backtest(out / "trades" / target / selector / f"cost_{cost}", result)
    pd.DataFrame(scores).to_csv(out / "cost_sensitivity.csv", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[5])
    run(parser.parse_args().root)
