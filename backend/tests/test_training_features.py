from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from app.training.features import FACTOR_NAMES, build_feature_frame, build_supervised_frame, latest_factor_contributions


def _history(rows: int = 140) -> pd.DataFrame:
    base = datetime(2026, 1, 1)
    data = []
    price = 100.0
    for i in range(rows):
        price += 0.2 + (0.8 if i % 17 == 0 else 0.0) - (0.5 if i % 23 == 0 else 0.0)
        data.append(
            {
                "Datetime": base + timedelta(days=i),
                "Open": price - 0.4,
                "High": price + 1.0,
                "Low": price - 1.0,
                "Close": price,
                "Volume": 1_000_000 + i * 1000,
            }
        )
    return pd.DataFrame(data)


def test_feature_frame_contains_all_signal_families() -> None:
    features = build_feature_frame(_history())
    factors = latest_factor_contributions(features)

    assert len(features) == 140
    assert {factor["name"] for factor in factors} == set(FACTOR_NAMES)
    assert "vwap_distance" in features.columns
    assert "donchian_breakout_score" in features.columns


def test_supervised_labels_use_future_rows_without_leaking_features() -> None:
    history = _history()
    supervised = build_supervised_frame(history).frame
    baseline_vwap = float(supervised.loc[50, "vwap_distance"])

    changed = history.copy()
    changed.loc[90:, "Close"] = changed.loc[90:, "Close"] * 5.0
    changed_supervised = build_supervised_frame(changed).frame

    assert float(changed_supervised.loc[50, "vwap_distance"]) == baseline_vwap
    assert pd.notna(supervised.loc[50, "y_return_5"])
    assert supervised.loc[50, "y_return_5"] != supervised.loc[50, "return_5"]
