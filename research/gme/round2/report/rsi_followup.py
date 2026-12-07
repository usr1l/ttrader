"""Post-hoc RSI neighborhood diagnostics; no winner selection or model promotion."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

REPOSITORY = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPOSITORY / "backend"))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Rectangle
import numpy as np
import pandas as pd

from app.research.gme.benchmarks import build_benchmark
from app.research.gme.data import research_root, sha256_file
from app.research.gme.execution import simulate_long_only
from app.research.gme.features import wilder_rsi
from app.research.gme.round2.experiments import input_hashes, verify_original
from app.research.gme.round2.features import build_round2_frame
from app.research.gme.study import save_backtest, save_json

START, END = "2023-01-01", "2026-11-05"
CENTER = {"period": 2, "threshold": 10, "horizon": 3}


def original_state(root: Path) -> dict:
    verify_original(root)
    metadata = json.loads((root / "round2" / "run_metadata.json").read_text())
    hashes = input_hashes(root)
    if hashes != metadata["input_hashes"]:
        raise RuntimeError("Round-two source/data fingerprint changed")
    files = ("all_predictions.csv", "selected_predictions.csv", "rule_trials.csv",
             "rule_outer.csv", "cost_sensitivity.csv", "candidate_registry.json",
             "rule_registry.json", "complete.json")
    return {"input_hashes": hashes, "main_outputs": {
        name: sha256_file(root / "round2" / name) for name in files},
        "original_freeze_sha256": sha256_file(root / "freeze.json")}


def run_rule(full: pd.DataFrame, period: int, threshold: float, horizon: int, cost: float) -> dict:
    rsi = wilder_rsi(full["close"], period)
    bars = full.loc[START:END]
    signals = (rsi < threshold).astype(float).reindex(bars.index)
    result = simulate_long_only(bars, signals, horizon=horizon, cost_bps=cost)
    result["metrics"].update({"rsi_period": period, "rsi_threshold": threshold, "horizon": horizon,
                               "post_hoc": True, "previously_inspected_history": True,
                               "winner_selected": False, "continuous_execution": True})
    return result


def audit_ledger(full: pd.DataFrame, result: dict, period: int, threshold: float,
                 horizon: int, cost: float) -> dict:
    trades, equity, metrics = result["trades"], result["equity"], result["metrics"]
    rsi = wilder_rsi(full.close, period)
    close_product = float(np.prod(1+trades.net_return.to_numpy())-1)
    checks = {
        "ledger_product_matches_equity": bool(np.isclose(close_product, equity.equity.iloc[-1]-1, atol=1e-10)),
        "metric_matches_equity": bool(np.isclose(metrics["total_return"], equity.equity.iloc[-1]-1, atol=1e-10)),
        "daily_product_matches_equity": bool(np.isclose(np.prod(1+equity.daily_return.to_numpy()), equity.equity.iloc[-1], atol=1e-10)),
        "drawdown_matches_equity": bool(np.isclose(metrics["max_drawdown"], (1-equity.equity/equity.equity.cummax()).max())),
        "signal_is_prior_session": True, "signal_rule_holds": True, "horizon_endpoint": True,
        "next_open_raw_fill": True, "closing_raw_exit": True, "per_side_costs": True,
        "no_overlapping_positions": True,
    }
    previous_exit = pd.Timestamp.min
    for trade in trades.itertuples():
        signal_idx = full.index.get_loc(trade.signal_date)
        entry_idx = full.index.get_loc(trade.entry_date)
        exit_idx = full.index.get_loc(trade.exit_date)
        checks["signal_is_prior_session"] &= entry_idx == signal_idx+1
        checks["signal_rule_holds"] &= rsi.loc[trade.signal_date] < threshold
        checks["horizon_endpoint"] &= exit_idx == entry_idx+horizon-1
        checks["next_open_raw_fill"] &= np.isclose(trade.entry_raw, full.open.loc[trade.entry_date])
        checks["closing_raw_exit"] &= np.isclose(trade.exit_raw, full.close.loc[trade.exit_date])
        checks["per_side_costs"] &= np.isclose(trade.entry, trade.entry_raw*(1+cost/10000)) and np.isclose(trade.exit, trade.exit_raw*(1-cost/10000))
        checks["no_overlapping_positions"] &= trade.entry_date > previous_exit
        previous_exit = trade.exit_date
    checks = {key: bool(value) for key, value in checks.items()}
    if not all(checks.values()):
        raise AssertionError(f"Ledger audit failed: {checks}")
    return {"period": period, "threshold": threshold, "horizon": horizon,
            "cost_bps_per_side": cost, "trades_checked": len(trades), "checks": checks,
            "passed": True}


def yearly_summary(result: dict) -> pd.DataFrame:
    equity = result["equity"]
    sessions = equity.loc[~equity.is_initial.astype(bool)]
    trades = result["trades"]
    records = []
    for year, rows in sessions.groupby(sessions.date.dt.year):
        entering = trades[trades.entry_date.dt.year == year]
        exiting = trades[trades.exit_date.dt.year == year]
        records.append({"year": int(year), "daily_equity_return": float(np.prod(1+rows.daily_return)-1),
                        "entries": len(entering), "exits": len(exiting),
                        "exit_trade_win_rate": float((exiting.net_return > 0).mean()) if len(exiting) else None,
                        "sessions": len(rows), "partial_year": year == 2026})
    return pd.DataFrame(records)


def make_figures(destination: Path, neighborhood: pd.DataFrame, center: dict,
                 costs: pd.DataFrame, years: pd.DataFrame, benchmark: dict, concentration: dict):
    plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False,
                         "figure.facecolor": "white", "axes.facecolor": "white"})
    figures = []
    fig, axes = plt.subplots(1, 2, figsize=(12, 6), constrained_layout=True)
    limit = max(1, float(neighborhood.total_return.abs().max()*100))
    for ax, period in zip(axes, (2, 3)):
        data = neighborhood[neighborhood.rsi_period == period]
        matrix = data.pivot(index="rsi_threshold", columns="horizon", values="total_return").reindex(index=[5, 10, 20], columns=[1, 3, 5])
        counts = data.pivot(index="rsi_threshold", columns="horizon", values="trades").reindex(index=[5, 10, 20], columns=[1, 3, 5])
        picture = ax.imshow(matrix.to_numpy()*100, cmap="RdYlGn", vmin=-limit, vmax=limit)
        for row in range(3):
            for col in range(3):
                ax.text(col, row, f"{matrix.iloc[row, col]*100:+.1f}%\nn={int(counts.iloc[row,col])}", ha="center", va="center", color="black", fontsize=12)
        ax.set_xticks(range(3), [1, 3, 5])
        ax.set_yticks(range(3), [5, 10, 20])
        ax.set_xlabel("Held regular sessions")
        ax.set_ylabel("RSI entry threshold (strictly below)")
        ax.set_title(f"Wilder RSI({period})")
        if period == 2:
            ax.add_patch(Rectangle((.5, .5), 1, 1, fill=False, edgecolor="black", linewidth=3))
    fig.colorbar(picture, ax=axes, shrink=.7, label="Compounded net return (%)")
    fig.suptitle("Post-hoc RSI neighborhood, all 18 settings\n2023-2026 known history, 10 bps per side; center outlined", fontsize=15)
    figures.append(("neighborhood_heatmap.png", fig))

    fig, axes = plt.subplots(2, 2, figsize=(15, 11), constrained_layout=True)
    axes[0, 0].plot(center["equity"].date, center["equity"].equity, label="Fixed center, 10 bps", color="#147d92")
    axes[0, 0].plot(benchmark["equity"].date, benchmark["equity"].equity, label="Buy and hold, boundary cash", color="#55595e", linestyle="--")
    axes[0, 0].set_title("Continuous daily marked equity")
    axes[0, 0].set_ylabel("Equity per initial unit")
    axes[0, 0].legend(fontsize=9)
    axes[0, 1].plot(costs.cost_bps_per_side, costs.total_return*100, marker="o", color="#147d92")
    for row in costs.itertuples():
        axes[0, 1].annotate(f"{row.total_return*100:+.1f}%", (row.cost_bps_per_side, row.total_return*100), xytext=(0, 8), textcoords="offset points", ha="center", fontsize=9)
    axes[0, 1].axhline(0, color="#777", linewidth=.8)
    axes[0, 1].set_title("Center cost sensitivity")
    axes[0, 1].set_xlabel("Assumed basis points per side")
    axes[0, 1].set_ylabel("Net return (%)")
    axes[0, 1].margins(y=.2)
    axes[1, 0].bar(years.year.astype(str), years.daily_equity_return*100, color=["#147d92" if value >= 0 else "#c56b35" for value in years.daily_equity_return])
    for i, row in enumerate(years.itertuples()):
        axes[1, 0].annotate(f"{row.daily_equity_return*100:+.1f}%\nentries={row.entries}", (i, row.daily_equity_return*100), xytext=(0, 7 if row.daily_equity_return >= 0 else -28), textcoords="offset points", ha="center", fontsize=10)
    axes[1, 0].axhline(0, color="#777", linewidth=.8)
    axes[1, 0].set_title("Yearly returns from the continuous equity curve")
    axes[1, 0].set_ylabel("Return (%); 2026 is partial")
    axes[1, 0].margins(y=.25)
    labels = ["All trades", "Omit best\nwinning trade", "Omit largest\nfive winners"]
    values = [concentration[key]*100 for key in ("all_trades_product_return", "omit_largest_winner_product_return", "omit_largest_five_winners_product_return")]
    axes[1, 1].bar(labels, values, color=["#147d92", "#c56b35", "#935d99"])
    for i, value in enumerate(values):
        axes[1, 1].annotate(f"{value:+.1f}%", (i, value), xytext=(0, 6 if value >= 0 else -15), textcoords="offset points", ha="center")
    axes[1, 1].axhline(0, color="#777", linewidth=.8)
    axes[1, 1].set_title("Concentration diagnostic; other trades held fixed")
    axes[1, 1].set_ylabel("Product of recorded net trade returns (%)")
    axes[1, 1].margins(y=.25)
    for ax in axes.flat:
        ax.grid(axis="y", alpha=.2)
    fig.suptitle("Post-hoc fixed center: RSI(2) < 10, next-open entry, three-session hold\nContinuous simulation differs from quarter-reset replay; no prospective validation", fontsize=15)
    figures.append(("center_robustness.png", fig))
    with PdfPages(destination / "rsi_followup_charts.pdf") as pdf:
        for name, figure in figures:
            figure.savefig(destination / name, dpi=160, bbox_inches="tight")
            pdf.savefig(figure, bbox_inches="tight")
            plt.close(figure)


def main(root: Path):
    root = research_root(root)
    report = root / "round2" / "report"
    protocol = report / "RSI_FOLLOWUP_PROTOCOL.md"
    if not protocol.exists():
        raise RuntimeError("Record the follow-up protocol before running")
    destination = report / "rsi_followup"
    if destination.exists():
        raise RuntimeError("Follow-up artifacts already exist; do not overwrite recorded outcomes")
    if not (root / "round2" / "complete.json").exists():
        raise RuntimeError("Complete the main round-two replay first")
    before = original_state(root)
    destination.mkdir()
    save_json(destination / "started.json", {"started_utc": datetime.now(timezone.utc),
                                             "protocol_sha256": sha256_file(protocol),
                                             "script_sha256": sha256_file(Path(__file__)),
                                             "status": "post-hoc exploratory known-history follow-up", "center": CENTER})
    full = build_round2_frame(root)
    audits, rows, center_results = [], [], {}
    for period in (2, 3):
        for threshold in (5, 10, 20):
            for horizon in (1, 3, 5):
                result = run_rule(full, period, threshold, horizon, 10)
                rows.append(result["metrics"])
                audits.append(audit_ledger(full, result, period, threshold, horizon, 10))
                if (period, threshold, horizon) == (2, 10, 3):
                    center_results[10] = result
    neighborhood = pd.DataFrame(rows)
    neighborhood.to_csv(destination / "neighborhood.csv", index=False)
    for cost in (0, 5, 10, 25, 50):
        if cost not in center_results:
            center_results[cost] = run_rule(full, 2, 10, 3, cost)
            audits.append(audit_ledger(full, center_results[cost], 2, 10, 3, cost))
        save_backtest(destination / "center" / f"cost_{cost}", center_results[cost])
    costs = pd.DataFrame([center_results[cost]["metrics"] for cost in sorted(center_results)])
    costs.to_csv(destination / "center_costs.csv", index=False)
    center = center_results[10]
    years = yearly_summary(center)
    years.to_csv(destination / "center_years.csv", index=False)
    if not np.isclose(np.prod(1+years.daily_equity_return)-1, center["metrics"]["total_return"]):
        raise AssertionError("Yearly equity returns fail to compound to terminal equity")
    winning = center["trades"].loc[center["trades"].net_return > 0].sort_values("net_return", ascending=False)
    largest = winning.head(5)
    largest.to_csv(destination / "largest_five_winners.csv", index=False)
    returns = center["trades"].net_return
    concentration = {
        "definition": "Omit largest percentage-return winning trades from the recorded product; all other trades unchanged. No path rerun or signal reallocation.",
        "all_trades_product_return": float(np.prod(1+returns)-1),
        "omit_largest_winner_product_return": float(np.prod(1+returns.drop(winning.head(1).index))-1),
        "omit_largest_five_winners_product_return": float(np.prod(1+returns.drop(largest.index))-1),
        "largest_winner_net_return": float(winning.net_return.iloc[0]) if len(winning) else None,
        "largest_winner_signal_date": str(winning.signal_date.iloc[0].date()) if len(winning) else None,
        "largest_winner_entry_date": str(winning.entry_date.iloc[0].date()) if len(winning) else None,
        "largest_winner_exit_date": str(winning.exit_date.iloc[0].date()) if len(winning) else None,
    }
    save_json(destination / "concentration.json", concentration)
    benchmark = build_benchmark(full, START, END, cost_bps=10)
    save_backtest(destination / "benchmark_buy_hold", benchmark)
    make_figures(destination, neighborhood, center, costs, years, benchmark, concentration)
    after = original_state(root)
    if before != after:
        raise AssertionError("Original source/data/results changed during follow-up")
    save_json(destination / "audit.json", {"passed": True, "originals_unchanged": True,
                                          "original_state_before": before, "original_state_after": after,
                                          "ledger_audits": audits, "yearly_compounding_passed": True})
    summary = {"status": "post-hoc exploratory; no winner selected; no prospective validation",
               "period": [START, END], "center": center["metrics"], "center_years": years.to_dict("records"),
               "concentration": concentration, "benchmark": benchmark["metrics"],
               "neighborhood_count": len(neighborhood),
               "positive_return_neighbors": int((neighborhood.total_return > 0).sum()),
               "neighborhood_return_range": [float(neighborhood.total_return.min()), float(neighborhood.total_return.max())],
               "cost_scenarios": costs[["cost_bps_per_side", "total_return", "trades", "max_drawdown"]].to_dict("records"),
               "continuous_execution_differs_from_quarterly_reset": True}
    save_json(destination / "summary.json", summary)
    save_json(destination / "complete.json", {"completed_utc": datetime.now(timezone.utc), "originals_unchanged": True})
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=REPOSITORY)
    main(parser.parse_args().root)
