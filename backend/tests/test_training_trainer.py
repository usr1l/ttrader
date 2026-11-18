from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from app.training.trainer import compute_trade_metrics, train_models, walk_forward_splits


def _trend_history(rows: int = 180) -> pd.DataFrame:
    base = datetime(2025, 9, 1)
    prices = 100 + np.cumsum(np.sin(np.arange(rows) / 8.0) * 0.4 + 0.25)
    return pd.DataFrame(
        {
            "Datetime": [base + timedelta(days=i) for i in range(rows)],
            "Open": prices - 0.4,
            "High": prices + 1.2,
            "Low": prices - 1.1,
            "Close": prices,
            "Volume": [1_000_000 + (i % 20) * 20_000 for i in range(rows)],
        }
    )


def test_walk_forward_splits_are_ordered_out_of_sample() -> None:
    splits = walk_forward_splits(120, n_splits=4)

    assert splits
    for train_idx, test_idx in splits:
        assert train_idx.max() < test_idx.min()
        assert len(train_idx) > len(test_idx)


def test_trade_metrics_require_min_trade_count() -> None:
    metrics = compute_trade_metrics(
        np.array([0.01, -0.01, 0.0]),
        np.array([0.02, 0.03, 0.04]),
        min_trade_count=5,
    )

    assert metrics["trades"] == 2
    assert metrics["passes_min_trades"] is False
    assert metrics["profit_factor"] > 0


def test_train_models_selects_from_walk_forward_candidates(monkeypatch) -> None:
    monkeypatch.setenv("TRAINING_MIN_ROWS", "80")
    monkeypatch.setenv("TRAINING_MIN_TRADES", "4")
    from app import config as cfg

    cfg.get_settings.cache_clear()
    from sklearn.model_selection import TimeSeriesSplit
    split = TimeSeriesSplit.split
    tested_gaps = set()

    def check_folds(splitter, *args, **kwargs):
        tested_gaps.add(splitter.gap)
        for training, validation in split(splitter, *args, **kwargs):
            assert training[-1] + splitter.gap < validation[0]
            yield training, validation

    monkeypatch.setattr(TimeSeriesSplit, "split", check_folds)
    selection = train_models("AAPL", _trend_history())
    assert tested_gaps == {1, 5}

    assert selection.selected is not None
    assert selection.candidates
    assert selection.selected.metrics["trades"] >= 4
    assert "horizon" in selection.selected.metrics


def test_train_models_reports_insufficient_data(monkeypatch) -> None:
    monkeypatch.setenv("TRAINING_MIN_ROWS", "80")
    from app import config as cfg

    cfg.get_settings.cache_clear()
    selection = train_models("AAPL", _trend_history(30))

    assert selection.selected is None
    assert any(item.startswith("insufficient_equity_rows") for item in selection.missing_data)


def test_model_paths_are_confined_to_the_configured_directory(tmp_path, monkeypatch):
    import pytest
    from app.config import get_settings
    from app.models.schemas import TrainingRunCreate
    from app.training.trainer import artifact_path_for

    monkeypatch.setenv("TRAINING_MODEL_DIR", str(tmp_path))
    get_settings.cache_clear()
    assert TrainingRunCreate(ticker="brk.b").ticker == "BRK.B"
    assert artifact_path_for("brk.b", "model") == tmp_path / "BRK.B" / "model.pkl"
    with pytest.raises(ValueError):
        TrainingRunCreate(ticker="bad/name")
    with pytest.raises(ValueError):
        artifact_path_for("ABC", "nested/name")
