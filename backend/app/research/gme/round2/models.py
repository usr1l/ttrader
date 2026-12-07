"""Finite exploratory model grid with train-only transforms and purged selection."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.research.gme.validation import (
    Candidate, Target, TARGETS as ORIGINAL_TARGETS, make_classifier,
    predict_up, classification_metrics, purged_splits,
)
from app.research.gme.round2.features import FEATURE_SETS

TARGETS = (*ORIGINAL_TARGETS, Target("barrier_5", "y_barrier_5", 5))


@dataclass(frozen=True)
class Experiment:
    name: str
    family: str
    feature_set: str = "baseline"
    window: int = 504
    c: float = 0.1
    leaf: int = 20
    neighbors: int = 25
    half_life: int | None = None


def registry() -> list[Experiment]:
    result = [Experiment(f"prior_{w}", "dummy", window=w) for w in (63, 252, 504)]
    for features in FEATURE_SETS:
        for window in (252, 504):
            result.append(Experiment(f"logit_{features}_C0.1_w{window}", "logit", features, window))
    for features in ("baseline", "all"):
        for c in (0.01, 1.0):
            for window in (126, 504):
                result.append(Experiment(f"logit_{features}_C{c:g}_w{window}", "logit", features, window, c))
        for leaf in (20, 50):
            for window in (252, 504):
                result.append(Experiment(f"hist_{features}_leaf{leaf}_w{window}", "hist", features, window, leaf=leaf))
        for neighbors in (25, 75):
            result.append(Experiment(f"knn_{features}_k{neighbors}_w504", "knn", features, neighbors=neighbors))
    result.extend([
        Experiment("logit_all_C0.1_decay126", "logit", "all", half_life=126),
        Experiment("hist_all_leaf50_decay126", "hist", "all", leaf=50, half_life=126),
        Experiment("prior_decay126", "dummy", half_life=126),
    ])
    return result


def make_model(config: Experiment, one_class: bool = False):
    if config.family == "knn" and not one_class:
        return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), StandardScaler(),
                             KNeighborsClassifier(n_neighbors=config.neighbors, weights="uniform", n_jobs=1))
    return make_classifier(Candidate(config.name, "dummy" if one_class else config.family,
                                     strength=config.c, leaf=config.leaf))


def fit(config: Experiment, training: pd.DataFrame, target: Target):
    used = training.tail(config.window)
    model = make_model(config, used[target.column].nunique() < 2)
    kwargs = {}
    if config.half_life is not None:
        weights = 2 ** (-np.arange(len(used)-1, -1, -1) / config.half_life)
        kwargs[f"{model.steps[-1][0]}__sample_weight"] = weights
    model.fit(used[FEATURE_SETS[config.feature_set]], used[target.column].astype(int), **kwargs)
    return model, used


def predict(model: Any, data: pd.DataFrame, config: Experiment):
    return predict_up(model, data[FEATURE_SETS[config.feature_set]])


def select(training: pd.DataFrame, target: Target, block: str):
    records = []
    folds = list(purged_splits(training, target.horizon))
    for order, config in enumerate(registry()):
        for fold, (train, validation) in enumerate(folds):
            model, used = fit(config, training.iloc[train], target)
            test = training.iloc[validation]
            records.append({"block": block, "target": target.name, "candidate": config.name,
                            "order": order, "fold": fold, "train_n": len(used),
                            "last_train_label": used[f"label_end_{target.horizon}"].max(),
                            "test_start": test.index.min(), "test_end": test.index.max(),
                            **classification_metrics(test[target.column], predict(model, test, config))})
    trials = pd.DataFrame(records)
    ranking = trials.groupby(["candidate", "order"], sort=False)[["accuracy", "brier", "balanced_accuracy"]].mean().reset_index()
    names = {
        "brier": ranking.sort_values(["brier", "order"]).iloc[0]["candidate"],
        "accuracy": ranking.sort_values(["accuracy", "brier", "order"], ascending=[False, True, True]).iloc[0]["candidate"],
    }
    return names, trials


def serialize_registry():
    return {"candidates": [asdict(c) for c in registry()], "feature_sets": FEATURE_SETS,
            "targets": [asdict(t) for t in TARGETS], "selectors": ["brier", "accuracy"],
            "status": "exploratory replay of previously inspected history"}
