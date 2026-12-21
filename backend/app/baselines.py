"""Random Forest and XGBoost tabular baselines with persistence and feature importances."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List
import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from xgboost import XGBClassifier

ANTIBIOTICS = ["ceftriaxone", "azithromycin", "ciprofloxacin"]


def train_baselines(
    x_train: np.ndarray,
    y_train: np.ndarray,
    seed: int = 42,
    rf_estimators: int = 500,
    xgb_estimators: int = 300,
    xgb_max_depth: int = 6,
    xgb_lr: float = 0.05,
    class_weighting: bool = True,
) -> Dict[str, Dict[str, object]]:
    """
    Trains separate binary RF and XGBoost classifiers per antibiotic,
    ignoring missing AST labels (encoded as -1).
    """
    trained: Dict[str, Dict[str, object]] = {"rf": {}, "xgboost": {}}
    n_jobs = int(os.getenv("ML_N_JOBS", "2"))
    for idx, drug in enumerate(ANTIBIOTICS):
        mask = y_train[:, idx] != -1
        xd, yd = x_train[mask], y_train[mask, idx].astype(int)
        if len(np.unique(yd)) < 2 or len(yd) < 4:
            continue

        rf = RandomForestClassifier(
            n_estimators=rf_estimators,
            random_state=seed,
            class_weight="balanced" if class_weighting else None,
            n_jobs=n_jobs,
        )
        rf.fit(xd, yd)
        trained["rf"][drug] = rf

        pos = int((yd == 1).sum())
        neg = int((yd == 0).sum())
        spw = float(neg / max(pos, 1)) if class_weighting else 1.0
        xgb = XGBClassifier(
            n_estimators=xgb_estimators,
            max_depth=xgb_max_depth,
            learning_rate=xgb_lr,
            subsample=0.85,
            colsample_bytree=0.85,
            scale_pos_weight=spw,
            random_state=seed,
            eval_metric="logloss",
            n_jobs=n_jobs,
        )
        xgb.fit(xd, yd)
        trained["xgboost"][drug] = xgb

    return trained


def extract_baseline_feature_importance(
    models: Dict[str, object],
    feature_names: List[str],
) -> Dict[str, float]:
    """Average normalized feature importances across trained drug estimators."""
    if not models or not feature_names:
        return {}
    accum = np.zeros(len(feature_names), dtype=np.float64)
    count = 0
    for clf in models.values():
        imp = getattr(clf, "feature_importances_", None)
        if imp is not None and len(imp) == len(feature_names):
            total = float(np.sum(imp))
            if total > 0:
                accum += imp / total
                count += 1
    if count == 0:
        return {}
    avg = accum / float(count)
    return {fn: round(float(avg[i]), 6) for i, fn in enumerate(feature_names) if avg[i] > 0}


def save_baselines(trained: Dict[str, Dict[str, object]], checkpoint_dir: Path) -> None:
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    if trained.get("rf"):
        joblib.dump(trained["rf"], checkpoint_dir / "rf_baselines.joblib")
    if trained.get("xgboost"):
        joblib.dump(trained["xgboost"], checkpoint_dir / "xgb_baselines.joblib")


def load_baselines(checkpoint_dir: Path) -> Dict[str, Dict[str, object]]:
    loaded: Dict[str, Dict[str, object]] = {"rf": {}, "xgboost": {}}
    rf_path = checkpoint_dir / "rf_baselines.joblib"
    xgb_path = checkpoint_dir / "xgb_baselines.joblib"
    if rf_path.exists():
        loaded["rf"] = joblib.load(rf_path)
    if xgb_path.exists():
        loaded["xgboost"] = joblib.load(xgb_path)
    return loaded
