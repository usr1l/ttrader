"""Render saved GME study results without fitting models or selecting policies.

Run only after the frozen final evaluation has completed. Inputs are persisted
predictions and backtests; missing artifacts never become substitute data.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
import numpy as np
import pandas as pd

from app.research.gme.data import research_root


TARGETS = ("direction_1", "direction_5", "close_direction_1", "pop_5")
LABELS = {
    "direction_1": "Next open to\nnext close",
    "direction_5": "Next open to\nfifth close",
    "close_direction_1": "Signal close to\nnext close",
    "pop_5": "Touch +10% within\nfive sessions",
}
SHORT_LABELS = {
    "direction_1": "1-session entry-to-close direction",
    "direction_5": "5-session entry-to-close direction",
    "close_direction_1": "Next close-to-close direction",
    "pop_5": "+10% touch within 5 sessions",
}
COLORS = {"fit": "#A3ABB4", "dev": "#147D92", "final": "#CE6B2E", "base": "#70459C", "cash": "#485260"}
THRESHOLDS = (0.50, 0.55, 0.60, 0.65, 0.70, 0.80, 0.90)


def _csv(root: Path, relative: str, columns: set[str], *, dates: tuple[str, ...] = ()) -> pd.DataFrame:
    path = root / relative
    if not path.exists():
        raise FileNotFoundError(f"Missing study artifact: {path}. Complete the corresponding recorded study phase before plotting.")
    frame = pd.read_csv(path)
    missing = columns.difference(frame.columns)
    if missing:
        raise ValueError(f"{path}: missing columns {sorted(missing)}. Check that plotting and study artifact versions match.")
    for column in dates:
        frame[column] = pd.to_datetime(frame[column], errors="raise")
    return frame


def _json(root: Path, relative: str) -> dict[str, Any]:
    path = root / relative
    if not path.exists():
        raise FileNotFoundError(f"Missing study artifact: {path}. Finish or inspect the recorded study phase before plotting.")
    return json.loads(path.read_text())


def _target(frame: pd.DataFrame, target: str) -> pd.DataFrame:
    selected = frame.loc[frame.target == target].copy()
    if selected.empty:
        raise ValueError(f"Artifact has no observations for required target {target}")
    return selected


def _accuracy(frame: pd.DataFrame, probability: str = "probability") -> float:
    return float(np.mean((frame[probability].to_numpy() >= 0.5) == frame.actual.to_numpy()))


def _finish(figure: Figure, note: str) -> Figure:
    figure.text(0.02, 0.012, note, fontsize=8, color="#4A5560", va="bottom")
    figure.tight_layout(rect=(0, 0.065, 1, 0.95))
    return figure


def _stage_figure(development: pd.DataFrame, final: pd.DataFrame, fit: pd.DataFrame, metrics: pd.DataFrame) -> Figure:
    figure, axis = plt.subplots(figsize=(13, 7))
    x = np.arange(len(TARGETS))
    final_selected = metrics.loc[metrics.model == "selected"].set_index("target")
    final_down = metrics.loc[metrics.model == "always_down"].set_index("target")
    final_up = metrics.loc[metrics.model == "always_up"].set_index("target")
    fit = fit.set_index("target")
    groups = (
        ("Pre-2026 training fit of frozen model", [fit.loc[t, "accuracy"] for t in TARGETS], COLORS["fit"]),
        ("Selected walk-forward, 2023-2025", [_accuracy(_target(development, t)) for t in TARGETS], COLORS["dev"]),
        ("Frozen 2026 test", [final_selected.loc[t, "accuracy"] for t in TARGETS], COLORS["final"]),
        ("Always not-up / no-pop, 2026", [final_down.loc[t, "accuracy"] for t in TARGETS], COLORS["base"]),
        ("Always up / pop, 2026", [final_up.loc[t, "accuracy"] for t in TARGETS], "#6B8170"),
    )
    width = 0.15
    for i, (label, values, color) in enumerate(groups):
        bars = axis.bar(x + (i - 2) * width, np.array(values) * 100, width, label=label, color=color)
        axis.bar_label(bars, fmt="%.1f", fontsize=8, padding=2)
    axis.set_xticks(x, [f"{LABELS[t]}\ndev n={len(_target(development, t))}; final n={len(_target(final, t))}" for t in TARGETS], fontsize=9)
    axis.set_ylim(0, 112)
    axis.set_ylabel("Classification accuracy (%)")
    axis.grid(axis="y", alpha=0.2)
    axis.legend(loc="upper center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=8)
    figure.suptitle("Training fit, chronological development, and frozen final accuracy", fontsize=14)
    return _finish(figure, "Training fit is in-sample. Development models change by quarter; the final model was frozen using pre-2026 data.\nAlways no-pop can score highly when pops are rare. Compare class balance, recall, Brier loss, and prediction coverage.")


def _controls_figure(controls: pd.DataFrame) -> Figure:
    figure, axes = plt.subplots(1, 2, figsize=(13, 6))
    x = np.arange(len(TARGETS))
    for axis, metric, title in zip(axes, ("accuracy", "brier"), ("Accuracy", "Brier loss, lower is better"), strict=True):
        scale = 100 if metric == "accuracy" else 1
        fitted, later, shuffled, intervals = [], [], [], []
        for target in TARGETS:
            group = _target(controls, target)
            tree = group.loc[group.control == "unrestricted_tree"].set_index("stage")
            fitted.append(float(tree.loc["training", metric]) * scale)
            later.append(float(tree.loc["later_2023_2025", metric]) * scale)
            null = group.loc[group.control == "shuffled_training_labels", metric].to_numpy() * scale
            if not len(null):
                raise ValueError(f"No shuffled-label control observations for {target}")
            shuffled.append(float(null.mean()))
            intervals.append([float(null.mean() - null.min()), float(null.max() - null.mean())])
        axis.bar(x - 0.25, fitted, 0.24, color=COLORS["fit"], label="Unrestricted tree: training fit")
        axis.bar(x, later, 0.24, color=COLORS["final"], label="Same tree: later 2023-2025")
        axis.bar(x + 0.25, shuffled, 0.24, color=COLORS["dev"], label="Shuffled training labels: later mean", yerr=np.array(intervals).T, capsize=3)
        axis.set_xticks(x, [LABELS[t] for t in TARGETS], fontsize=8)
        axis.set_title(title)
        axis.set_ylim(0, 105 if metric == "accuracy" else 1)
        axis.grid(axis="y", alpha=0.2)
    axes[0].set_ylabel("Accuracy (%)")
    axes[1].legend(loc="upper left", fontsize=8)
    figure.suptitle("Memorization and shuffled-label controls", fontsize=14)
    return _finish(figure, "Controls fit only the initial training period and score later 2023-2025 observations. They are excluded from model selection.\nShuffled-label bars show means; whiskers span the observed control runs, not statistical confidence intervals.")


def _calibration_figure(final: pd.DataFrame) -> Figure:
    figure, axes = plt.subplots(2, 2, figsize=(11, 10), sharex=True, sharey=True)
    edges = np.linspace(0, 1, 11)
    for target, axis in zip(TARGETS, axes.flat, strict=True):
        group = _target(final, target)
        p, actual = group.probability.to_numpy(), group.actual.to_numpy()
        bins = np.minimum(np.searchsorted(edges, p, side="right") - 1, 9)
        means, frequencies, counts = [], [], []
        for bin_id in range(10):
            selected = bins == bin_id
            if selected.any():
                means.append(float(p[selected].mean()))
                frequencies.append(float(actual[selected].mean()))
                counts.append(int(selected.sum()))
        axis.plot([0, 1], [0, 1], color="#858D97", linestyle="--", linewidth=1)
        axis.plot(means, frequencies, color=COLORS["final"], alpha=0.6, linewidth=1)
        axis.scatter(means, frequencies, s=np.array(counts) * 3 + 12, color=COLORS["final"], alpha=0.75)
        for x, y, n in zip(means, frequencies, counts, strict=True):
            axis.annotate(str(n), (x, y), xytext=(4, 4), textcoords="offset points", fontsize=8)
        base = float(actual.mean())
        axis.axhline(base, color=COLORS["base"], linestyle=":", linewidth=1)
        axis.set_title(f"{SHORT_LABELS[target]}\nn={len(group)}; observed positive rate {base:.1%}", fontsize=10)
        axis.set_xlim(-0.03, 1.03)
        axis.set_ylim(-0.03, 1.03)
        axis.set_xlabel("Mean predicted event probability")
        axis.set_ylabel("Observed event frequency")
        axis.grid(alpha=0.2)
    figure.suptitle("Frozen 2026 probability calibration", fontsize=14)
    return _finish(figure, "Fixed 0.10-wide probability bins; empty bins are omitted. Labels show bin counts; marker area scales with count.\nDiagonal: perfect calibration. Dotted line: overall event frequency. Small bins and overlapping five-session labels limit interpretation.")


def _coverage_figure(final: pd.DataFrame, freeze: dict[str, Any]) -> Figure:
    figure, axes = plt.subplots(2, 2, figsize=(12, 10), sharex=True, sharey=True)
    for target, axis in zip(TARGETS, axes.flat, strict=True):
        group = _target(final, target)
        p, actual = group.probability.to_numpy(), group.actual.to_numpy()
        confidence = np.maximum(p, 1 - p)
        points: dict[tuple[float, float, int], list[float]] = {}
        diagnostic_rows = ["min c    n    cover    accuracy"]
        for threshold in THRESHOLDS:
            selected = confidence >= threshold
            if selected.any():
                accuracy = float(((p[selected] >= 0.5) == actual[selected]).mean())
                key = (100 * float(selected.mean()), 100 * accuracy, int(selected.sum()))
                points.setdefault(key, []).append(threshold)
                diagnostic_rows.append(f"{threshold:.2f}  {int(selected.sum()):3d}   {selected.mean():5.1%}     {accuracy:5.1%}")
            else:
                diagnostic_rows.append(f"{threshold:.2f}    0    0.0%        n/a")
        coordinates = list(points)
        if coordinates:
            axis.plot([p[0] for p in coordinates], [p[1] for p in coordinates], "o-", color=COLORS["final"])
        axis.text(0.03, 0.69 if target == "pop_5" else 0.95, "\n".join(diagnostic_rows),
                  transform=axis.transAxes, va="top", fontsize=8, fontfamily="monospace",
                  bbox={"facecolor": "white", "alpha": 0.9, "edgecolor": "#D5DAE0"})
        axis.axhline(100 * _accuracy(group), color="#858D97", linestyle=":", linewidth=1)
        threshold = freeze["selections"][target]["threshold"]
        if threshold is None:
            gate_note = "Frozen trading gate: NO_TRADE"
        else:
            gate_note = f"Frozen long-entry gate: p >= {threshold:g}"
        axis.set_title(f"{SHORT_LABELS[target]}\n{gate_note}", fontsize=10)
        axis.set_xlim(-3, 113)
        axis.set_ylim(0, 110)
        axis.set_xlabel("Predictions retained (% of eligible final days)")
        axis.set_ylabel("Accuracy on retained predictions (%)")
        axis.grid(alpha=0.2)
    figure.suptitle("Accuracy versus prediction coverage, diagnostic thresholds only", fontsize=14)
    return _finish(figure, "Retain a prediction when max(p, 1-p) reaches the labeled confidence threshold. No prediction produces no accuracy estimate.\nThese curves do not select a new trading threshold. Pop accuracy includes correct no-pop calls; it is not positive-pop precision.")


def _prices_figure(regression: pd.DataFrame) -> Figure:
    figure, axes = plt.subplots(2, 1, figsize=(13, 10), sharex=True)
    for horizon, axis in zip((1, 5), axes, strict=True):
        group = regression.loc[regression.horizon == horizon].sort_values("date")
        if group.empty:
            raise ValueError(f"No final price forecasts for horizon {horizon}")
        actual_price = group.close.to_numpy() * (1 + group.actual.to_numpy())
        axis.fill_between(group.date, group.price_q10, group.price_q90, color=COLORS["dev"], alpha=0.18, label="Estimated 10th to 90th percentiles")
        axis.plot(group.date, group.price_q50, color=COLORS["dev"], linewidth=1.1, label="Predicted median future close")
        axis.plot(group.date, actual_price, color=COLORS["final"], linewidth=0.9, alpha=0.9, label="Realized future close")
        coverage = float(((group.actual >= group.q10) & (group.actual <= group.q90)).mean())
        price_mae = float(np.mean(np.abs(actual_price - group.price_q50)))
        unchanged_mae = float(np.mean(np.abs(actual_price - group.close)))
        axis.set_title(f"Closing price {horizon} session(s) after signal | n={len(group)} | observed interval coverage {coverage:.1%}\nMedian price MAE USD {price_mae:.2f}; unchanged-close baseline MAE USD {unchanged_mae:.2f}", fontsize=10)
        axis.set_ylabel("Future closing share price ($)")
        axis.grid(alpha=0.2)
        axis.legend(loc="upper left", fontsize=8)
    axes[1].set_xlabel("Signal date; realized values belong to the following 1st or 5th session")
    axes[1].xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    axes[1].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    figure.suptitle("Frozen 2026 closing-price forecasts and nominal 80% intervals", fontsize=14)
    return _finish(figure, "Forecasts use the signal day's close as their price anchor. Visual tracking can occur even without forecasting skill; compare errors.\nBands concern the future closing price, not every intraday high/low. An 80% nominal band need not achieve 80% observed coverage.")


def _execution_figure(root: Path, costs: pd.DataFrame, freeze: dict[str, Any]) -> Figure:
    figure, axes = plt.subplots(4, 2, figsize=(13, 15), gridspec_kw={"width_ratios": [1.5, 1]})
    selected_rule = None
    if freeze.get("selected_rule") is not None:
        selected_rule = _csv(root, "final/selected_rule/equity.csv", {"date", "equity"}, dates=("date",))
    for row, target in enumerate(TARGETS):
        policy_path = f"final/policies/{target}/cost_10"
        policy = _csv(root, f"{policy_path}/equity.csv", {"date", "equity"}, dates=("date",))
        metrics = _json(root, f"{policy_path}/metrics.json")
        trades = _csv(root, f"{policy_path}/trades.csv", {"entry_date", "exit_date", "net_return"})
        if len(trades) != metrics["trades"]:
            raise ValueError(f"{policy_path}: saved trade count differs from metrics")
        benchmark = _csv(root, f"final/benchmarks/always_long_{target}/equity.csv", {"date", "equity"}, dates=("date",))
        axis, cost_axis = axes[row]
        gate = metrics["policy_gate"]
        policy_label = "Cash because development gate failed" if gate == "NO_TRADE" else "Frozen policy"
        axis.plot(policy.date, policy.equity, color=COLORS["final"], label=policy_label)
        axis.plot(benchmark.date, benchmark.equity, color=COLORS["dev"], label="Always long, same holding horizon", linewidth=1)
        if selected_rule is not None and target == "direction_5":
            axis.plot(selected_rule.date, selected_rule.equity, color=COLORS["base"], linewidth=1, linestyle="--", label="Development-selected 5-session rule")
        axis.axhline(1, color="#858D97", linestyle=":", linewidth=1)
        axis.set_title(f"{SHORT_LABELS[target]} | {gate} | {len(trades)} trades", fontsize=10)
        axis.set_ylabel("Equity per initial $1")
        axis.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
        axis.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        axis.legend(loc="best", fontsize=7)
        axis.grid(alpha=0.2)
        target_costs = _target(costs, target).sort_values("cost_bps_per_side")
        if gate == "NO_TRADE":
            if len(trades) or not np.allclose(target_costs.total_return, 0):
                raise ValueError(f"{policy_path}: NO_TRADE artifact contains active-trading results")
            cost_axis.set_axis_off()
            cost_axis.text(0.08, 0.73, "Development gate rejected this policy", transform=cost_axis.transAxes, fontsize=11)
            cost_axis.text(0.08, 0.54, "No trades at any cost assumption.\nCash return is 0% by construction.\nNo active strategy performance was demonstrated.", transform=cost_axis.transAxes, fontsize=10, va="top", linespacing=1.7)
            continue
        cost_axis.plot(target_costs.cost_bps_per_side, target_costs.total_return * 100, "o-", color=COLORS["final"])
        cost_axis.axhline(0, color="#858D97", linestyle=":", linewidth=1)
        cost_axis.set_xticks([0, 5, 10, 25, 50])
        cost_axis.set_xlabel("Assumed cost per side (basis points)", fontsize=9)
        cost_axis.set_ylabel("Net period return (%)")
        cost_axis.set_title("Same frozen policy at every cost", fontsize=10)
        cost_axis.grid(alpha=0.2)
    figure.suptitle("Frozen 2026 execution and cost sensitivity", fontsize=14)
    return _finish(figure, "Benchmarks assume 10 basis points per side, next-open entry, one long position at a time, and the recorded holding rules.\nNO_TRADE means the gate rejected trading; cash is not evidence of forecasting skill or zero-risk investing. No interest/distributions are modeled.")


def _years_figure(development: pd.DataFrame, final: pd.DataFrame) -> Figure:
    figure, axes = plt.subplots(2, 2, figsize=(12, 9), sharex=True, sharey=True)
    predictions = pd.concat([development, final], ignore_index=True)
    for target, axis in zip(TARGETS, axes.flat, strict=True):
        group = _target(predictions, target)
        years, accuracies, baseline, counts = [], [], [], []
        for year, observations in group.groupby(group.date.dt.year):
            years.append(int(year))
            accuracies.append(_accuracy(observations) * 100)
            baseline.append((1 - float(observations.actual.mean())) * 100)
            counts.append(len(observations))
        axis.axvspan(2025.5, 2026.5, color=COLORS["final"], alpha=0.08)
        axis.plot(years, accuracies, "o-", color=COLORS["dev"], label="Selected model predictions")
        axis.plot(years, baseline, "o:", color=COLORS["base"], label="Always not-up / no-pop")
        for year, accuracy, count in zip(years, accuracies, counts, strict=True):
            axis.annotate(f"n={count}", (year, accuracy), xytext=(0, 7), textcoords="offset points", ha="center", fontsize=8)
        axis.set_title(SHORT_LABELS[target], fontsize=10)
        axis.set_xticks(years, [str(year) + ("\nfrozen" if year >= 2026 else "") for year in years])
        axis.set_ylim(0, 105)
        axis.set_ylabel("Classification accuracy (%)")
        axis.grid(alpha=0.2)
    axes[0, 0].legend(loc="lower left", fontsize=8)
    figure.suptitle("Year-by-year performance and event-frequency baselines", fontsize=14)
    return _finish(figure, "2023-2025 use quarterly selected walk-forward models; shaded 2026 uses the one frozen model. Counts follow signal dates.\nYears reflect changing regimes and class balance. Overlapping five-session outcomes are not independent observations.")


def _ablation_figure(all_predictions: pd.DataFrame) -> Figure:
    figure, axes = plt.subplots(2, 1, figsize=(12, 9), sharex=True)
    x = np.arange(len(TARGETS))
    for axis, prefix, suffix, title in (
        (axes[0], "logit", "C0.1", "Fixed logistic regression, C=0.1"),
        (axes[1], "hist", "leaf50", "Fixed histogram boosting, minimum leaf=50"),
    ):
        scores = {"local": [], "market": [], "prevalence": []}
        counts = []
        for target in TARGETS:
            group = _target(all_predictions, target)
            local = group.loc[group.candidate == f"{prefix}_local_{suffix}"]
            market = group.loc[group.candidate == f"{prefix}_market_{suffix}"]
            paired = local.merge(market, on=["date", "target"], suffixes=("_local", "_market"), validate="one_to_one")
            if len(paired) != len(local) or len(paired) != len(market) or paired.empty:
                raise ValueError(f"Unmatched development rows for {prefix}/{target}; paired ablation cannot be plotted")
            if not (paired.actual_local == paired.actual_market).all():
                raise ValueError(f"Inconsistent actual outcomes for {prefix}/{target}")
            y = paired.actual_local.to_numpy()
            for name in ("local", "market"):
                scores[name].append(float(np.mean((paired[f"probability_{name}"].to_numpy() - y) ** 2)))
            scores["prevalence"].append(float(np.mean((paired.baseline_probability_local.to_numpy() - y) ** 2)))
            counts.append(len(paired))
        for i, (key, label, color) in enumerate((
            ("local", "GME price/volume only", COLORS["dev"]),
            ("market", "GME plus SPY/VIX", COLORS["final"]),
            ("prevalence", "Training-prevalence baseline", COLORS["fit"]),
        )):
            bars = axis.bar(x + (i - 1) * 0.25, scores[key], 0.24, color=color, label=label)
            axis.bar_label(bars, fmt="%.3f", fontsize=8, padding=2)
        axis.set_title(title)
        axis.set_ylabel("Mean Brier loss, lower is better")
        axis.set_xticks(x, [f"{LABELS[t]}\npaired n={n}" for t, n in zip(TARGETS, counts, strict=True)], fontsize=9)
        axis.set_ylim(bottom=0)
        axis.margins(y=0.18)
        axis.grid(axis="y", alpha=0.2)
    axes[0].legend(loc="upper right", fontsize=8)
    figure.suptitle("Does market context add value? Paired development comparisons", fontsize=14)
    return _finish(figure, "Fixed parameter configurations on the same 2023-2025 outer-test dates; these are not the best candidates chosen after inspection.\nA lower loss describes incremental performance in this sample. It does not establish causation or future reliability.")


def _rejected_policy_figure(root: Path) -> Figure:
    directory = "final/rejected_policy_diagnostics"
    costs = _csv(root, f"{directory}/diagnostic_costs.csv", {
        "target", "cost_bps_per_side", "total_return", "trades", "counterfactual_threshold", "diagnostic_status",
    })
    if not (costs.diagnostic_status == "unvalidated_rejected_policy").all():
        raise ValueError("Counterfactual artifacts lack the required rejected-policy designation")
    benchmark = _csv(root, "final/benchmarks/buy_hold/equity.csv", {"date", "equity"}, dates=("date",))
    benchmark_metrics = _json(root, "final/benchmarks/buy_hold/metrics.json")
    figure, axes = plt.subplots(2, 1, figsize=(13, 10))
    palette = ("#147D92", "#CE6B2E", "#70459C", "#5F8554")
    for target, color in zip(TARGETS, palette, strict=True):
        observations = _target(costs, target).sort_values("cost_bps_per_side")
        ten_bps = observations.loc[observations.cost_bps_per_side == 10]
        if len(ten_bps) != 1:
            raise ValueError(f"Counterfactual {target} needs exactly one 10-bps result")
        record = ten_bps.iloc[0]
        equity = _csv(root, f"{directory}/{target}/cost_10/equity.csv", {"date", "equity"}, dates=("date",))
        if not np.isclose(equity.equity.iloc[-1] - 1, record.total_return):
            raise ValueError(f"Counterfactual {target} equity and saved cost result disagree")
        threshold = record.counterfactual_threshold
        label = f"{SHORT_LABELS[target]}, p >= {threshold:g}, {int(record.trades)} trades"
        axes[0].plot(equity.date, equity.equity, color=color, label=label, linewidth=1.2)
        axes[1].plot(observations.cost_bps_per_side, observations.total_return * 100, "o-", color=color, label=SHORT_LABELS[target])
    axes[0].plot(benchmark.date, benchmark.equity, color="#303740", linestyle="--", linewidth=1.3,
                 label=f"Buy and hold, {benchmark_metrics['trades']} trade(s), 10 bps per side")
    axes[0].axhline(1, color="#858D97", linestyle=":", linewidth=1)
    axes[0].set_ylabel("Equity per initial $1, 10 bps per side")
    axes[0].xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    axes[0].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    axes[0].legend(loc="lower left", fontsize=8)
    axes[0].grid(alpha=0.2)
    axes[1].scatter([benchmark_metrics["cost_bps_per_side"]], [benchmark_metrics["total_return"] * 100],
                    marker="D", s=65, color="#303740", label="Buy-and-hold benchmark at 10 bps only", zorder=5)
    axes[1].axhline(0, color="#858D97", linestyle=":", linewidth=1)
    axes[1].set_xticks([0, 5, 10, 25, 50])
    axes[1].set_xlabel("Assumed execution cost per side (basis points)")
    axes[1].set_ylabel("Net period return (%)")
    axes[1].legend(loc="lower left", fontsize=8)
    axes[1].grid(alpha=0.2)
    figure.suptitle("Rejected-policy counterfactuals | exploratory diagnostics only\nAll four gates bypass the failed development criteria; frozen policy remains NO_TRADE", fontsize=13)
    return _finish(figure, "These are unvalidated counterfactual trades, not selected strategies. All four target policies appear, including losing results.\nEntry occurs at the next regular open; one long position at a time. Cost scenarios are assumptions; distributions and cash interest are excluded.")


def generate_plots(root: Path) -> list[Path]:
    root = research_root(root)
    if not (root / "final" / "complete.json").exists():
        raise RuntimeError("Final evaluation is not marked complete. Freeze and finish the authorized study evaluation before rendering final-result plots.")
    freeze = _json(root, "freeze.json")
    prediction_columns = {"date", "target", "actual", "probability", "baseline_probability", "candidate"}
    development = _csv(root, "development/predictions.csv", prediction_columns, dates=("date",))
    final = _csv(root, "final/predictions.csv", prediction_columns, dates=("date",))
    fit = _csv(root, "development/final_fit_metrics.csv", {"target", "accuracy"})
    metrics = _csv(root, "final/classification_metrics.csv", {"target", "model", "accuracy"})
    controls = _csv(root, "development/controls.csv", {"target", "control", "stage", "accuracy", "brier"})
    regression = _csv(root, "final/regression_predictions.csv", {"date", "horizon", "actual", "close", "q10", "q50", "q90", "price_q10", "price_q50", "price_q90"}, dates=("date",))
    costs = _csv(root, "final/cost_sensitivity.csv", {"target", "cost_bps_per_side", "total_return"})
    all_predictions = _csv(root, "development/all_candidate_predictions.csv", prediction_columns, dates=("date",))
    if (development.date >= pd.Timestamp("2026-01-01")).any() or (final.date < pd.Timestamp("2026-01-01")).any():
        raise ValueError("Development/final dates cross the declared boundary; inspect artifacts before plotting")
    destination = root / "report" / "figures"
    destination.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    with plt.rc_context({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False, "axes.spines.right": False}):
        figures = [
            ("accuracy_stages", _stage_figure(development, final, fit, metrics)),
            ("memorization_controls", _controls_figure(controls)),
            ("final_calibration", _calibration_figure(final)),
            ("accuracy_coverage", _coverage_figure(final, freeze)),
            ("price_forecasts", _prices_figure(regression)),
            ("equity_cost_sensitivity", _execution_figure(root, costs, freeze)),
            ("annual_accuracy", _years_figure(development, final)),
            ("market_feature_comparison", _ablation_figure(all_predictions)),
        ]
        if (root / "final" / "rejected_policy_diagnostics" / "complete.json").exists():
            figures.append(("rejected_policy_counterfactuals", _rejected_policy_figure(root)))
        pdf_path = root / "report" / "research_charts.pdf"
        with PdfPages(pdf_path) as pdf:
            pdf.infodict()["Title"] = "GME chronological forecasting study"
            pdf.infodict()["Subject"] = "Training fit, development tests, frozen final evaluation, and assumed-cost execution"
            for name, figure in figures:
                path = destination / f"{name}.png"
                figure.savefig(path, dpi=170)
                pdf.savefig(figure)
                plt.close(figure)
                outputs.append(path)
    outputs.append(pdf_path)
    return outputs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[4])
    args = parser.parse_args(argv)
    for path in generate_plots(args.root):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
