"""Causal feature ablations for exploratory GME research, round two."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from app.research.gme.data import research_root
from app.research.gme.features import FEATURE_SETS as BASE_FEATURE_SETS
from app.research.gme.features import add_targets, build_features, wilder_rsi
from app.research.gme.round2.data import EXTERNAL_COLUMNS, load_extended_frame


FEATURE_GROUPS = {
    "gap": ["gap_return1", "intraday_return1", "log_gap_sum5", "log_gap_sum20",
            "log_intraday_sum5", "log_intraday_sum20", "gap_minus_intraday5", "gap_reversal_frequency20"],
    "fast_reversal": ["rsi_2", "rsi_5", "return_2", "direction_streak", "return_percentile100_prior"],
    "range": ["range_to_prior_atr", "body_fraction", "upper_wick_fraction", "lower_wick_fraction",
              "range_compression5_20", "realized_vol_ratio5_20", "distance_priorlow20",
              "parkinson_vol5", "parkinson_vol20", "downside_variance_share20"],
    "liquidity": ["log_volume_change1", "volume_ratio5_prior20", "dollar_volume_ratio5_prior20",
                  "amihud20", "signed_relative_volume"],
    "residual": ["spy_beta60_prior", "spy_alpha60_prior", "residual_return1", "residual_return_sum5", "residual_vol20"],
    "external": ["xrt_return1", "xrt_return5", "iwm_return1", "iwm_return5", "relative_xrt_return5",
                 "vix9d_vix_ratio", "vix_vix3m_ratio"],
}
FEATURE_SETS = {"baseline": BASE_FEATURE_SETS["market"].copy()}
FEATURE_SETS.update({f"baseline_{name}": FEATURE_SETS["baseline"] + columns for name, columns in FEATURE_GROUPS.items()})
FEATURE_SETS["all"] = FEATURE_SETS["baseline"] + [column for columns in FEATURE_GROUPS.values() for column in columns]


def direction_streak(close: pd.Series) -> pd.Series:
    """Consecutive positive/negative close changes; a flat session resets to zero."""
    changes = np.sign(close.diff().to_numpy(dtype=float))
    output = np.full(len(changes), np.nan)
    previous_sign, length = 0.0, 0
    for i, sign in enumerate(changes):
        if not np.isfinite(sign):
            previous_sign, length = 0.0, 0
            continue
        if sign == 0:
            previous_sign, length = 0.0, 0
            output[i] = 0
        else:
            length = length + 1 if sign == previous_sign else 1
            output[i] = sign * length
            previous_sign = sign
    return pd.Series(output, index=close.index, name="direction_streak")


def build_extended_features(bars: pd.DataFrame) -> pd.DataFrame:
    frame = build_features(bars)
    close, opening, high, low, volume = (frame[c] for c in ("close", "open", "high", "low", "volume"))
    gap_ratio = opening / close.shift(1)
    intraday_ratio = close / opening
    frame["gap_return1"] = gap_ratio - 1
    frame["intraday_return1"] = intraday_ratio - 1
    log_gap, log_intraday = np.log(gap_ratio), np.log(intraday_ratio)
    for window in (5, 20):
        frame[f"log_gap_sum{window}"] = log_gap.rolling(window, min_periods=window).sum()
        frame[f"log_intraday_sum{window}"] = log_intraday.rolling(window, min_periods=window).sum()
    frame["gap_minus_intraday5"] = frame["log_gap_sum5"] - frame["log_intraday_sum5"]
    reversals = ((frame["gap_return1"] * frame["intraday_return1"]) < 0).astype(float)
    reversals = reversals.where(frame["gap_return1"].notna() & frame["intraday_return1"].notna())
    frame["gap_reversal_frequency20"] = reversals.rolling(20, min_periods=20).mean()
    for period in (2, 5):
        frame[f"rsi_{period}"] = wilder_rsi(close, period)
    frame["return_2"] = close.pct_change(2, fill_method=None)
    frame["direction_streak"] = direction_streak(close)
    frame["return_percentile100_prior"] = frame["return_1"].rolling(101, min_periods=101).apply(
        lambda values: np.mean(values[:-1] <= values[-1]), raw=True,
    )

    candle_range = high - low
    safe_range = candle_range.replace(0, np.nan)
    frame["range_to_prior_atr"] = candle_range / frame["atr_14"].shift(1).replace(0, np.nan)
    frame["body_fraction"] = (close - opening) / safe_range
    frame["upper_wick_fraction"] = (high - pd.concat([opening, close], axis=1).max(axis=1)) / safe_range
    frame["lower_wick_fraction"] = (pd.concat([opening, close], axis=1).min(axis=1) - low) / safe_range
    frame["range_compression5_20"] = candle_range.rolling(5, min_periods=5).mean() / candle_range.rolling(20, min_periods=20).mean().replace(0, np.nan)
    frame["realized_vol_ratio5_20"] = frame["return_1"].rolling(5, min_periods=5).std(ddof=1) / frame["realized_vol_20"].replace(0, np.nan)
    frame["distance_priorlow20"] = close / low.shift(1).rolling(20, min_periods=20).min() - 1
    # Daily Parkinson volatility, not annualized and not an overnight-gap estimator.
    squared_log_range = np.log(high / low).pow(2)
    for window in (5, 20):
        frame[f"parkinson_vol{window}"] = np.sqrt(squared_log_range.rolling(window, min_periods=window).mean() / (4 * np.log(2)))
    squared_return = frame["return_1"].pow(2)
    frame["downside_variance_share20"] = frame["return_1"].clip(upper=0).pow(2).rolling(20, min_periods=20).sum() / squared_return.rolling(20, min_periods=20).sum().replace(0, np.nan)

    safe_volume = volume.replace(0, np.nan)
    frame["log_volume_change1"] = np.log(safe_volume / safe_volume.shift(1))
    frame["volume_ratio5_prior20"] = volume.rolling(5, min_periods=5).mean() / volume.shift(1).rolling(20, min_periods=20).mean().replace(0, np.nan)
    dollar_volume = close * volume
    frame["dollar_volume_ratio5_prior20"] = dollar_volume.rolling(5, min_periods=5).mean() / dollar_volume.shift(1).rolling(20, min_periods=20).mean().replace(0, np.nan)
    # Decimal absolute return per USD million traded. This daily proxy inherits
    # Yahoo's unverified historical volume-adjustment convention; it is not a
    # directly observed bid/ask spread or an execution-cost measurement.
    frame["amihud20"] = (frame["return_1"].abs() / dollar_volume.replace(0, np.nan)).rolling(20, min_periods=20).mean() * 1e6
    frame["signed_relative_volume"] = np.sign(frame["return_1"]) * frame["relative_volume_20"]

    gme_return, spy_return = frame["return_1"], frame["spy_return_1"]
    covariance = gme_return.rolling(60, min_periods=60).cov(spy_return)
    variance = spy_return.rolling(60, min_periods=60).var(ddof=1)
    beta = (covariance / variance.replace(0, np.nan)).shift(1)
    alpha = (gme_return.rolling(60, min_periods=60).mean() - (covariance / variance.replace(0, np.nan)) * spy_return.rolling(60, min_periods=60).mean()).shift(1)
    frame["spy_beta60_prior"] = beta
    frame["spy_alpha60_prior"] = alpha
    frame["residual_return1"] = gme_return - alpha - beta * spy_return
    frame["residual_return_sum5"] = frame["residual_return1"].rolling(5, min_periods=5).sum()
    frame["residual_vol20"] = frame["residual_return1"].rolling(20, min_periods=20).std(ddof=1)

    for ticker in ("xrt", "iwm"):
        source = frame.get(f"{ticker}_close", pd.Series(np.nan, index=frame.index))
        for window in (1, 5):
            frame[f"{ticker}_return{window}"] = source.pct_change(window, fill_method=None)
    frame["relative_xrt_return5"] = frame["return_5"] - frame["xrt_return5"]
    missing = pd.Series(np.nan, index=frame.index)
    frame["vix9d_vix_ratio"] = frame.get("vix9d_close", missing) / frame["vix_close"].replace(0, np.nan)
    frame["vix_vix3m_ratio"] = frame["vix_close"] / frame.get("vix3m_close", missing).replace(0, np.nan)
    frame[FEATURE_SETS["all"]] = frame[FEATURE_SETS["all"]].replace([np.inf, -np.inf], np.nan)
    return frame


def build_round2_frame(root: Path) -> pd.DataFrame:
    return add_targets(build_extended_features(load_extended_frame(root)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[5])
    args = parser.parse_args(argv)
    frame = build_round2_frame(args.root)
    path = research_root(args.root) / "round2" / "data" / "processed" / "features_targets.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index_label="date")
    study = frame.loc["2020-11-05":"2026-11-05"]
    summary = {"feature_groups": FEATURE_GROUPS, "feature_sets": FEATURE_SETS,
               "study_rows": len(study), "missing_by_feature": study[FEATURE_SETS["all"]].isna().sum().to_dict(),
               "raw_external_missing": study[list(EXTERNAL_COLUMNS.values())].isna().sum().to_dict(),
               "path": str(path),
               "definitions": {
                   "gap": "Current open / preceding close - 1; current close / current open - 1; rolling log-return sums. Tomorrow's open is never an input.",
                   "return_percentile100_prior": "Fraction of the preceding 100 session returns less than or equal to today's return; excludes today from the comparison sample.",
                   "parkinson_volatility": "Square root of mean squared log(high/low) divided by 4*log(2), over 5 or 20 sessions; daily units, not annualized and excludes overnight gaps.",
                   "downside_variance_share20": "Sum of squared negative returns / sum of all squared returns over 20 sessions; this is an uncentered semivariance share.",
                   "amihud20": "20-session mean(abs(decimal return)/(close*volume))*1e6, measured as decimal absolute return per USD million traded. This proxy inherits Yahoo's independently unverified historical volume adjustment; it is not a quoted spread or a measured execution cost.",
                   "residual": "60-session SPY beta and intercept fitted through the preceding session; today's realized residual uses only completed GME/SPY daily returns.",
                   "missing": "No forward fill or interpolation; undefined ratios and unavailable external observations remain missing.",
               }}
    (path.parent.parent / "feature_audit.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"path": str(path), "study_rows": len(study), "feature_count": len(FEATURE_SETS["all"]),
                      "missing_features": {k: v for k, v in summary["missing_by_feature"].items() if v}}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
