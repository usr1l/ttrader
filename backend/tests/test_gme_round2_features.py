from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from app.research.gme.features import FEATURE_SETS as ORIGINAL_SETS
from app.research.gme.features import add_targets, build_features
from app.research.gme.round2.data import (
    EXTERNAL_COLUMNS, load_extended_frame, parse_index_history, refresh_extra_data,
    verify_frozen_study,
)
from app.research.gme.round2.features import (
    FEATURE_GROUPS, FEATURE_SETS, build_extended_features, build_round2_frame,
    direction_streak,
)


def bars(rows: int = 180) -> pd.DataFrame:
    index = pd.bdate_range("2024-01-02", periods=rows, name="date")
    t = np.arange(rows)
    close = 30 + t * .03 + np.sin(t / 3)
    opening = close * (1 + .008 * np.cos(t / 7))
    return pd.DataFrame({
        "open": opening, "high": np.maximum(opening, close) + .8,
        "low": np.minimum(opening, close) - .7, "close": close,
        "volume": 1000.0 + t * 3, "spy_close": 400 + t*.1 + np.cos(t/9),
        "vix_close": 20 + np.sin(t/10), "xrt_close": 65 + t*.03 + np.sin(t/13),
        "iwm_close": 180 + t*.06 + np.sin(t/11), "vix9d_close": 18 + np.sin(t/8),
        "vix3m_close": 22 + np.sin(t/14),
    }, index=index)


def fake_frozen_root(tmp_path: Path, source: pd.DataFrame | None = None) -> Path:
    source = bars(180) if source is None else source
    root = tmp_path / "research" / "gme"
    processed = root / "data" / "processed"
    processed.mkdir(parents=True)
    prices = source[["open", "high", "low", "close", "volume"]]
    prices.to_csv(processed / "GME.csv", index_label="date")
    spy = prices.copy()
    for column in ("open", "high", "low", "close"):
        spy[column] = source["spy_close"] * (0.999 if column in ("open", "low") else 1.001 if column == "high" else 1)
    spy.to_csv(processed / "SPY.csv", index_label="date")
    source[["vix_close"]].rename(columns={"vix_close": "close"}).to_csv(processed / "VIX.csv", index_label="date")
    model = root / "frozen_models.pkl"
    model.write_bytes(b"locally-generated-test-model-bytes")
    hashes = {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest() for path in processed.glob("*.csv")}
    (root / "freeze.json").write_text(json.dumps({"fingerprints": hashes, "model_sha256": hashlib.sha256(model.read_bytes()).hexdigest()}))
    return root


def test_feature_groups_preserve_baseline_and_have_no_duplicate_inputs() -> None:
    frame = bars()
    built = build_extended_features(frame)
    baseline = build_features(frame)
    assert FEATURE_SETS["baseline"] == ORIGINAL_SETS["market"]
    assert_frame_equal(built[FEATURE_SETS["baseline"]], baseline[ORIGINAL_SETS["market"]])
    assert len(FEATURE_SETS["all"]) == len(set(FEATURE_SETS["all"])) == 64
    assert set(FEATURE_GROUPS) == {"gap", "fast_reversal", "range", "liquidity", "residual", "external"}
    assert not built[FEATURE_SETS["all"]].iloc[130:].isna().any().any()


def test_features_are_invariant_to_future_rows_and_appended_history() -> None:
    frame = bars()
    changed = frame.copy()
    changed.iloc[140:] *= 4
    before, after = build_extended_features(frame), build_extended_features(changed)
    assert_frame_equal(before.iloc[:140], after.iloc[:140])
    assert_frame_equal(before.iloc[:140], build_extended_features(frame.iloc[:140]))


def test_gap_and_intraday_decomposition_use_current_open_only() -> None:
    frame = bars()
    result = build_extended_features(frame)
    i = 120
    gap = frame.open / frame.close.shift(1)
    intraday = frame.close / frame.open
    assert result.iloc[i].gap_return1 == pytest.approx(gap.iloc[i] - 1)
    assert result.iloc[i].intraday_return1 == pytest.approx(intraday.iloc[i] - 1)
    assert (1+result.iloc[i].gap_return1) * (1+result.iloc[i].intraday_return1) == pytest.approx(1+result.iloc[i].return_1)
    assert result.iloc[i].log_gap_sum5 == pytest.approx(np.log(gap.iloc[i-4:i+1]).sum())
    assert result.iloc[i].gap_minus_intraday5 == pytest.approx(np.log(gap.iloc[i-4:i+1]).sum() - np.log(intraday.iloc[i-4:i+1]).sum())
    reversal = ((gap-1)*(intraday-1) < 0).iloc[i-19:i+1].mean()
    assert result.iloc[i].gap_reversal_frequency20 == pytest.approx(reversal)


def test_direction_streak_resets_on_flat_and_missing() -> None:
    close = pd.Series([10, 11, 12, 11, 10, 10, 12, np.nan, 11, 12], dtype=float)
    expected = pd.Series([np.nan, 1, 2, -1, -2, 0, 1, np.nan, np.nan, 1], dtype=float)
    pd.testing.assert_series_equal(direction_streak(close), expected.rename("direction_streak"))


def test_short_rsi_and_prior_percentile() -> None:
    frame = bars()
    frame["close"] = 20 + np.arange(len(frame))*.1
    frame["open"], frame["high"], frame["low"] = frame.close-.05, frame.close+.1, frame.close-.1
    result = build_extended_features(frame)
    assert result.rsi_2.iloc[2] == 100
    assert result.rsi_5.iloc[5] == 100
    returns = frame.close.pct_change(fill_method=None)
    assert result.return_percentile100_prior.iloc[120] == pytest.approx((returns.iloc[20:120] <= returns.iloc[120]).mean())
    assert result.return_percentile100_prior.iloc[:101].isna().all()


def test_candle_ranges_parkinson_and_downside_share() -> None:
    frame = bars()
    result = build_extended_features(frame)
    i = 130
    assert abs(result.iloc[i].body_fraction) + result.iloc[i].upper_wick_fraction + result.iloc[i].lower_wick_fraction == pytest.approx(1)
    expected = np.sqrt((np.log(frame.high / frame.low).iloc[i-4:i+1]**2).mean()/(4*np.log(2)))
    assert result.iloc[i].parkinson_vol5 == pytest.approx(expected)
    returns = frame.close.pct_change(fill_method=None).iloc[i-19:i+1]
    assert result.iloc[i].downside_variance_share20 == pytest.approx(returns.clip(upper=0).pow(2).sum()/returns.pow(2).sum())
    assert result.iloc[i].range_to_prior_atr == pytest.approx((frame.high.iloc[i]-frame.low.iloc[i])/result.atr_14.iloc[i-1])
    assert result.iloc[i].distance_priorlow20 == pytest.approx(frame.close.iloc[i]/frame.low.iloc[i-20:i].min()-1)


def test_liquidity_units_and_prior_denominator() -> None:
    frame = bars()
    frame["volume"] = 1000.0
    frame.loc[frame.index[120], "volume"] = 10_000
    result = build_extended_features(frame)
    assert result.volume_ratio5_prior20.iloc[120] == pytest.approx(2.8)
    assert result.log_volume_change1.iloc[120] == pytest.approx(np.log(10))
    dollar = frame.close * frame.volume
    expected = (frame.close.pct_change(fill_method=None).abs()/dollar).iloc[101:121].mean()*1e6
    assert result.amihud20.iloc[120] == pytest.approx(expected)
    assert result.dollar_volume_ratio5_prior20.iloc[120] == pytest.approx(dollar.iloc[116:121].mean()/dollar.iloc[100:120].mean())


def test_beta_is_fitted_strictly_before_signal_session() -> None:
    frame = bars()
    t = np.arange(len(frame))
    spy_return = .001 + .003*np.sin(t/4)
    gme_return = .0005 + 1.7*spy_return
    frame["spy_close"] = 400*np.cumprod(1+spy_return)
    frame["close"] = 30*np.cumprod(1+gme_return)
    frame["open"], frame["high"], frame["low"] = frame.close*.999, frame.close*1.01, frame.close*.99
    result = build_extended_features(frame)
    assert result.spy_beta60_prior.iloc[120] == pytest.approx(1.7)
    assert result.spy_alpha60_prior.iloc[120] == pytest.approx(.0005)
    assert result.residual_return1.iloc[120] == pytest.approx(0, abs=1e-12)
    altered = frame.copy()
    altered.loc[altered.index[120], ["open", "high", "low", "close", "spy_close"]] *= 2
    after = build_extended_features(altered)
    assert after.spy_beta60_prior.iloc[120] == result.spy_beta60_prior.iloc[120]
    assert after.spy_alpha60_prior.iloc[120] == result.spy_alpha60_prior.iloc[120]
    assert after.residual_return1.iloc[120] != result.residual_return1.iloc[120]


def test_zero_ranges_and_volume_do_not_create_infinity() -> None:
    frame = bars()
    frame.loc[frame.index[120], ["open", "high", "low"]] = frame.close.iloc[120]
    frame.loc[frame.index[120], "volume"] = 0
    result = build_extended_features(frame)
    assert result.loc[frame.index[120], ["body_fraction", "upper_wick_fraction", "lower_wick_fraction", "amihud20", "log_volume_change1"]].isna().all()
    assert not np.isinf(result[FEATURE_SETS["all"]].to_numpy()).any()


def test_external_missing_values_remain_missing() -> None:
    frame = bars()
    frame.loc[frame.index[120], ["xrt_close", "vix9d_close"]] = np.nan
    result = build_extended_features(frame)
    assert pd.isna(result.xrt_return1.iloc[120])
    assert pd.isna(result.xrt_return1.iloc[121])
    assert pd.isna(result.xrt_return5.iloc[125])
    assert pd.isna(result.vix9d_vix_ratio.iloc[120])
    missing = build_extended_features(frame.drop(columns=list(EXTERNAL_COLUMNS.values())))
    assert missing[FEATURE_GROUPS["external"]].isna().all().all()


def test_index_parser_accepts_named_close_and_rejects_bad_rows() -> None:
    content = "DATE,VIX3M\n01/02/2024,22.1\n01/04/2024,23.4\n"
    result = parse_index_history(content, ticker="VIX3M", start="2024-01-01", end="2024-01-05")
    assert len(result) == 2
    assert pd.Timestamp("2024-01-03") not in result.index
    for invalid in [content+"01/04/2024,22.0\n", content.replace("22.1", "0"), content.replace("22.1", "missing")]:
        with pytest.raises(ValueError):
            parse_index_history(invalid, ticker="VIX3M", start="2024-01-01", end="2024-01-05")


def test_snapshot_guard_and_missing_source_join(tmp_path: Path) -> None:
    root = fake_frozen_root(tmp_path)
    before = verify_frozen_study(root)
    frame = load_extended_frame(root)
    assert frame[list(EXTERNAL_COLUMNS.values())].isna().all().all()
    built = build_round2_frame(root)
    expected = add_targets(build_features(frame))
    assert_frame_equal(built[["entry_open", "return_trade_1", "return_trade_5", "y_pop_5"]], expected[["entry_open", "return_trade_1", "return_trade_5", "y_pop_5"]])
    assert verify_frozen_study(root)["fingerprints"] == before["fingerprints"]
    path = root / "data" / "processed" / "GME.csv"
    path.write_text(path.read_text()+"\n")
    with pytest.raises(ValueError, match="fingerprint changed"):
        load_extended_frame(root)


def test_refresh_rejects_future_end_and_existing_snapshot(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unfinished regular session"):
        refresh_extra_data(tmp_path, end="2099-01-01")
    root = fake_frozen_root(tmp_path)
    (root / "round2" / "data" / "processed").mkdir(parents=True)
    with pytest.raises(FileExistsError, match="snapshot exists"):
        refresh_extra_data(root)


@pytest.mark.parametrize("damage", ["changed", "missing"])
def test_external_processed_snapshot_is_checked(tmp_path: Path, damage: str) -> None:
    source = bars()
    root = fake_frozen_root(tmp_path, source)
    processed = root / "round2" / "data" / "processed"
    processed.mkdir(parents=True)
    path = processed / "XRT.csv"
    source[["open", "high", "low", "close", "volume"]].to_csv(path, index_label="date")
    item = {"status": "available", "processed_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    (processed.parent / "audit.json").write_text(json.dumps({"datasets": {"XRT": item}}))
    assert load_extended_frame(root).xrt_close.notna().all()
    if damage == "changed":
        path.write_text(path.read_text()+"\n")
        with pytest.raises(ValueError, match="Round-two processed fingerprint changed"):
            load_extended_frame(root)
    else:
        path.unlink()
        with pytest.raises(FileNotFoundError, match="Recorded round-two source is missing"):
            load_extended_frame(root)


def test_failed_download_is_archived_without_fake_values(tmp_path: Path, monkeypatch) -> None:
    root = fake_frozen_root(tmp_path)

    class FailingClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            return httpx.Response(403, content=b"source unavailable", request=httpx.Request("GET", url))

    monkeypatch.setattr("app.research.gme.round2.data.httpx.Client", FailingClient)
    audit = refresh_extra_data(root)
    assert all(row["status"] == "unavailable" for row in audit["datasets"].values())
    assert audit["frozen_before"]["fingerprints"] == audit["frozen_after"]["fingerprints"]
    raw = root / "round2" / "data" / "raw" / audit["snapshot_id"]
    manifest = json.loads((raw / "manifest.json").read_text())
    assert len(manifest["sources"]) == 4
    assert all(row["http_status"] == 403 for row in manifest["sources"])
    assert load_extended_frame(root)[list(EXTERNAL_COLUMNS.values())].isna().all().all()
