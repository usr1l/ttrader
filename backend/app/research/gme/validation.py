"""Chronological model selection, isolated from the application forecaster."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score, average_precision_score, balanced_accuracy_score,
    brier_score_loss, log_loss, mean_pinball_loss, roc_auc_score,
)
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.research.gme.features import FEATURE_SETS

SEED = 20261106
QUANTILES = (0.1, 0.5, 0.9)


@dataclass(frozen=True)
class Target:
    name: str
    column: str
    horizon: int


TARGETS = (
    Target("direction_1", "y_direction_1", 1),
    Target("direction_5", "y_direction_5", 5),
    Target("close_direction_1", "y_close_direction_1", 1),
    Target("pop_5", "y_pop_5", 5),
)


@dataclass(frozen=True)
class Candidate:
    name: str
    family: str
    features: str = "local"
    strength: float = 0.1
    leaf: int = 30
    window: int | None = None


def candidates() -> list[Candidate]:
    result = [Candidate("prevalence", "dummy")]
    for features in ("local", "market"):
        for c in (0.01, 0.1, 1.0):
            result.append(Candidate(f"logit_{features}_C{c:g}", "logit", features, c))
        for leaf in (20, 50):
            result.append(Candidate(f"hist_{features}_leaf{leaf}", "hist", features, leaf=leaf))
        result.append(Candidate(f"forest_{features}_depth4", "forest", features, leaf=20))
    result.extend([
        Candidate("logit_market_C0.1_504", "logit", "market", 0.1, window=504),
        Candidate("hist_market_leaf50_504", "hist", "market", leaf=50, window=504),
    ])
    return result


def make_classifier(candidate: Candidate) -> Any:
    if candidate.family == "dummy":
        estimator = DummyClassifier(strategy="prior")
    elif candidate.family == "logit":
        estimator = LogisticRegression(C=candidate.strength, max_iter=2000, random_state=SEED)
    elif candidate.family == "hist":
        estimator = HistGradientBoostingClassifier(
            max_iter=100, learning_rate=0.05, max_leaf_nodes=7,
            min_samples_leaf=candidate.leaf, l2_regularization=10,
            early_stopping=False, random_state=SEED,
        )
    elif candidate.family == "forest":
        estimator = RandomForestClassifier(
            n_estimators=100, max_depth=4, min_samples_leaf=candidate.leaf,
            max_features=0.7, n_jobs=1, random_state=SEED,
        )
    else:
        raise ValueError(candidate.family)
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), estimator)


def predict_up(model: Any, features: pd.DataFrame) -> np.ndarray:
    classes = list(model.classes_)
    if 1 not in classes:
        return np.zeros(len(features))
    return model.predict_proba(features)[:, classes.index(1)]


def eligible(frame: pd.DataFrame, target: Target) -> pd.DataFrame:
    # All candidates share a row universe. Market gaps are imputed from training only.
    return frame.dropna(subset=[target.column, f"label_end_{target.horizon}", *FEATURE_SETS["local"]])


def training_before(frame: pd.DataFrame, target: Target, boundary: pd.Timestamp) -> pd.DataFrame:
    data = eligible(frame, target)
    return data[(data.index < boundary) & (data[f"label_end_{target.horizon}"] < boundary)]


def purged_splits(frame: pd.DataFrame, horizon: int, *, n_splits: int = 3, test_size: int = 63):
    """Actual end-time purging, including gaps caused by excluded corporate actions."""
    if len(frame) < n_splits * test_size + 126:
        raise ValueError("Insufficient history for declared chronological inner validation")
    for train, test in TimeSeriesSplit(n_splits=n_splits, test_size=test_size).split(frame):
        boundary = frame.index[test[0]]
        train = train[(frame.iloc[train][f"label_end_{horizon}"] < boundary).to_numpy()]
        if len(train) < 100:
            raise ValueError("Insufficient purged training observations")
        if not (frame.iloc[train][f"label_end_{horizon}"] < boundary).all():
            raise AssertionError("Training label crosses validation boundary")
        yield train, test


def classification_metrics(y: Any, probabilities: Any) -> dict[str, Any]:
    y, p = np.asarray(y, dtype=int), np.asarray(probabilities, dtype=float)
    if len(y) == 0:
        return {"n": 0}
    pred = p >= 0.5
    tp = int(((y == 1) & pred).sum())
    fp = int(((y == 0) & pred).sum())
    fn = int(((y == 1) & ~pred).sum())
    tn = int(((y == 0) & ~pred).sum())
    both = len(np.unique(y)) == 2
    return {
        "n": len(y), "up_rate": float(y.mean()), "accuracy": float(accuracy_score(y, pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y, pred)) if both else None,
        "brier": float(brier_score_loss(y, p)),
        "log_loss": float(log_loss(y, np.clip(p, 1e-8, 1-1e-8), labels=[0, 1])),
        "roc_auc": float(roc_auc_score(y, p)) if both else None,
        "average_precision": float(average_precision_score(y, p)) if both else None,
        "precision_up": tp / (tp + fp) if tp + fp else None,
        "recall_up": tp / (tp + fn) if tp + fn else None,
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
    }


def fit_candidate(candidate: Candidate, training: pd.DataFrame, target: Target):
    used = training.tail(candidate.window) if candidate.window else training
    model = make_classifier(candidate if used[target.column].nunique() > 1 else Candidate("constant", "dummy", candidate.features))
    model.fit(used[FEATURE_SETS[candidate.features]], used[target.column].astype(int))
    return model, used


def select_classifier(training: pd.DataFrame, target: Target, *, block: str):
    trials: list[dict[str, Any]] = []
    folds = list(purged_splits(training, target.horizon))
    registry = candidates()
    for rank, candidate in enumerate(registry):
        for fold, (train_idx, val_idx) in enumerate(folds):
            train, val = training.iloc[train_idx], training.iloc[val_idx]
            model, used = fit_candidate(candidate, train, target)
            p = predict_up(model, val[FEATURE_SETS[candidate.features]])
            metrics = classification_metrics(val[target.column], p)
            trials.append({
                "block": block, "target": target.name, "candidate": candidate.name,
                "candidate_order": rank, "fold": fold, "train_n": len(used),
                "train_start": str(used.index.min().date()), "train_end": str(used.index.max().date()),
                "max_train_label_end": str(used[f"label_end_{target.horizon}"].max().date()),
                "validation_start": str(val.index.min().date()), "validation_end": str(val.index.max().date()),
                **metrics,
            })
    trial_frame = pd.DataFrame(trials)
    scores = trial_frame.groupby(["candidate", "candidate_order"], sort=False)[["brier", "accuracy", "balanced_accuracy"]].mean().reset_index()
    scores = scores.sort_values(["brier", "candidate_order"], kind="stable")
    winner = next(c for c in registry if c.name == scores.iloc[0]["candidate"])
    return winner, trial_frame, scores


class QuantileModel:
    """Three fixed quantiles; sort crossings without looking at realized outcomes."""
    def __init__(self, features: str):
        self.features = features
        self.models: list[Any] = []
        self.empirical: np.ndarray | None = None

    def fit(self, training: pd.DataFrame, column: str):
        self.models = []
        self.empirical = None
        if self.features == "empirical":
            self.empirical = np.quantile(training[column].tail(252), QUANTILES)
        else:
            for q in QUANTILES:
                model = make_pipeline(
                    SimpleImputer(strategy="median"),
                    HistGradientBoostingRegressor(
                        loss="quantile", quantile=q, max_iter=100, learning_rate=0.05,
                        max_leaf_nodes=7, min_samples_leaf=30, l2_regularization=10,
                        early_stopping=False, random_state=SEED,
                    ),
                )
                model.fit(training[FEATURE_SETS[self.features]], training[column])
                self.models.append(model)
        return self

    def predict(self, frame: pd.DataFrame) -> tuple[np.ndarray, int]:
        if self.empirical is not None:
            return np.tile(self.empirical, (len(frame), 1)), 0
        raw = np.column_stack([m.predict(frame[FEATURE_SETS[self.features]]) for m in self.models])
        crosses = int((np.diff(raw, axis=1) < 0).any(axis=1).sum())
        return np.sort(raw, axis=1), crosses


def quantile_metrics(actual: Any, predicted: np.ndarray) -> dict[str, Any]:
    y = np.asarray(actual, dtype=float)
    if not len(y):
        return {"n": 0}
    return {
        "n": len(y), "mae": float(np.mean(np.abs(y-predicted[:, 1]))),
        "zero_return_mae": float(np.mean(np.abs(y))),
        "coverage_80": float(((y >= predicted[:, 0]) & (y <= predicted[:, 2])).mean()),
        "mean_width": float(np.mean(predicted[:, 2]-predicted[:, 0])),
        "pinball": float(np.mean([mean_pinball_loss(y, predicted[:, i], alpha=q) for i, q in enumerate(QUANTILES)])),
        "below_lower": float((y < predicted[:, 0]).mean()),
        "above_upper": float((y > predicted[:, 2]).mean()),
    }


def select_quantiles(training: pd.DataFrame, horizon: int, *, block: str):
    rows = []
    column = f"return_close_{horizon}"
    for order, features in enumerate(("empirical", "local", "market")):
        for fold, (train, val) in enumerate(purged_splits(training, horizon)):
            fitted = QuantileModel(features).fit(training.iloc[train], column)
            predicted, crossings = fitted.predict(training.iloc[val])
            rows.append({"block": block, "horizon": horizon, "features": features, "order": order,
                         "fold": fold, "crossings": crossings,
                         **quantile_metrics(training.iloc[val][column], predicted)})
    trials = pd.DataFrame(rows)
    scores = trials.groupby(["features", "order"], sort=False)["pinball"].mean().reset_index().sort_values(["pinball", "order"])
    return str(scores.iloc[0]["features"]), trials


def block_bootstrap(values: np.ndarray, *, block: int = 20, samples: int = 2000) -> tuple[float, float]:
    """Moving-block percentile interval; descriptive, without selection correction."""
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    if len(values) == 0:
        return (float("nan"), float("nan"))
    size = min(block, len(values))
    rng = np.random.default_rng(SEED)
    starts = rng.integers(0, len(values)-size+1, size=(samples, int(np.ceil(len(values)/size))))
    indices = (starts[..., None] + np.arange(size)).reshape(samples, -1)[:, :len(values)]
    estimates = values[indices].mean(axis=1)
    return tuple(float(x) for x in np.quantile(estimates, [0.025, 0.975]))


def registry() -> dict[str, Any]:
    return {"seed": SEED, "classifier_candidates": [asdict(c) for c in candidates()],
            "targets": [asdict(t) for t in TARGETS], "quantile_candidates": ["empirical", "local", "market"],
            "quantiles": QUANTILES, "feature_sets": FEATURE_SETS,
            "selection": "mean inner Brier loss, tie by registry order",
            "inner_folds": 3, "inner_test_sessions": 63, "purge": "training label_end < first validation signal date"}
