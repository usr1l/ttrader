"""Assess saved exploratory replay outputs; this module never fits models."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.research.gme.assessment import ratio_interval
from app.research.gme.data import research_root
from app.research.gme.execution import TRADE_COLUMNS
from app.research.gme.study import save_json
from app.research.gme.validation import block_bootstrap, classification_metrics

PERIODS = ("all_2023_2026", "2023_2025", "2026")
BASELINES = {
    "prior_252": "prior_252",
    "baseline_logit_w252": "logit_baseline_C0.1_w252",
    "baseline_logit_w504": "logit_baseline_C0.1_w504",
}


def round2_root(root: Path) -> Path:
    root = Path(root).resolve()
    if root.name == "round2" and root.parent.name == "gme":
        return root
    return research_root(root) / "round2"


def require_complete(root: Path) -> Path:
    root = round2_root(root)
    if not (root / "complete.json").exists():
        raise RuntimeError("Complete the recorded round-two replay before assessment or plotting")
    return root


def period_rows(frame: pd.DataFrame, period: str) -> pd.DataFrame:
    if period == "all_2023_2026":
        return frame
    if period == "2023_2025":
        return frame[frame["date"].dt.year < 2026]
    return frame[frame["date"].dt.year == int(period)]


def aligned(left: pd.DataFrame, right: pd.DataFrame) -> pd.DataFrame:
    """Require complete paired observations rather than silently inner joining."""
    left, right = left.sort_values("date"), right.sort_values("date")
    if left["date"].duplicated().any() or right["date"].duplicated().any():
        raise ValueError("Duplicate forecast dates within one target/model")
    if not left["date"].reset_index(drop=True).equals(right["date"].reset_index(drop=True)):
        raise ValueError("Paired models do not have identical forecast dates")
    if not np.array_equal(left["actual"].to_numpy(), right["actual"].to_numpy()):
        raise ValueError("Paired models disagree about realized labels")
    result = left.copy()
    result["reference_probability"] = right["probability"].to_numpy()
    return result


def paired_gains(frame: pd.DataFrame) -> dict[str, Any]:
    y, p, base = (frame[c].to_numpy(dtype=float) for c in ("actual", "probability", "reference_probability"))
    accuracy = ((p >= 0.5) == y).astype(float) - ((base >= 0.5) == y).astype(float)
    brier = (base-y)**2 - (p-y)**2
    accuracy_ci, brier_ci = block_bootstrap(accuracy), block_bootstrap(brier)
    return {"paired_n": len(frame), "accuracy_gain": float(accuracy.mean()),
            "accuracy_gain_lo": accuracy_ci[0], "accuracy_gain_hi": accuracy_ci[1],
            "brier_gain": float(brier.mean()), "brier_gain_lo": brier_ci[0], "brier_gain_hi": brier_ci[1]}


def score(frame: pd.DataFrame) -> dict[str, Any]:
    result = classification_metrics(frame["actual"], frame["probability"])
    result["positive_predictions"] = result.get("tp", 0) + result.get("fp", 0)
    result["negative_predictions"] = result.get("tn", 0) + result.get("fn", 0)
    result["positive_outcomes"] = int(frame["actual"].sum())
    return result


def _coverage(frame: pd.DataFrame, target: str, selector: str, period: str):
    y, p = frame["actual"].to_numpy(), frame["probability"].to_numpy()
    correct = ((p >= 0.5) == y).astype(float)
    rows = []
    for threshold in (0.5, 0.55, 0.6, 0.65, 0.7, 0.8, 0.9):
        keep = np.maximum(p, 1-p) >= threshold
        positive = keep & (p >= 0.5)
        interval = ratio_interval(correct * keep, keep.astype(float))
        rows.append({"target": target, "selector": selector, "period": period,
                     "threshold": threshold, "n": len(frame), "selected_n": int(keep.sum()),
                     "coverage": float(keep.mean()), "accuracy": float(correct[keep].mean()) if keep.any() else None,
                     "accuracy_lo": interval[0], "accuracy_hi": interval[1],
                     "positive_predictions": int(positive.sum()),
                     "negative_predictions": int((keep & (p < 0.5)).sum()),
                     "positive_precision": float(y[positive].mean()) if positive.any() else None,
                     "positive_recall": float(y[positive].sum()/y.sum()) if y.sum() else None})
    return rows


def combine_rule_equity(root: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any], list[dict[str, Any]]]:
    """Compound separately closed quarterly policies using marked equity.

    The replay forces each selected rule flat by its quarter's end. Remove later
    initial rows, retain actual cash sessions, and scale each segment's capital.
    Quarterly Sharpe values are never averaged into a portfolio Sharpe.
    """
    curves, trades, selections = [], [], []
    wealth = 1.0
    for directory in sorted((root / "blocks").glob("*/selected_rule")):
        curve = pd.read_csv(directory / "equity.csv", parse_dates=["date"])
        ledger = pd.read_csv(directory / "trades.csv")
        metrics = json.loads((directory / "metrics.json").read_text())
        if curve.empty or not np.isclose(curve.iloc[0]["equity"], 1.0):
            raise ValueError(f"Quarterly rule curve does not begin at unit equity: {directory}")
        scale = wealth
        for column in ("equity", "cash", "position_value", "shares"):
            curve[column] *= scale
        if curves:
            curve = curve.loc[~curve["is_initial"].astype(bool)].copy()
        wealth = float(curve.iloc[-1]["equity"])
        curve["block"] = directory.parent.name
        curves.append(curve)
        if len(ledger):
            for column in ("shares", "net_pnl", "entry_cost", "exit_cost"):
                ledger[column] *= scale
            ledger["block"] = directory.parent.name
            ledger["rule_name"] = metrics.get("selected_rule")
            trades.append(ledger)
        selections.append({"block": directory.parent.name, "selected_rule": metrics.get("selected_rule"),
                           "trades": int(metrics["trades"]), "quarter_return": metrics["total_return"],
                           "quarter_drawdown": metrics["max_drawdown"], "quarter_sharpe": metrics["annualized_sharpe"]})
    if not curves:
        raise ValueError("No completed quarterly selected-rule equity curves")
    equity = pd.concat(curves, ignore_index=True)
    if equity["date"].duplicated().any() or not equity["date"].is_monotonic_increasing:
        raise ValueError("Quarterly rule curves overlap or are out of sequence")
    equity["daily_return"] = equity["equity"].pct_change(fill_method=None).fillna(0.0)
    equity["drawdown"] = 1-equity["equity"]/equity["equity"].cummax()
    sessions = equity.loc[~equity["is_initial"].astype(bool)]
    daily = sessions["daily_return"]
    std = daily.std(ddof=1)
    ledger = pd.concat(trades, ignore_index=True) if trades else pd.DataFrame(columns=[*TRADE_COLUMNS, "block", "rule_name"])
    positive_pnl = float(ledger.loc[ledger["net_pnl"] > 0, "net_pnl"].sum()) if len(ledger) else 0.0
    negative_pnl = float(-ledger.loc[ledger["net_pnl"] < 0, "net_pnl"].sum()) if len(ledger) else 0.0
    metrics = {"status": "exploratory replay of inspected history", "trades": len(ledger),
               "total_return": wealth-1, "max_drawdown": float(equity["drawdown"].max()),
               "annualized_sharpe": float(daily.mean()/std*np.sqrt(252)) if std > 0 else None,
               "exposure": float(sessions["exposed"].mean()),
               "win_rate": float((ledger["net_return"] > 0).mean()) if len(ledger) else None,
               "profit_factor": positive_pnl/negative_pnl if negative_pnl > 0 else None,
               "mean_trade_return": float(ledger["net_return"].mean()) if len(ledger) else None,
               "active_quarters": sum(row["selected_rule"] is not None for row in selections),
               "quarter_count": len(selections), "cost_bps_per_side": 10,
               "boundary_policy": "each quarter begins flat; incomplete planned exits are skipped"}
    return equity, ledger, metrics, selections


def assess(root: Path) -> dict[str, Any]:
    root = require_complete(root)
    selected = pd.read_csv(root / "selected_predictions.csv", parse_dates=["date", "label_end"])
    all_predictions = pd.read_csv(root / "all_predictions.csv", parse_dates=["date", "label_end"])
    report = root / "report"
    report.mkdir(exist_ok=True)
    metrics, annual, coverage, comparisons = [], [], [], []
    for target in selected["target"].unique():
        target_all = all_predictions.loc[all_predictions["target"] == target]
        references = {name: target_all.loc[target_all["candidate"] == candidate] for name, candidate in BASELINES.items()}
        for name, reference in references.items():
            if reference.empty:
                raise ValueError(f"Missing required reference {name} for {target}")
        models = {f"selected_{selector}": group for selector, group in selected.loc[selected["target"] == target].groupby("selector")}
        models.update(references)
        template = references["prior_252"]
        models["always_up"] = template.assign(probability=1.0)
        models["always_down"] = template.assign(probability=0.0)
        for name, frame in models.items():
            frame = aligned(frame, references["prior_252"]).sort_values("date")
            for period in PERIODS:
                rows = period_rows(frame, period)
                if rows.empty:
                    continue
                metrics.append({"target": target, "model": name, "period": period,
                                **score(rows), **paired_gains(rows)})
                if name.startswith("selected_"):
                    selector = name.removeprefix("selected_")
                    coverage.extend(_coverage(rows, target, selector, period))
                    for reference_name, reference in references.items():
                        paired = aligned(rows, period_rows(reference, period))
                        comparisons.append({"target": target, "selector": selector, "period": period,
                                            "reference": reference_name, **paired_gains(paired)})
            for year, rows in frame.groupby(frame["date"].dt.year):
                annual.append({"target": target, "model": name, "year": int(year), **score(rows), **paired_gains(rows)})
    ablations, fixed = [], []
    registry = json.loads((root / "candidate_registry.json").read_text())
    feature_sets = list(registry["feature_sets"])
    for target in selected["target"].unique():
        target_all = all_predictions.loc[all_predictions["target"] == target]
        for window in (252, 504):
            base_name = f"logit_baseline_C0.1_w{window}"
            reference = target_all.loc[target_all["candidate"] == base_name]
            for features in feature_sets:
                candidate = f"logit_{features}_C0.1_w{window}"
                rows = target_all.loc[target_all["candidate"] == candidate]
                paired = aligned(rows, reference)
                for period in (*PERIODS, "2023", "2024", "2025"):
                    part = period_rows(paired, period)
                    if period in PERIODS:
                        fixed.append({"target": target, "feature_set": features, "window": window,
                                      "candidate": candidate, "period": period, **score(part)})
                    if features != "baseline":
                        ablations.append({"target": target, "feature_set": features, "window": window,
                                          "period": period, "reference": base_name, **paired_gains(part),
                                          "model_brier": float(np.mean((part["probability"]-part["actual"])**2)),
                                          "reference_brier": float(np.mean((part["reference_probability"]-part["actual"])**2))})
    equity, ledger, rule_metrics, rule_selections = combine_rule_equity(root)
    equity.to_csv(report / "adaptive_rule_equity.csv", index=False)
    ledger.to_csv(report / "adaptive_rule_trades.csv", index=False)
    save_json(report / "adaptive_rule_metrics.json", rule_metrics)
    pd.DataFrame(rule_selections).to_csv(report / "adaptive_rule_selections.csv", index=False)
    rules = pd.read_csv(root / "rule_outer.csv")
    rule_ranking = []
    for name, rows in rules.groupby("name", sort=False):
        count = int(rows["trades"].sum())
        rule_ranking.append({"name": name, "trades": count,
                             "compounded_quarter_return": float(np.prod(1+rows["total_return"])-1),
                             "win_rate": float((rows["win_rate"].fillna(0)*rows["trades"]).sum()/count) if count else None,
                             "worst_quarter_drawdown": float(rows["max_drawdown"].max()),
                             "positive_quarters": int((rows["total_return"] > 0).sum()),
                             "quarter_count": len(rows), "post_hoc_ranking": True})
    rule_trials = pd.read_csv(root / "rule_trials.csv")
    gates = rule_trials.groupby("block")["passed"].agg(["sum", "count"]).reset_index().rename(columns={"sum": "passing_rules", "count": "tested_rules"})
    for name, rows in (("metrics", metrics), ("annual", annual), ("coverage", coverage),
                       ("paired_comparisons", comparisons), ("paired_ablations", ablations),
                       ("fixed_parameters", fixed), ("fixed_rule_ranking", rule_ranking)):
        pd.DataFrame(rows).to_csv(report / f"{name}.csv", index=False)
    gates.to_csv(report / "rule_gates.csv", index=False)
    summary = {
        "generated_utc": datetime.now(timezone.utc), "status": "exploratory replay of previously inspected history",
        "new_unseen_test": False, "classification": metrics, "annual": annual,
        "paired_comparisons": comparisons, "paired_ablations": ablations, "coverage": coverage,
        "fixed_parameter_metrics": fixed, "adaptive_rule_metrics": rule_metrics,
        "adaptive_rule_selections": rule_selections, "rule_gates": gates.to_dict("records"),
        "fixed_rule_ranking": rule_ranking,
        "selection_counts": selected.groupby(["target", "selector", "block", "candidate"]).size().reset_index(name="forecasts").to_dict("records"),
        "candidate_count": len(registry["candidates"]),
        "uncertainty": "2000 moving-block bootstrap resamples, 20 observations per block; descriptive, no multiple-search correction",
        "warnings": ["All periods have been inspected, including 2026", "Five-session forecast windows overlap",
                     "Confidence coverage includes confident negative calls", "Fixed-rule ranking is post hoc; adaptive rule selection uses earlier quarters",
                     "Worst quarterly fixed-rule drawdown is not full-period portfolio drawdown", "Tiny selected samples can yield degenerate bootstrap intervals"],
    }
    save_json(report / "assessment.json", summary)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[5])
    result = assess(parser.parse_args().root)
    print(json.dumps({"status": result["status"], "candidates": result["candidate_count"], "assessment_written": True}))
