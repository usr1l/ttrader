"""Independent arithmetic and provenance audit; never imports study/model code."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parents[2]
ROUND = BASE / "round2"
REPO = BASE.parents[1]
BOUNDARY = pd.Timestamp("2025-10-03")
START = pd.Timestamp("2020-11-05")
END = pd.Timestamp("2026-11-05")
LOCAL = ["return_1", "return_5", "return_20", "rsi_14", "relative_volume_20",
         "ema20_distance", "ema50_distance", "bollinger_width_20", "realized_vol_20",
         "breakout_distance_20", "drawdown_60", "range_location", "signed_volume_5", "atr_pct"]


def read_json(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def close(a, b):
    assert np.allclose(a, b, rtol=1e-9, atol=1e-11, equal_nan=True), (a, b)


def raw_exit(raw, entry_i, end_i, stop=None, target=None):
    """Own OHLC scan, with adverse opening fills and stop-first ambiguity."""
    for j in range(entry_i, end_i + 1):
        row = raw.iloc[j]
        if stop is not None and row.open <= stop:
            return j, row.open, "stop_gap"
        if target is not None and row.open >= target:
            return j, target, "target_gap"
        if stop is not None and row.low <= stop:
            return j, stop, "stop_ambiguous" if row.high >= target else "stop"
        if target is not None and row.high >= target:
            return j, target, "target"
        if j == end_i:
            return j, row.close, "horizon"
    raise AssertionError("Missing complete exit")


def own_labels(raw):
    tr = np.maximum.reduce([
        (raw.high - raw.low).to_numpy(),
        (raw.high - raw.close.shift(1)).abs().fillna(raw.high-raw.low).to_numpy(),
        (raw.low - raw.close.shift(1)).abs().fillna(raw.high-raw.low).to_numpy(),
    ])
    atr = np.full(len(raw), np.nan)
    atr[13] = np.mean(tr[:14])
    for i in range(14, len(raw)):
        atr[i] = (13 * atr[i-1] + tr[i]) / 14
    rows = []
    for i, day in enumerate(raw.index):
        result = {"date": day, "atr_14": atr[i]}
        for horizon in (1, 5):
            full = i + horizon < len(raw)
            end = raw.index[i+horizon] if full else pd.NaT
            result[f"label_end_{horizon}"] = end
            valid = full and not (day < BOUNDARY <= end)
            result[f"y_direction_{horizon}"] = float(raw.close.iloc[i+horizon] > raw.open.iloc[i+1]) if valid else np.nan
            if horizon == 1:
                result["y_close_direction_1"] = float(raw.close.iloc[i+1] > raw.close.iloc[i]) if valid else np.nan
            else:
                result["y_pop_5"] = float(raw.high.iloc[i+1:i+6].max() / raw.open.iloc[i+1] >= 1.10) if valid else np.nan
                result.update(y_barrier_5=np.nan, barrier_exit_return=np.nan,
                              barrier_exit_date=pd.NaT, barrier_ambiguous=None,
                              barrier_exit_reason="incomplete_horizon")
                if not full:
                    continue
                if not valid:
                    result["barrier_exit_reason"] = "corporate_boundary"
                    continue
                if not np.isfinite(atr[i]) or atr[i] <= 0:
                    result["barrier_exit_reason"] = "missing_atr"
                    continue
                entry = raw.open.iloc[i+1]
                stop, target = entry-atr[i], entry+2*atr[i]
                if stop <= 0:
                    result["barrier_exit_reason"] = "invalid_stop"
                    continue
                exit_i, price, reason = raw_exit(raw, i+1, i+5, stop, target)
                result.update(y_barrier_5=float(reason in ("target", "target_gap")),
                              barrier_exit_return=price/entry-1,
                              barrier_exit_date=raw.index[exit_i],
                              barrier_exit_reason=reason,
                              barrier_ambiguous=reason == "stop_ambiguous")
        rows.append(result)
    return pd.DataFrame(rows).set_index("date")


def score(rows):
    y = rows.actual.to_numpy(dtype=int)
    p = rows.probability.to_numpy(dtype=float)
    pred = p >= 0.5
    tp, tn = int(((y == 1) & pred).sum()), int(((y == 0) & ~pred).sum())
    fp, fn = int(((y == 0) & pred).sum()), int(((y == 1) & ~pred).sum())
    return {"n": len(rows), "accuracy": float((pred == y).mean()),
            "brier": float(np.mean((p-y)**2)), "positive_outcomes": int(y.sum()),
            "positive_predictions": int(pred.sum()), "tp": tp, "tn": tn, "fp": fp, "fn": fn,
            "balanced_accuracy": (tp/(tp+fn)+tn/(tn+fp))/2 if tp+fn and tn+fp else None}


def periods(rows):
    yield "all_2023_2026", rows
    yield "2023_2025", rows[rows.date.dt.year < 2026]
    yield "2026", rows[rows.date.dt.year == 2026]


def main():
    assert (ROUND / "complete.json").exists(), "Replay must finish before audit"
    output = {"generated_utc": datetime.now(timezone.utc).isoformat(),
              "status": "independent audit of exploratory replay; all history including 2026 already inspected",
              "new_unseen_test": False, "model_fitting": False, "retuning": False}
    lock, metadata, completed = (read_json(path) for path in (
        BASE / "freeze.json", ROUND / "run_metadata.json", ROUND / "complete.json"))
    for key, expected in lock["fingerprints"].items():
        path = REPO / "backend/app/research/gme" / key[5:] if key.startswith("code/") else BASE / key
        assert digest(path) == expected, f"Original fingerprint: {key}"
    assert digest(BASE / "frozen_models.pkl") == lock["model_sha256"]
    assert digest(BASE / "freeze.json") == metadata["original_freeze_sha256"]
    raw_count = 0
    for path in (BASE / "data/manifest.json", ROUND / "data/manifest.json"):
        for source in read_json(path)["sources"]:
            assert digest(BASE / source["path"]) == source["sha256"], source["path"]
            raw_count += 1
    for ticker, info in read_json(ROUND / "data/audit.json")["datasets"].items():
        assert digest(ROUND / f"data/processed/{ticker}.csv") == info["processed_sha256"]
    for name, expected in metadata["input_hashes"].items():
        assert digest(Path(name)) == expected, name
    assert completed["input_hashes"] == metadata["input_hashes"]
    assert completed["new_unseen_test"] is False
    output["provenance"] = {"original_fingerprints": len(lock["fingerprints"]),
                            "raw_sources": raw_count, "new_processed_sources": 4,
                            "round2_input_hashes": len(metadata["input_hashes"]), "all_match": True}

    registry = read_json(ROUND / "candidate_registry.json")
    configs = {row["name"]: row for row in registry["candidates"]}
    targets = {row["name"]: row for row in registry["targets"]}
    assert len(configs) == 42 and len(targets) == 5
    frame = pd.read_csv(ROUND / "features_targets.csv", index_col="date", parse_dates=["date", "label_end_1", "label_end_5", "barrier_exit_date"])
    raw = pd.read_csv(BASE / "data/processed/GME.csv", index_col="date", parse_dates=["date"])
    labels = own_labels(raw).loc[START:END]
    assert frame.index.equals(labels.index)
    for name in ("atr_14", "y_direction_1", "y_direction_5", "y_close_direction_1", "y_pop_5", "y_barrier_5", "barrier_exit_return"):
        close(frame[name], labels[name])
    for name in ("label_end_1", "label_end_5", "barrier_exit_date"):
        assert frame[name].equals(labels[name]), name
    assert frame.barrier_exit_reason.equals(labels.barrier_exit_reason)
    assert frame.barrier_ambiguous.fillna(False).astype(bool).equals(labels.barrier_ambiguous.fillna(False).astype(bool))
    output["independent_ohlc_labels"] = {"rows": len(labels), "all_five_targets_match": True,
        "barrier_reason_counts": labels.barrier_exit_reason.value_counts().to_dict(),
        "barrier_positive_count": int(labels.y_barrier_5.sum()),
        "barrier_labeled_count": int(labels.y_barrier_5.notna().sum()),
        "barrier_ambiguous_count": int((labels.barrier_exit_reason == "stop_ambiguous").sum())}
    output["independent_ohlc_labels"]["replay_periods"] = {
        name: {"labeled": int(part.y_barrier_5.notna().sum()), "positive": int(part.y_barrier_5.sum()),
               "ambiguous_stop_first": int((part.barrier_exit_reason == "stop_ambiguous").sum())}
        for name, part in (("all_2023_2026", labels.loc["2023-01-01":]),
                           ("2023_2025", labels.loc["2023-01-01":"2025-12-31"]),
                           ("2026", labels.loc["2026-01-01":]))}

    aggregate_trials = pd.read_csv(ROUND / "inner_trials.csv", parse_dates=["last_train_label", "test_start", "test_end"])
    # Preserve the original fit-time float values for exact ranking ties.
    trials = pd.concat([pd.read_csv(path, float_precision="round_trip", parse_dates=["last_train_label", "test_start", "test_end"])
                        for path in sorted((ROUND / "blocks").glob("*/inner_trials.csv"))], ignore_index=True)
    assert len(trials) == len(aggregate_trials)
    fits = pd.read_csv(ROUND / "fit_metrics.csv")
    all_p = pd.read_csv(ROUND / "all_predictions.csv", parse_dates=["date", "label_end"])
    selected = pd.read_csv(ROUND / "selected_predictions.csv", parse_dates=["date", "label_end"])
    blocks = sorted(all_p.block.unique())
    assert len(blocks) == 16 and len(trials) == 10080
    assert len(fits) == 6720 and (fits.stage == "outer").sum() == 3360
    assert (trials.last_train_label < trials.test_start).all()
    assert not trials.duplicated(["block", "target", "candidate", "fold"]).any()
    assert not all_p.duplicated(["block", "target", "candidate", "date"]).any()
    assert not selected.duplicated(["target", "selector", "date"]).any()
    checked_inner, checked_selection = 0, 0
    serialization_ties = []
    for target_name, target in targets.items():
        column, horizon = target["column"], target["horizon"]
        eligible = frame.dropna(subset=[column, f"label_end_{horizon}", *LOCAL])
        for block in blocks:
            boundary = pd.Timestamp(block)
            training = eligible[(eligible.index < boundary) & (eligible[f"label_end_{horizon}"] < boundary)]
            expected_test = eligible[(eligible.index >= boundary) & (eligible.index < boundary+pd.DateOffset(months=3))]
            subset = all_p[(all_p.target == target_name) & (all_p.block == block)]
            assert subset.candidate.nunique() == 42
            for candidate, rows in subset.groupby("candidate"):
                rows = rows.sort_values("date")
                assert np.array_equal(rows.date.to_numpy(), expected_test.index.to_numpy())
                close(rows.actual, labels.loc[rows.date, column])
                assert np.array_equal(rows.label_end.to_numpy(), labels.loc[rows.date, f"label_end_{horizon}"].to_numpy())
                if candidate == "prior_252":
                    close(rows.probability, float(training.tail(252)[column].mean()))
            block_trials = trials[(trials.target == target_name) & (trials.block == block)]
            for fold in range(3):
                first = len(training)-189+63*fold
                validation = training.iloc[first:first+63]
                train = training.iloc[:first]
                train = train[train[f"label_end_{horizon}"] < validation.index.min()]
                for trial in block_trials[block_trials.fold == fold].itertuples():
                    used = train.tail(configs[trial.candidate]["window"])
                    assert trial.train_n == len(used)
                    assert trial.last_train_label == used[f"label_end_{horizon}"].max()
                    assert trial.test_start == validation.index.min() and trial.test_end == validation.index.max()
                    checked_inner += 1
            ranking = block_trials.groupby(["candidate", "order"], as_index=False, sort=False)[["accuracy", "brier"]].mean()
            choices = {"brier": ranking.sort_values(["brier", "order"]).iloc[0].candidate,
                       "accuracy": ranking.sort_values(["accuracy", "brier", "order"], ascending=[False, True, True]).iloc[0].candidate}
            integer_ranking = block_trials.assign(correct=block_trials.tp+block_trials.tn).groupby(
                ["candidate", "order"], as_index=False).agg(correct=("correct", "sum"), n=("n", "sum"), brier=("brier", "mean"))
            assert integer_ranking.n.nunique() == 1
            integer_choice = integer_ranking.sort_values(["correct", "brier", "order"], ascending=[False, True, True]).iloc[0].candidate
            assert integer_choice == choices["accuracy"]
            for selector, chosen in choices.items():
                rows = selected[(selected.target == target_name) & (selected.block == block) & (selected.selector == selector)].sort_values("date")
                reference = subset[subset.candidate == chosen].sort_values("date")
                assert set(rows.candidate) == {chosen}
                assert np.array_equal(rows.date.to_numpy(), reference.date.to_numpy())
                close(rows.probability, reference.probability)
                checked_selection += 1
            lossy = aggregate_trials[(aggregate_trials.target == target_name) & (aggregate_trials.block == block)]
            lossy_ranking = lossy.groupby(["candidate", "order"], as_index=False, sort=False)[["accuracy", "brier"]].mean()
            lossy_choice = lossy_ranking.sort_values(["accuracy", "brier", "order"], ascending=[False, True, True]).iloc[0].candidate
            if lossy_choice != choices["accuracy"]:
                serialization_ties.append({"block": block, "target": target_name,
                    "stored_and_roundtrip_choice": choices["accuracy"], "default_parser_choice": lossy_choice})
    output["orchestration"] = {"candidates": 42, "targets": 5, "quarters": 16,
        "inner_rows": len(trials), "outer_fit_rows": int((fits.stage == "outer").sum()),
        "independently_reconstructed_inner_windows": checked_inner,
        "independently_reconstructed_selections": checked_selection,
        "common_candidate_universes": True, "prior252_probabilities_recomputed": True,
        "all_prediction_rows": len(all_p), "selected_prediction_rows": len(selected)}
    output["csv_precision_caveat"] = {"original_block_trials_read_with": "float_precision=round_trip",
        "every_accuracy_winner_verified_with_exact_integer_correct_counts": True,
        "default_parser_exact_tie_differences": serialization_ties,
        "explanation": "Default CSV float parsing can perturb an exact mean-accuracy tie by one floating-point unit. Original block trials preserve the fit-time selection; no models or results were changed."}

    summaries, ablations = [], []
    for target in targets:
        rows = all_p[all_p.target == target]
        model_groups = {"prior_252": rows[rows.candidate == "prior_252"]}
        model_groups.update({f"selected_{selector}": group for selector, group in selected[selected.target == target].groupby("selector")})
        for model, group in model_groups.items():
            for period, part in periods(group):
                summaries.append({"target": target, "model": model, "period": period, **score(part)})
        for window in (252, 504):
            baseline = rows[rows.candidate == f"logit_baseline_C0.1_w{window}"].sort_values("date")
            for feature_set in registry["feature_sets"]:
                if feature_set == "baseline":
                    continue
                candidate = rows[rows.candidate == f"logit_{feature_set}_C0.1_w{window}"].sort_values("date").copy()
                assert np.array_equal(candidate.date.to_numpy(), baseline.date.to_numpy())
                candidate["base_p"] = baseline.probability.to_numpy()
                for period, part in periods(candidate):
                    brier_delta = (part.base_p-part.actual)**2-(part.probability-part.actual)**2
                    accuracy_delta = ((part.probability >= .5) == part.actual).astype(int)-((part.base_p >= .5) == part.actual).astype(int)
                    ablations.append({"target": target, "feature_set": feature_set, "window": window, "period": period,
                        "paired_n": len(part), "brier_gain": float(brier_delta.mean()), "accuracy_gain": float(accuracy_delta.mean())})
    output["selected_and_prior_metrics"] = summaries
    abl = pd.DataFrame(ablations)
    output["best_feature_groups_post_hoc"] = abl.sort_values("brier_gain", ascending=False).groupby(["target", "window", "period"], sort=False).head(1).to_dict("records")
    output["paired_brier_checks"] = {"comparisons": len(abl), "intervals_recomputed": False,
                                      "ranking_is_post_hoc": True, "positive_means_lower_model_brier": True}
    report_metrics = ROUND / "report/metrics.csv"
    report_ablations = ROUND / "report/paired_ablations.csv"
    if report_metrics.exists() and report_ablations.exists():
        published = pd.read_csv(report_metrics).set_index(["target", "model", "period"])
        for item in summaries:
            other = published.loc[item["target"], item["model"], item["period"]]
            for column in ("n", "accuracy", "brier", "positive_outcomes", "positive_predictions"):
                close(item[column], other[column])
        published = pd.read_csv(report_ablations).set_index(["target", "feature_set", "window", "period"])
        for item in ablations:
            other = published.loc[item["target"], item["feature_set"], item["window"], item["period"]]
            close([item["paired_n"], item["brier_gain"], item["accuracy_gain"]], [other.paired_n, other.brier_gain, other.accuracy_gain])
        output["report_point_estimates_match"] = True
    else:
        output["report_point_estimates_match"] = None

    checked_trades, ledgers = 0, []
    for path in sorted((ROUND / "trades").glob("*/*/cost_10/trades.csv")):
        target, selector = path.parents[2].name, path.parents[1].name
        horizon = targets[target]["horizon"]
        ledger = pd.read_csv(path, parse_dates=["signal_date", "entry_date", "exit_date", "planned_exit_date"])
        forecasts = selected[(selected.target == target) & (selected.selector == selector)].set_index("date")
        last_exit = pd.Timestamp.min
        for trade in ledger.itertuples():
            signal_i = raw.index.get_loc(trade.signal_date)
            entry_i, end_i = signal_i+1, signal_i+horizon
            assert trade.entry_date == raw.index[entry_i] and trade.planned_exit_date == raw.index[end_i]
            assert trade.entry_date > last_exit
            assert not (trade.signal_date < BOUNDARY <= trade.planned_exit_date)
            entry = raw.open.iloc[entry_i]
            stop = entry-labels.loc[trade.signal_date, "atr_14"] if target == "barrier_5" else None
            limit = entry+2*labels.loc[trade.signal_date, "atr_14"] if target == "barrier_5" else None
            exit_i, price, reason = raw_exit(raw, entry_i, end_i, stop, limit)
            assert trade.exit_date == raw.index[exit_i] and trade.reason == reason
            assert trade.bars_held == exit_i-entry_i+1
            close(trade.entry_raw, entry)
            close(trade.exit_raw, price)
            close(trade.entry, entry*1.001)
            close(trade.exit, price*.999)
            close(trade.net_return, price*.999/(entry*1.001)-1)
            close(trade.probability, forecasts.loc[trade.signal_date, "probability"])
            threshold = .3 if target == "pop_5" else .35 if target == "barrier_5" else .5
            assert trade.probability >= threshold
            last_exit = trade.exit_date
            checked_trades += 1
        metric = read_json(path.parent / "metrics.json")
        assert metric["trades"] == len(ledger)
        close(np.prod(1+ledger.net_return)-1, metric["total_return"])
        ledgers.append({"target": target, "selector": selector, "trades": len(ledger)})
    output["trade_sample"] = {"cost_bps_per_side": 10, "ledgers": ledgers, "checked_trades": checked_trades,
        "all_sampled_fills_match": True, "all_sampled_net_returns_match": True,
        "limitation": "Audits all trades in the ten primary-cost model ledgers; other costs and adaptive-rule fills are outside this sample."}
    output["limitations"] = ["2026 was already inspected; these are exploratory replays.",
        "Current historical vendor files are not original publication vintages.",
        "Repeated model/feature search remains a selection issue despite chronological purging.",
        "Closing-direction and touch labels differ from next-open, fixed-horizon trading payoffs.",
        "Bootstrap intervals and trained estimator internals were not independently reproduced."]
    output["passed"] = True
    destination = ROUND / "report/independent_audit.json"
    destination.write_text(json.dumps(output, indent=2, allow_nan=False)+"\n")
    print(json.dumps({"passed": True, "path": str(destination), "inner_checks": checked_inner,
                      "label_rows": len(labels), "sampled_trades": checked_trades}))


if __name__ == "__main__":
    main()
