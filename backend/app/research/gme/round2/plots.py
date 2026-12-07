"""Standalone figures from completed round-two exploratory replay artifacts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
import numpy as np
import pandas as pd

from app.research.gme.round2.assessment import require_complete

TARGETS = ("direction_1", "direction_5", "close_direction_1", "pop_5", "barrier_5")
LABELS = {
    "direction_1": "Next open to\nnext close",
    "direction_5": "Next open to\nfifth close",
    "close_direction_1": "Today's close to\nnext close",
    "pop_5": "Touch +10%\nwithin 5 sessions",
    "barrier_5": "+2 ATR target before\n-1 ATR stop, 5 sessions",
}
SHORT = {key: value.replace("\n", " ") for key, value in LABELS.items()}
COLORS = {"brier": "#147D92", "accuracy": "#CE6B2E", "prior": "#70459C", "base252": "#647A61", "base504": "#919AA3"}
STATUS = "Exploratory replay of inspected history"


def read(root: Path, path: str, dates=()) -> pd.DataFrame:
    location = root / path
    if not location.exists():
        raise FileNotFoundError(f"Required completed-study artifact is missing: {location}")
    return pd.read_csv(location, parse_dates=list(dates))


def finish(fig: Figure, note: str, *, bottom=0.065) -> Figure:
    fig.text(0.02, 0.012, note, va="bottom", fontsize=8, color="#4A5560")
    fig.tight_layout(rect=(0, bottom, 1, 0.95))
    return fig


def accuracy_figure(metrics: pd.DataFrame) -> Figure:
    fig, axes = plt.subplots(2, 1, figsize=(14, 10))
    configs = (
        ("selected_brier", "Inner Brier selection", COLORS["brier"]),
        ("selected_accuracy", "Inner accuracy selection", COLORS["accuracy"]),
        ("prior_252", "Trailing class frequency", COLORS["prior"]),
        ("baseline_logit_w252", "Original features, logistic, 252", COLORS["base252"]),
        ("baseline_logit_w504", "Original features, logistic, 504", COLORS["base504"]),
    )
    x, width = np.arange(len(TARGETS)), 0.16
    for axis, period in zip(axes, ("2023_2025", "2026"), strict=True):
        rows = metrics.loc[metrics.period == period].set_index(["target", "model"])
        for i, (model, label, color) in enumerate(configs):
            values = [rows.loc[(target, model), "accuracy"] * 100 for target in TARGETS]
            bars = axis.bar(x+(i-2)*width, values, width, color=color, label=label)
            axis.bar_label(bars, fmt="%.1f", fontsize=7, padding=2)
        labels = [f"{LABELS[t]}\nn={int(rows.loc[(t, 'selected_brier'), 'n'])}" for t in TARGETS]
        axis.set_xticks(x, labels, fontsize=8)
        axis.set_ylim(0, 107)
        axis.set_ylabel("Accuracy (%)")
        axis.set_title(f"{period.replace('_', '-')} chronological replay; all dates previously inspected", fontsize=11)
        axis.grid(axis="y", alpha=0.2)
    axes[0].legend(ncol=3, fontsize=8, loc="upper center")
    fig.suptitle(f"{STATUS}: selected direction and event accuracy", fontsize=14)
    return finish(fig, "Selections use earlier chronological inner folds; this new experiment reuses history already inspected in the first study.\nEvent accuracy can be dominated by negative outcomes. Counts, balanced accuracy, precision and recall accompany the saved assessment.")


def ablation_figure(ablations: pd.DataFrame) -> Figure:
    fig, axes = plt.subplots(1, 2, figsize=(14, 8), sharey=True)
    rows = ablations.loc[ablations.period == "all_2023_2026"]
    groups = list(dict.fromkeys(rows.feature_set))
    maximum = max(float(rows.brier_gain.abs().max()*1000), 1.0)
    for axis, window in zip(axes, (252, 504), strict=True):
        values = rows.loc[rows.window == window].pivot(index="feature_set", columns="target", values="brier_gain").reindex(index=groups, columns=TARGETS)*1000
        im = axis.imshow(values, cmap="RdBu", vmin=-maximum, vmax=maximum, aspect="auto")
        for y in range(len(groups)):
            for x in range(len(TARGETS)):
                value = values.iloc[y, x]
                axis.text(x, y, f"{value:+.1f}", ha="center", va="center", fontsize=9,
                          color="white" if abs(value) > 0.55*maximum else "#202630")
        axis.set_xticks(range(len(TARGETS)), [LABELS[t] for t in TARGETS], rotation=25, ha="right", fontsize=8)
        axis.set_yticks(range(len(groups)), [g.removeprefix("baseline_").replace("_", " ") for g in groups], fontsize=10)
        axis.set_title(f"{window}-session fitting window; logistic C=0.1")
    fig.suptitle(f"{STATUS}: added-feature comparisons on identical dates", fontsize=14)
    fig.subplots_adjust(left=0.13, right=0.88, bottom=0.25, top=0.86, wspace=0.15)
    color_axis = fig.add_axes([0.90, 0.28, 0.015, 0.55])
    fig.colorbar(im, cax=color_axis, label="Baseline Brier loss minus added-features loss, x 1000")
    fig.text(0.02, 0.025, "Positive values favor the added inputs; negative values favor the original features. Each pair uses the same dates, labels, window and regularization.\nThese are repeated exploratory comparisons, not multiple-testing-adjusted discoveries. Paired intervals are preserved in paired_ablations.csv.", fontsize=8, color="#4A5560")
    return fig


def annual_figure(annual: pd.DataFrame) -> Figure:
    fig, axes = plt.subplots(2, 3, figsize=(14, 9), sharex=True)
    for target, axis in zip(TARGETS, axes.flat, strict=False):
        for selector, offset in (("brier", -0.06), ("accuracy", 0.06)):
            data = annual.loc[(annual.target == target) & (annual.model == f"selected_{selector}")].sort_values("year")
            center = data.accuracy_gain.to_numpy()*100
            lower, upper = data.accuracy_gain_lo.to_numpy()*100, data.accuracy_gain_hi.to_numpy()*100
            # Percentile intervals need not be centered on the point estimate.
            axis.vlines(data.year+offset, lower, upper, color=COLORS[selector], linewidth=2, alpha=0.7)
            axis.plot(data.year+offset, center, "o-", color=COLORS[selector], label=f"{selector.title()} selector")
        axis.axhline(0, color="#68717B", linestyle=":")
        axis.set_xticks([2023, 2024, 2025, 2026])
        axis.set_title(SHORT[target], fontsize=10)
        axis.set_ylabel("Accuracy gain versus prior_252 (pp)")
        axis.grid(alpha=0.2)
    axes.flat[-1].axis("off")
    handles, labels = axes.flat[0].get_legend_handles_labels()
    axes.flat[-1].legend(handles, labels, loc="upper left", fontsize=10)
    axes.flat[-1].text(0, 0.6, "Vertical lines: descriptive 95%\n20-observation block-bootstrap intervals.\n\nNo year is a new untouched test.\nFive-session targets overlap.", va="top", fontsize=11, transform=axes.flat[-1].transAxes)
    fig.suptitle(f"{STATUS}: yearly robustness", fontsize=14)
    return finish(fig, "Positive differences favor the selected model; zero means matching the trailing-frequency classifier.\nIntervals describe the observed replay and do not correct selection across all attempted configurations.")


def coverage_figure(coverage: pd.DataFrame) -> Figure:
    fig, axes = plt.subplots(2, 3, figsize=(15, 10), sharex=True, sharey=True)
    rows = coverage.loc[coverage.period == "2026"]
    for target, axis in zip(TARGETS, axes.flat, strict=False):
        summaries = []
        for selector in ("brier", "accuracy"):
            group = rows.loc[(rows.target == target) & (rows.selector == selector)].sort_values("threshold")
            valid = group.loc[group.selected_n > 0]
            axis.plot(valid.coverage*100, valid.accuracy*100, "o-", color=COLORS[selector], label=selector.title())
            summaries.append(f"{selector.title():8s}    n / accuracy")
            for threshold in (0.5, 0.6, 0.7, 0.9):
                row = group.loc[np.isclose(group.threshold, threshold)].iloc[0]
                accuracy = f"{row.accuracy:.1%}" if row.selected_n else "n/a"
                summaries.append(f"  c={threshold:.1f}: {int(row.selected_n):3d} / {accuracy}")
        axis.text(0.03, 0.04, "\n".join(summaries), transform=axis.transAxes, fontsize=7,
                  fontfamily="monospace", va="bottom", bbox={"facecolor": "white", "alpha": 0.9, "edgecolor": "#D6DBE1"})
        axis.set_title(SHORT[target], fontsize=10)
        axis.set_xlim(-3, 105)
        axis.set_ylim(0, 105)
        axis.set_xlabel("Predictions retained (%)")
        axis.set_ylabel("Accuracy on retained predictions (%)")
        axis.grid(alpha=0.2)
    axes.flat[-1].axis("off")
    handles, labels = axes.flat[0].get_legend_handles_labels()
    axes.flat[-1].legend(handles, labels, loc="upper left")
    axes.flat[-1].text(0, 0.6, "2026 inspected-history slice.\nConfidence = max(p, 1-p).\n\nThe retained sample includes\nconfident negative predictions.\nZero predictions has no accuracy.", va="top", fontsize=11, transform=axes.flat[-1].transAxes)
    fig.suptitle(f"{STATUS}: accuracy versus coverage", fontsize=14)
    return finish(fig, "Threshold curves are diagnostics, not selection of a new strategy. Tables show counts at four declared thresholds; all seven are in coverage.csv.\nTiny selected samples and correct no-event calls can create misleadingly high accuracy.")


def execution_figure(root: Path, costs: pd.DataFrame) -> Figure:
    fig, axes = plt.subplots(5, 2, figsize=(14, 17))
    for i, target in enumerate(TARGETS):
        for selector in ("brier", "accuracy"):
            equity = read(root, f"trades/{target}/{selector}/cost_10/equity.csv", dates=("date",))
            group = costs.loc[(costs.target == target) & (costs.selector == selector)].sort_values("cost_bps")
            at_ten = group.loc[group.cost_bps == 10].iloc[0]
            axes[i, 0].plot(equity.date, equity.equity, color=COLORS[selector],
                            label=f"{selector.title()}: {int(at_ten.trades)} trades")
            axes[i, 1].plot(group.cost_bps, group.total_return*100, "o-", color=COLORS[selector], label=selector.title())
        axes[i, 0].axhline(1, color="#78818C", linestyle=":")
        axes[i, 1].axhline(0, color="#78818C", linestyle=":")
        axes[i, 0].set_title(SHORT[target], fontsize=10)
        axes[i, 1].set_title("Cost sensitivity, same declared policy", fontsize=10)
        axes[i, 0].set_ylabel("Equity per initial unit")
        axes[i, 1].set_ylabel("Total return (%)")
        axes[i, 1].set_xticks([0, 5, 10, 25, 50])
        axes[i, 0].xaxis.set_major_locator(mdates.YearLocator())
        axes[i, 0].xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        for axis in axes[i]:
            axis.grid(alpha=0.2)
            axis.legend(fontsize=8, loc="best")
    axes[-1, 0].set_xlabel("Signal replay chronology; equity marked daily")
    axes[-1, 1].set_xlabel("Assumed cost per side (basis points)")
    fig.suptitle(f"{STATUS}: all model policies and cost scenarios", fontsize=14)
    return finish(fig, "Left: 10 bps per side, next-open entry, one long position at a time. Right: the same policy under each fixed cost assumption.\nDirection thresholds are 0.5, pop 0.3, barrier 0.35. Barrier execution uses -1 ATR stop/+2 ATR target. These are research simulations, not promoted signals.", bottom=0.045)


def window_figure(fixed: pd.DataFrame) -> Figure:
    fig, axes = plt.subplots(2, 1, figsize=(14, 10))
    configs = (("baseline", 252, "Original features, 252", COLORS["base252"]),
               ("baseline", 504, "Original features, 504", COLORS["base504"]),
               ("all", 252, "All added inputs, 252", COLORS["brier"]),
               ("all", 504, "All added inputs, 504", COLORS["accuracy"]))
    rows = fixed.loc[fixed.period == "all_2023_2026"].set_index(["target", "feature_set", "window"])
    x, width = np.arange(len(TARGETS)), 0.2
    for axis, metric, scale, title in ((axes[0], "accuracy", 100, "Accuracy (%)"), (axes[1], "brier", 1, "Brier loss; lower is better")):
        for i, (feature_set, window, label, color) in enumerate(configs):
            values = [rows.loc[(t, feature_set, window), metric]*scale for t in TARGETS]
            bars = axis.bar(x+(i-1.5)*width, values, width, color=color, label=label)
            axis.bar_label(bars, fmt="%.1f" if metric == "accuracy" else "%.3f", fontsize=8, padding=2)
        axis.set_xticks(x, [LABELS[t] for t in TARGETS], fontsize=9)
        axis.set_ylabel(title)
        axis.grid(axis="y", alpha=0.2)
    axes[0].set_ylim(0, 110)
    axes[0].legend(ncol=2, fontsize=9)
    fig.suptitle(f"{STATUS}: fitting-window comparison at fixed logistic C=0.1", fontsize=14)
    return finish(fig, "All four configurations are predeclared candidates scored on the same eligible dates. These bars do not select a new historical winner.\nA shorter fitting window adapts to recent observations but contains fewer training samples; the comparison estimates that tradeoff on inspected history.")


def barrier_figure(selected: pd.DataFrame, all_predictions: pd.DataFrame) -> Figure:
    fig, axes = plt.subplots(2, 2, figsize=(12, 10))
    selected = selected.loc[(selected.target == "barrier_5") & (selected.date.dt.year == 2026)]
    baseline = all_predictions.loc[(all_predictions.target == "barrier_5") & (all_predictions.candidate == "prior_252") & (all_predictions.date.dt.year == 2026)]
    for col, selector in enumerate(("brier", "accuracy")):
        group = selected.loc[selected.selector == selector]
        p, y = group.probability.to_numpy(), group.actual.to_numpy(dtype=int)
        bin_ids = np.minimum((p*10).astype(int), 9)
        means, observed, counts = [], [], []
        for bin_id in range(10):
            keep = bin_ids == bin_id
            if keep.any():
                means.append(float(p[keep].mean()))
                observed.append(float(y[keep].mean()))
                counts.append(int(keep.sum()))
        axis = axes[0, col]
        axis.plot([0, 1], [0, 1], color="#7D858E", linestyle="--")
        axis.plot(means, observed, "o-", color=COLORS[selector])
        axis.axhline(y.mean(), color=COLORS["prior"], linestyle=":", label=f"Event frequency {y.mean():.1%}")
        for x, z, count in zip(means, observed, counts, strict=True):
            axis.annotate(str(count), (x, z), xytext=(5, 5), textcoords="offset points", fontsize=9)
        axis.set(xlim=(-.03, 1.03), ylim=(-.03, 1.03), xlabel="Mean predicted probability", ylabel="Observed target-first frequency")
        axis.set_title(f"{selector.title()} selector, 2026 replay; n={len(group)}")
        axis.legend(fontsize=8)
        prediction = p >= .5
        matrix = np.array([[(~prediction & (y == 0)).sum(), (prediction & (y == 0)).sum()],
                           [(~prediction & (y == 1)).sum(), (prediction & (y == 1)).sum()]])
        axis = axes[1, col]
        axis.imshow(matrix, cmap="Blues", vmin=0, vmax=max(int(matrix.max()), 1))
        for row in range(2):
            for column in range(2):
                axis.text(column, row, str(matrix[row, column]), ha="center", va="center", fontsize=18,
                          color="white" if matrix[row, column] > matrix.max()/2 else "#26313B")
        axis.set_xticks([0, 1], ["Predict no target first", "Predict target first"], fontsize=9)
        axis.set_yticks([0, 1], ["Actual no target first", "Actual target first"], fontsize=9)
        accuracy = float((prediction == y).mean())
        baseline_accuracy = float(((baseline.probability >= .5) == baseline.actual).mean())
        axis.set_title(f"Classification cutoff 0.5: accuracy {accuracy:.1%}\nTrailing-frequency baseline {baseline_accuracy:.1%}", fontsize=10)
    fig.suptitle(f"{STATUS}: target-before-stop calibration and outcomes", fontsize=14)
    return finish(fig, "Target is +2 signal-date ATR before a -1 ATR stop within five sessions; stop-first for ambiguous daily bars. Bin labels show sample counts.\nConfusion uses classification cutoff 0.5; the separately declared trading threshold is 0.35. Neither threshold is selected by this figure.")


def rule_figure(root: Path) -> Figure:
    equity = read(root, "report/adaptive_rule_equity.csv", dates=("date",))
    metrics = json.loads((root / "report/adaptive_rule_metrics.json").read_text())
    ranking = read(root, "report/fixed_rule_ranking.csv").sort_values("compounded_quarter_return", ascending=False).head(8)
    fig, axes = plt.subplots(2, 1, figsize=(14, 11), gridspec_kw={"height_ratios": [1, 1.5]})
    axes[0].plot(equity.date, equity.equity, color=COLORS["brier"], label="Earlier-quarter gated selection")
    axes[0].axhline(1, color="#7D858E", linestyle=":", label="Cash, zero interest")
    axes[0].set_title(f"Adaptive selected rule: {metrics['trades']} trades; {metrics['active_quarters']}/{metrics['quarter_count']} active quarters\nCompounded return {metrics['total_return']:.1%}; daily-equity drawdown {metrics['max_drawdown']:.1%}", fontsize=11)
    axes[0].set_ylabel("Marked equity per initial unit")
    axes[0].grid(alpha=0.2)
    axes[0].legend(fontsize=9)
    labels = [f"{row['name']}\nn={int(row['trades'])}; worst quarterly DD {row['worst_quarter_drawdown']:.1%}" for _, row in ranking.iterrows()]
    bars = axes[1].barh(range(len(ranking)), ranking.compounded_quarter_return*100, color=COLORS["accuracy"])
    axes[1].set_yticks(range(len(ranking)), labels, fontsize=8)
    axes[1].invert_yaxis()
    axes[1].bar_label(bars, fmt="%.1f%%", padding=3, fontsize=9)
    axes[1].set_xlabel("Return from compounding quarterly fixed-rule returns (%)")
    axes[1].set_title("Post hoc ranking of eight fixed rules by full replay return; all 40 remain in the saved results", fontsize=10)
    axes[1].grid(axis="x", alpha=0.2)
    fig.suptitle(f"{STATUS}: adaptive rule selection and fixed-rule search", fontsize=14)
    return finish(fig, "Top: quarterly equity curves are compounded with cash sessions; global drawdown and Sharpe use the combined daily curve, not mean quarterly metrics.\nBottom: ranking on inspected outcomes is selection-biased. Worst quarterly DD is not full-period DD; high returns or win rates on few trades do not validate a rule.")


def generate_plots(root: Path) -> list[Path]:
    root = require_complete(root)
    if not (root / "report/assessment.json").exists():
        raise RuntimeError("Run round2.assessment after completion before rendering its figures")
    report = root / "report"
    figures = report / "figures"
    figures.mkdir(exist_ok=True)
    metrics = read(root, "report/metrics.csv")
    annual = read(root, "report/annual.csv")
    ablations = read(root, "report/paired_ablations.csv")
    coverage = read(root, "report/coverage.csv")
    costs = read(root, "cost_sensitivity.csv")
    fixed = read(root, "report/fixed_parameters.csv")
    selected = read(root, "selected_predictions.csv", dates=("date",))
    all_predictions = read(root, "all_predictions.csv", dates=("date",))
    builders = (
        ("selected_accuracy", lambda: accuracy_figure(metrics)),
        ("paired_feature_ablations", lambda: ablation_figure(ablations)),
        ("annual_accuracy_gains", lambda: annual_figure(annual)),
        ("confidence_coverage", lambda: coverage_figure(coverage)),
        ("equity_and_costs", lambda: execution_figure(root, costs)),
        ("window_comparison", lambda: window_figure(fixed)),
        ("barrier_calibration", lambda: barrier_figure(selected, all_predictions)),
        ("rule_comparison", lambda: rule_figure(root)),
    )
    paths = []
    with plt.rc_context({"font.family": "DejaVu Sans", "figure.dpi": 120, "savefig.dpi": 150}), PdfPages(report / "round2_charts.pdf") as pdf:
        for name, build in builders:
            figure = build()
            path = figures / f"{name}.png"
            figure.savefig(path, facecolor="white", bbox_inches="tight")
            pdf.savefig(figure, facecolor="white", bbox_inches="tight")
            plt.close(figure)
            paths.append(path)
    return paths


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[5])
    output = generate_plots(parser.parse_args().root)
    print(f"Rendered {len(output)} exploratory figures and round2_charts.pdf")
