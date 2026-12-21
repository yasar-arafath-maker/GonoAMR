"""Probability calibration (Temperature Scaling, Platt, Isotonic), ECE, and abstention policy."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple
import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression


def expected_calibration_error(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 10) -> float:
    """Compute Expected Calibration Error (ECE) over uniformly spaced probability bins."""
    if len(y_true) == 0:
        return 0.0
    probs = np.clip(probs, 0.0, 1.0)
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = float(len(y_true))
    for i in range(n_bins):
        if i < n_bins - 1:
            mask = (probs >= bins[i]) & (probs < bins[i + 1])
        else:
            mask = (probs >= bins[i]) & (probs <= bins[i + 1])
        if mask.sum() == 0:
            continue
        acc = float(y_true[mask].mean())
        conf = float(probs[mask].mean())
        ece += (float(mask.sum()) / n) * abs(acc - conf)
    return float(ece)


def build_reliability_bins(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 8) -> List[Dict[str, object]]:
    """Build reliability diagram bins matching frontend Recharts CalibrationBin schema."""
    if len(y_true) == 0:
        return []
    probs = np.clip(probs, 0.0, 1.0)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    out: List[Dict[str, object]] = []
    for i in range(n_bins):
        mask = (probs >= edges[i]) & (probs < edges[i + 1] if i < n_bins - 1 else probs <= edges[i + 1])
        count = int(mask.sum())
        if count == 0:
            continue
        out.append(
            {
                "binCenter": round(float((edges[i] + edges[i + 1]) / 2.0), 3),
                "avgConfidence": round(float(probs[mask].mean()), 4),
                "empiricalAccuracy": round(float(y_true[mask].mean()), 4),
                "count": count,
            }
        )
    return out


def brier_score(y_true: np.ndarray, probs: np.ndarray) -> float:
    if len(y_true) == 0:
        return 0.0
    return float(np.mean((probs - y_true) ** 2))


def sigmoid(logits: np.ndarray) -> np.ndarray:
    clipped = np.clip(logits, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-clipped))


def logit_from_prob(probs: np.ndarray) -> np.ndarray:
    eps = 1e-6
    p = np.clip(probs, eps, 1.0 - eps)
    return np.log(p / (1.0 - p))


def fit_temperature_scalar_numpy(val_logits: np.ndarray, val_targets: np.ndarray) -> float:
    """Grid + refinement temperature scaling in pure NumPy (zero dependency issues)."""
    if len(val_targets) < 4 or len(np.unique(val_targets)) < 2:
        return 1.0

    best_t = 1.0
    best_nll = float("inf")
    grid = np.concatenate([np.linspace(0.25, 1.5, 26), np.linspace(1.6, 5.0, 18)])
    for t in grid:
        p = np.clip(sigmoid(val_logits / t), 1e-6, 1.0 - 1e-6)
        nll = -float(np.mean(val_targets * np.log(p) + (1.0 - val_targets) * np.log(1.0 - p)))
        if nll < best_nll:
            best_nll = nll
            best_t = float(t)
    return round(best_t, 4)


def fit_posthoc_calibrator(
    val_probs: np.ndarray,
    val_targets: np.ndarray,
    method: str = "temperature_scaling",
) -> Tuple[Optional[object], Dict[str, object]]:
    """Fit Platt, Isotonic, or Temperature scaler strictly on the validation split."""
    if len(val_targets) < 6 or len(np.unique(val_targets)) < 2:
        return None, {"method": "none", "reason": "Insufficient validation samples or single class", "temperature": 1.0}

    if method == "isotonic":
        iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip")
        iso.fit(val_probs, val_targets)
        return iso, {
            "method": "isotonic",
            "temperature": 1.0,
            "xThresholds": [round(float(x), 6) for x in iso.X_thresholds_],
            "yThresholds": [round(float(y), 6) for y in iso.y_thresholds_],
        }

    if method == "platt":
        lr = LogisticRegression(C=1.0, solver="lbfgs")
        lr.fit(logit_from_prob(val_probs).reshape(-1, 1), val_targets.astype(int))
        return lr, {
            "method": "platt",
            "coef": float(lr.coef_[0][0]),
            "intercept": float(lr.intercept_[0]),
            "temperature": 1.0,
        }

    # Default: Temperature Scaling
    temp = fit_temperature_scalar_numpy(logit_from_prob(val_probs), val_targets)
    return None, {"method": "temperature_scaling", "temperature": temp}


def apply_calibration(probs: np.ndarray, params: Dict[str, object]) -> np.ndarray:
    """Apply saved JSON-serializable calibration parameters at inference time."""
    method = str(params.get("method", "none"))
    if method == "temperature_scaling":
        t = max(float(params.get("temperature", 1.0)), 0.05)
        return sigmoid(logit_from_prob(probs) / t)
    if method == "platt":
        coef = float(params.get("coef", 1.0))
        intercept = float(params.get("intercept", 0.0))
        return sigmoid(coef * logit_from_prob(probs) + intercept)
    if method == "isotonic":
        xs = params.get("xThresholds")
        ys = params.get("yThresholds")
        if isinstance(xs, list) and isinstance(ys, list) and len(xs) >= 2 and len(xs) == len(ys):
            return np.clip(np.interp(np.clip(probs, 0.0, 1.0), np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)), 0.0, 1.0)
    return np.clip(probs, 0.0, 1.0)


def apply_uncertainty_policy(
    prob_resistant: float,
    abstain_threshold: float = 0.65,
    feature_coverage_ratio: Optional[float] = None,
    min_feature_coverage: float = 0.0,
) -> Tuple[str, bool, Optional[str]]:
    """
    Convert a calibrated probability P(Resistant) into an honest call + uncertainty flag.
    Abstains whenever confidence max(P, 1-P) < abstain_threshold.
    """
    p = float(np.clip(prob_resistant, 0.0, 1.0))
    confidence = max(p, 1.0 - p)
    if confidence < abstain_threshold:
        return (
            "Abstained",
            True,
            f"Calibrated confidence ({confidence:.2f}) is below abstain gate ({abstain_threshold:.2f}); confirm by laboratory AST.",
        )
    if feature_coverage_ratio is not None and feature_coverage_ratio < min_feature_coverage:
        return (
            "Abstained",
            True,
            f"Low resistance-feature coverage ({feature_coverage_ratio:.0%}); confirm by laboratory AST.",
        )
    call = "Resistant" if p >= 0.5 else "Susceptible"
    return call, False, None
