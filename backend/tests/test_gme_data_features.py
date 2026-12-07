from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from app.research.gme.data import parse_yahoo, refresh_data, validate_bars
from app.research.gme.features import FEATURE_SETS, add_targets, build_features, wilder_average, wilder_rsi


def bars(rows: int = 150, start: str = "2024-01-02") -> pd.DataFrame:
    index = pd.bdate_range(start, periods=rows, name="date")
    close = 30 + np.arange(rows) * 0.03 + np.sin(np.arange(rows) / 3)
    return pd.DataFrame({"open": close - 0.2, "high": close + 0.8, "low": close - 0.7, "close": close, "volume": 1000 + np.arange(rows) * 2, "spy_close": 400 + np.arange(rows) * 0.1 + np.cos(np.arange(rows) / 9), "vix_close": 20 + np.sin(np.arange(rows) / 10)}, index=index)


def test_features_are_invariant_to_future_prices_and_volume() -> None:
    original = bars()
    changed = original.copy()
    changed.loc[changed.index[100]:, ["open", "high", "low", "close", "volume", "spy_close", "vix_close"]] *= 3
    before = build_features(original)
    after = build_features(changed)
    assert_frame_equal(before.iloc[:100], after.iloc[:100])
    assert not before.loc[:, FEATURE_SETS["market"]].iloc[70].isna().any()


def test_wilder_rsi_rising_falling_flat_and_seed() -> None:
    assert wilder_rsi(pd.Series(np.arange(40, dtype=float))).iloc[-1] == 100
    assert wilder_rsi(pd.Series(-np.arange(40, dtype=float))).iloc[-1] == 0
    assert wilder_rsi(pd.Series(np.ones(40))).iloc[-1] == 50
    values = pd.Series([1.0, 2.0, 3.0, 10.0])
    average = wilder_average(values, 3)
    assert average.iloc[:2].isna().all()
    assert average.iloc[2] == 2
    assert average.iloc[3] == pytest.approx(14 / 3)
    assert wilder_rsi(pd.Series(np.arange(20, dtype=float))).iloc[:14].isna().all()


def test_relative_volume_excludes_current_session() -> None:
    frame = bars()
    frame["volume"] = 1000.0
    frame.iloc[50, frame.columns.get_loc("volume")] = 10_000.0
    assert build_features(frame).iloc[50]["relative_volume_20"] == 10


def test_targets_use_next_open_and_exact_complete_horizon() -> None:
    frame = bars(20)
    result = add_targets(frame)
    assert result.iloc[3]["entry_date"] == frame.index[4]
    assert result.iloc[3]["label_end_5"] == frame.index[8]
    assert result.iloc[3]["return_trade_5"] == pytest.approx(frame.iloc[8].close / frame.iloc[4].open - 1)
    assert result.iloc[3]["future_high_5"] == frame.iloc[4:9].high.max()
    assert result.iloc[3]["future_low_5"] == frame.iloc[4:9].low.min()
    assert result.iloc[3]["return_close_1"] == pytest.approx(frame.iloc[4].close / frame.iloc[3].close - 1)
    assert result["y_pop_5"].iloc[-5:].isna().all()
    assert result["y_direction_1"].iloc[-1:].isna().all()
    assert result["range_return_high_5"].iloc[-5:].isna().all()


def test_warrant_boundary_is_flagged_and_target_excluded() -> None:
    frame = bars(20, "2025-09-23")
    result = add_targets(frame)
    row = result.loc["2025-10-02"]
    assert row["crossing_boundary_1"]
    assert row["crossing_boundary_5"]
    assert pd.isna(row["y_direction_1"])
    assert pd.isna(row["y_pop_5"])
    assert pd.notna(result.loc["2025-10-03", "y_direction_1"])


def test_missing_vix_remains_missing() -> None:
    frame = bars()
    frame.loc[frame.index[80], "vix_close"] = np.nan
    result = build_features(frame)
    assert pd.isna(result.iloc[80]["vix_level"])
    assert pd.isna(result.iloc[85]["vix_change_5"])


@pytest.mark.parametrize("kind", ["duplicate", "missing", "negative", "envelope", "unsorted"])
def test_validation_rejects_bad_observations(kind: str) -> None:
    frame = bars(3)
    if kind == "duplicate":
        frame.index = pd.DatetimeIndex([frame.index[0], frame.index[0], frame.index[2]], name="date")
    elif kind == "missing":
        frame.loc[frame.index[0], "close"] = np.nan
    elif kind == "negative":
        frame.loc[frame.index[0], "volume"] = -1
    elif kind == "envelope":
        frame.loc[frame.index[0], "high"] = 1
    else:
        frame = frame.iloc[::-1]
    with pytest.raises(ValueError):
        validate_bars(frame)


def yahoo_payload() -> dict:
    dates = pd.date_range("2026-11-03 09:30", periods=3, freq="D", tz="America/New_York")
    return {"chart": {"result": [{"timestamp": [int(date.timestamp()) for date in dates], "meta": {"regularMarketPrice": 999}, "indicators": {"quote": [{"open": [10, 11, 12], "high": [12, 13, 14], "low": [9, 10, 11], "close": [11, 12, None], "volume": [100, 120, 130]}], "adjclose": [{"adjclose": [8, 9, None]}]}}], "error": None}}


def test_yahoo_partial_tail_excluded_without_adjustment_or_metadata_fill() -> None:
    frame, audit = parse_yahoo(yahoo_payload(), ticker="GME", start="2026-11-03", end="2026-11-05")
    assert len(frame) == 2
    assert frame.iloc[0].close == 11
    assert frame.iloc[0].adjclose == 8
    assert audit["excluded_rows"][0]["date"] == "2026-11-05"
    assert audit["metadata_not_used_to_fill_bars"]


def test_yahoo_interior_missing_bar_fails() -> None:
    payload = yahoo_payload()
    payload["chart"]["result"][0]["indicators"]["quote"][0]["close"] = [None, 12, 13]
    with pytest.raises(ValueError, match="inside history"):
        parse_yahoo(payload, ticker="GME", start="2026-11-03", end="2026-11-05")


def test_refresh_rejects_future_end_before_fetching(tmp_path) -> None:
    with pytest.raises(ValueError, match="unfinished regular session"):
        refresh_data(tmp_path, end="2099-01-01")
    assert not (tmp_path / "research" / "gme" / "data").exists()
