"""Descriptive GME event catalogue and figures, with a development-only default.

These figures measure historical associations. They do not select a model or
establish that a condition caused a later move. The 2026 outcome period is
removed before feature/target construction unless --include-final is explicit.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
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

from app.research.gme.data import load_bars, research_root
from app.research.gme.features import FEATURE_SETS, add_targets, build_features


SIGNAL_START = pd.Timestamp("2020-11-05")
FINAL_START = pd.Timestamp("2026-01-01")
COLORS = {"gme": "#147D92", "spy": "#CE6B2E", "pop": "#147D92", "other": "#858D97"}


def event_catalogue(frame: pd.DataFrame) -> pd.DataFrame:
    """Keep every complete five-session anchor, including failures and flat moves."""
    eligible = frame.loc[frame.index >= SIGNAL_START].dropna(
        subset=["entry_open", "label_end_5", "return_trade_5", "future_high_5", "future_low_5"]
    )
    columns = [
        "entry_date", "entry_open", "label_end_5", "close", "return_trade_1", "return_trade_5",
        "return_close_1", "return_close_5", "y_direction_1", "y_direction_5", "y_close_direction_1",
        "y_pop_5", "future_high_5", "future_low_5", *FEATURE_SETS["market"],
    ]
    events = eligible.loc[:, columns].copy()
    events["high_return_from_entry_5"] = events.future_high_5 / events.entry_open - 1
    events["low_return_from_entry_5"] = events.future_low_5 / events.entry_open - 1
    events["max_adverse_return_5"] = events.low_return_from_entry_5.clip(upper=0)
    events["max_favorable_return_5"] = events.high_return_from_entry_5.clip(lower=0)
    events["close_gain_at_least_10pct_5"] = (events.return_trade_5 >= 0.10).astype(int)
    events["close_down_5"] = (events.return_trade_5 < 0).astype(int)
    events["close_flat_5"] = (events.return_trade_5 == 0).astype(int)
    events["touch_but_close_below_10pct_5"] = (
        (events.y_pop_5 == 1) & (events.close_gain_at_least_10pct_5 == 0)
    ).astype(int)
    events.index.name = "signal_date"
    return events


def nonoverlapping_pop_episodes(events: pd.DataFrame) -> pd.DataFrame:
    """Greedily retain disjoint outcome windows, for descriptive counting only.

    Selection depends on later outcomes and is not an executable strategy.
    Disjoint windows can still belong to the same economic event and are not
    guaranteed statistically independent.
    """
    selected: list[pd.Timestamp] = []
    previous_end: pd.Timestamp | None = None
    for date, row in events.loc[events.y_pop_5 == 1].iterrows():
        if previous_end is None or row.entry_date > previous_end:
            selected.append(date)
            previous_end = row.label_end_5
    return events.loc[selected].copy()


def _outcomes(frame: pd.DataFrame) -> dict[str, Any]:
    result: dict[str, Any] = {"signal_days": len(frame)}
    for horizon in (1, 5):
        values = frame[f"return_trade_{horizon}"].dropna()
        result[f"direction_{horizon}"] = {
            "n": len(values), "up": int((values > 0).sum()),
            "down": int((values < 0).sum()), "flat": int((values == 0).sum()),
            "up_rate": float((values > 0).mean()) if len(values) else None,
        }
    close = frame.return_close_1.dropna()
    result["close_direction_1"] = {
        "n": len(close), "up": int((close > 0).sum()),
        "down": int((close < 0).sum()), "flat": int((close == 0).sum()),
        "up_rate": float((close > 0).mean()) if len(close) else None,
    }
    events = event_catalogue(frame)
    count = len(events)
    result["pop_5"] = {
        "n": count, "touch_count": int(events.y_pop_5.sum()),
        "touch_rate": float(events.y_pop_5.mean()) if count else None,
        "close_10pct_count": int(events.close_gain_at_least_10pct_5.sum()),
        "close_10pct_rate": float(events.close_gain_at_least_10pct_5.mean()) if count else None,
        "touch_but_close_below_10pct_count": int(events.touch_but_close_below_10pct_5.sum()),
        "greedy_disjoint_pop_windows": len(nonoverlapping_pop_episodes(events)),
    }
    return result


def _finish(figure: Figure, note: str) -> Figure:
    figure.text(0.02, 0.015, note, fontsize=8, color="#4A5560", va="bottom")
    figure.tight_layout(rect=(0, 0.055, 1, 0.96))
    return figure


def _market_figure(frame: pd.DataFrame, scope: str) -> Figure:
    figure, axes = plt.subplots(4, 1, figsize=(12, 11), sharex=True, height_ratios=[2.2, 1, 1, 1])
    normalized = frame[["close", "spy_close"]].div(frame[["close", "spy_close"]].iloc[0]).mul(100)
    axes[0].plot(frame.index, normalized.close, color=COLORS["gme"], label="GME", linewidth=1)
    axes[0].plot(frame.index, normalized.spy_close, color=COLORS["spy"], label="SPY", linewidth=1)
    axes[0].set_yscale("log")
    axes[0].set_ylabel("Price index, first day = 100\n(log scale)")
    axes[0].legend(loc="upper right")
    axes[1].bar(frame.index, frame.volume / 1e6, width=1.5, color=COLORS["gme"], alpha=0.65)
    axes[1].set_yscale("log")
    axes[1].set_ylabel("GME vendor volume\n(million shares, log)")
    axes[2].plot(frame.index, frame.rsi_14, color=COLORS["gme"], label="GME", linewidth=0.8)
    axes[2].plot(frame.index, frame.spy_rsi_14, color=COLORS["spy"], alpha=0.75, label="SPY", linewidth=0.8)
    axes[2].axhline(30, linestyle=":", color="#747B83")
    axes[2].axhline(70, linestyle=":", color="#747B83")
    axes[2].set_ylim(0, 100)
    axes[2].set_ylabel("Wilder RSI(14)")
    axes[3].plot(frame.index, frame.vix_level, color="#70459C", linewidth=1)
    axes[3].set_ylabel("Cboe VIX close")
    axes[3].xaxis.set_major_locator(mdates.YearLocator())
    axes[3].xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    for axis in axes:
        axis.grid(alpha=0.18)
        for event in (pd.Timestamp("2022-07-22"), pd.Timestamp("2025-10-03")):
            if frame.index.min() <= event <= frame.index.max():
                axis.axvline(event, linestyle="--", color="#A46C4A", linewidth=0.7)
    figure.suptitle(f"GME and market context | {scope}\n{frame.index.min():%Y-%m-%d} to {frame.index.max():%Y-%m-%d}", fontsize=13)
    return _finish(figure, "Price returns exclude distributions. Dashed dates: 2022 split and 2025 warrant boundary.\nVolume uses the source's units without an inferred split correction; VIX is available after the equity close.")


def _annual_figure(annual: dict[str, dict[str, Any]], scope: str) -> Figure:
    years = list(annual)
    x = np.arange(len(years))
    figure, axes = plt.subplots(2, 1, figsize=(11, 8), sharex=True)
    for offset, key, label, color in (
        (-0.24, "direction_1", "Next open to next close", COLORS["gme"]),
        (0.0, "direction_5", "Next open to fifth close", "#70459C"),
        (0.24, "close_direction_1", "Signal close to next close", COLORS["spy"]),
    ):
        axes[0].bar(x + offset, [100 * annual[y][key]["up_rate"] for y in years], 0.23, label=label, color=color)
    axes[0].axhline(50, color="#747B83", linestyle=":")
    axes[0].set_ylabel("Strictly positive return (%)")
    axes[0].set_ylim(0, 100)
    axes[0].legend(loc="upper right", fontsize=8)
    for offset, key, label, color in (
        (-0.16, "touch_rate", "Touches +10% within five sessions", COLORS["gme"]),
        (0.16, "close_10pct_rate", "Fifth close gains at least 10%", COLORS["spy"]),
    ):
        axes[1].bar(x + offset, [100 * annual[y]["pop_5"][key] for y in years], 0.3, label=label, color=color)
    axes[1].set_ylabel("Frequency from next open (%)")
    axes[1].set_ylim(0, 100)
    axes[1].legend(loc="upper right", fontsize=8)
    axes[1].set_xticks(x, [f"{y}\nn1={annual[y]['direction_1']['n']}; n5={annual[y]['pop_5']['n']}" for y in years], fontsize=9)
    for axis in axes:
        axis.grid(axis="y", alpha=0.2)
    figure.suptitle(f"Annual outcome frequencies | {scope}", fontsize=13)
    return _finish(figure, "Years follow signal dates. 2020 starts November 5; the final year ends at the study cutoff. n1/n5 count completed windows.\nOverlapping five-session outcomes are dependent; these frequencies are descriptive, not forecast accuracy.")


def _conditions_figure(events: pd.DataFrame, scope: str) -> Figure:
    figure, axes = plt.subplots(1, 3, figsize=(13, 4.8))
    for axis, column, label, factor in zip(
        axes, ("rsi_14", "relative_volume_20", "ema20_distance"),
        ("Wilder RSI(14)", "Volume / preceding 20-session mean", "Close distance from EMA20 (%)"),
        (1.0, 1.0, 100.0), strict=True,
    ):
        for outcome, color, name in ((0, COLORS["other"], "No +10% touch"), (1, COLORS["pop"], "+10% touch")):
            values = (events.loc[events.y_pop_5 == outcome, column] * factor).dropna().sort_values()
            if not values.empty:
                axis.step(values.to_numpy(), np.arange(1, len(values) + 1) / len(values), where="post", color=color, linewidth=1.4, label=f"{name}, n={len(values)}")
        axis.set_xlabel(label, fontsize=9)
        axis.set_ylim(0, 1.02)
        axis.grid(alpha=0.2)
        if column == "relative_volume_20":
            axis.set_xscale("log")
        elif column == "ema20_distance":
            axis.set_xscale("symlog", linthresh=10)
        else:
            axis.set_xlim(0, 100)
    axes[0].set_ylabel("Cumulative fraction within outcome group")
    axes[0].legend(loc="lower right", fontsize=8)
    figure.suptitle(f"Conditions at signal close, grouped by later outcome | {scope}", fontsize=12)
    return _finish(figure, "Outcome grouping uses future data for description only. All feature values use the signal day's past.\nFive-session windows overlap; differences can reflect repeated observations of a few price episodes. No causal claim.")


def _touch_figure(events: pd.DataFrame, scope: str) -> Figure:
    figure, axis = plt.subplots(figsize=(10, 7))
    x = events.high_return_from_entry_5 * 100
    y = events.return_trade_5 * 100
    axis.scatter(x, y, s=10, alpha=0.4, color=COLORS["gme"], edgecolors="none")
    axis.axvline(10, linestyle="--", color=COLORS["spy"], linewidth=1)
    axis.axhline(10, linestyle="--", color=COLORS["spy"], linewidth=1)
    axis.axhline(0, linestyle=":", color="#747B83")
    axis.set_xscale("symlog", linthresh=20)
    axis.set_yscale("symlog", linthresh=20)
    axis.set_xlim(left=0)
    axis.set_xlabel("Maximum high during next five sessions, from next open (%)")
    axis.set_ylabel("Fifth closing return from next open (%)")
    touched = events.y_pop_5 == 1
    faded = events.touch_but_close_below_10pct_5 == 1
    axis.text(0.03, 0.97, f"{len(events):,} eligible anchors\n{int(touched.sum()):,} touch +10%\n{int(faded.sum()):,} touch +10% but finish below +10%", transform=axis.transAxes, va="top", fontsize=10, bbox={"facecolor": "white", "alpha": 0.85, "edgecolor": "none"})
    axis.grid(alpha=0.2)
    figure.suptitle(f"Target touch and closing return are different outcomes | {scope}", fontsize=12)
    return _finish(figure, "Daily highs do not guarantee an achievable fill or reveal stop/target order. Axes use a symmetric log scale beyond 20%.\nAll eligible anchors appear; overlapping windows repeat some of the same future sessions.")


def generate_descriptive(root: Path, include_final: bool = False) -> dict[str, Any]:
    root = research_root(root)
    bars = load_bars(root)
    if not include_final:
        bars = bars.loc[bars.index < FINAL_START].copy()
    frame = add_targets(build_features(bars))
    frame = frame.loc[frame.index >= SIGNAL_START].copy()
    if frame.empty:
        raise ValueError("No study bars on or after 2020-11-05")
    events = event_catalogue(frame)
    if events.empty:
        raise ValueError("No complete five-session outcomes in the requested scope")
    episodes = nonoverlapping_pop_episodes(events)
    scope = "full historical sample after model freeze" if include_final else "development period only"
    destination = root / ("final" if include_final else "development") / "descriptive"
    destination.mkdir(parents=True, exist_ok=True)
    events.to_csv(destination / "event_catalogue.csv", float_format="%.12g")
    episodes.to_csv(destination / "independent_pop_episodes.csv", float_format="%.12g")
    annual = {str(year): _outcomes(group) for year, group in frame.groupby(frame.index.year)}
    grouped_features: dict[str, Any] = {}
    for name, group in events.groupby("y_pop_5"):
        grouped_features["touch" if name == 1 else "no_touch"] = {
            column: {"n": int(group[column].count()), "q25": float(group[column].quantile(0.25)),
                     "median": float(group[column].median()), "q75": float(group[column].quantile(0.75))}
            for column in ("rsi_14", "relative_volume_20", "ema20_distance")
        }
    manifest_path = root / "data" / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    summary: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(), "scope": scope,
        "include_final": include_final, "snapshot_id": manifest.get("snapshot_id"),
        "signal_start": str(frame.index.min().date()), "signal_end": str(frame.index.max().date()),
        "first_complete_5_signal": str(events.index.min().date()),
        "last_complete_5_signal": str(events.index.max().date()),
        "last_5_label_end": str(events.label_end_5.max().date()),
        "outcomes": _outcomes(frame), "annual": annual,
        "feature_distributions_by_later_outcome": grouped_features,
        "excluded_warrant_crossing_anchors": {str(h): int(frame[f"crossing_boundary_{h}"].sum()) for h in (1, 5)},
        "incomplete_tail_anchors": {str(h): int(frame[f"label_end_{h}"].isna().sum()) for h in (1, 5)},
        "notes": [
            "No predictive model was fitted or selected by this module; observed associations are descriptive and noncausal.",
            "Signals use completed daily information; hypothetical entry is the next regular-session open.",
            "Price returns exclude distributions; windows crossing the 2025-10-03 warrant boundary are excluded.",
            "Pop means a regular-session high at least 10% above next open within five sessions; closing gain is separately counted.",
            "Flat returns belong to the not-up forecast class and are reported separately here.",
            "All complete anchors remain in the event catalogue. Overlapping windows are not independent trials.",
            "independent_pop_episodes.csv contains greedy disjoint windows selected retrospectively by outcome, not statistically independent events or executable trades.",
            "Historical vendor revisions, unverified volume split conventions, and daily OHLC execution limitations remain.",
            "2026 bars are removed before feature and target construction unless include_final is explicitly enabled.",
        ],
    }
    (destination / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    with plt.rc_context({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False, "axes.spines.right": False}):
        figures = [
            ("market_context", _market_figure(frame, scope)),
            ("annual_base_rates", _annual_figure(annual, scope)),
            ("event_preconditions", _conditions_figure(events, scope)),
            ("touch_vs_close", _touch_figure(events, scope)),
        ]
        with PdfPages(destination / "descriptive_charts.pdf") as pdf:
            for name, figure in figures:
                figure.savefig(destination / f"{name}.png", dpi=160)
                pdf.savefig(figure)
                plt.close(figure)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[4])
    parser.add_argument("--include-final", action="store_true", help="Include 2026 only after model and trading-rule freeze")
    args = parser.parse_args(argv)
    summary = generate_descriptive(args.root, include_final=args.include_final)
    print(json.dumps({key: summary[key] for key in ("scope", "signal_start", "signal_end", "outcomes")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
