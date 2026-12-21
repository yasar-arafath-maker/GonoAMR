"""End-to-end reproducible multi-split, multi-seed training CLI for RF, XGBoost, Transformer, GNN & Hybrid.

Usage (all 3 splits into one unified evaluation_bundle.json):
  python -m app.train \
    --features data/prepared/features.csv \
    --metadata data/prepared/metadata.csv \
    --config exp_config.json \
    --splits all \
    --out runs/exp01 \
    --checkpoints checkpoints
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.nn.functional as F
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)

from .baselines import ANTIBIOTICS, save_baselines, train_baselines
from .calibration import (
    apply_calibration,
    brier_score,
    build_reliability_bins,
    expected_calibration_error,
    fit_posthoc_calibrator,
)
from .graph_builder import build_graph_structure, save_graph_artifact
from .models import GNNOnlyClassifier, HybridTransformerGNN, TransformerOnlyClassifier
from .splits import make_splits


def set_seed(seed: int) -> None:
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def encode_targets(df: pd.DataFrame) -> np.ndarray:
    out = np.full((len(df), len(ANTIBIOTICS)), -1, dtype=np.int64)
    for j, drug in enumerate(ANTIBIOTICS):
        col = f"{drug}_ast"
        vals = df[col].fillna("NA").astype(str).str.upper().str.strip()
        out[vals.isin(["R", "RESISTANT", "1", "NON-SUSCEPTIBLE"]).to_numpy(), j] = 1
        out[vals.isin(["S", "SUSCEPTIBLE", "0"]).to_numpy(), j] = 0
    return out


def get_trainable_drugs(y_train: np.ndarray) -> List[str]:
    """Return antibiotics with at least 4 labeled rows and both R/S classes in training split."""
    trainable: List[str] = []
    for j, drug in enumerate(ANTIBIOTICS):
        mask = y_train[:, j] != -1
        if int(mask.sum()) >= 4 and len(np.unique(y_train[mask, j])) >= 2:
            trainable.append(drug)
    return trainable


def compute_pos_weights(
    y_train: np.ndarray,
    enabled: bool,
    max_pos_weight: float = 30.0,
) -> torch.Tensor:
    weights = []
    cap = max(1.0, float(max_pos_weight))
    for j in range(len(ANTIBIOTICS)):
        if not enabled:
            weights.append(1.0)
            continue
        mask = y_train[:, j] != -1
        pos = float((y_train[mask, j] == 1).sum())
        neg = float((y_train[mask, j] == 0).sum())
        weights.append(max(0.2, min(cap, neg / max(pos, 1.0))) if pos > 0 and neg > 0 else 1.0)
    return torch.tensor(weights, dtype=torch.float32)


def evaluate_binary(y_true: np.ndarray, probs: np.ndarray) -> Dict[str, object]:
    preds = (probs >= 0.5).astype(int)
    has_both = len(np.unique(y_true)) >= 2
    auc = float(roc_auc_score(y_true, probs)) if has_both else None
    pr_auc = float(average_precision_score(y_true, probs)) if has_both else None
    fpr, tpr, _ = roc_curve(y_true, probs) if has_both else ([], [], [])
    cm = confusion_matrix(y_true, preds, labels=[0, 1])
    tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))
    return {
        "rocAuc": auc,
        "prAuc": pr_auc,
        "f1Score": float(f1_score(y_true, preds, zero_division=0)),
        "precision": float(precision_score(y_true, preds, zero_division=0)),
        "recall": float(recall_score(y_true, preds, zero_division=0)),
        "accuracy": float(accuracy_score(y_true, preds)),
        "ece": expected_calibration_error(y_true, probs),
        "brierScore": brier_score(y_true, probs),
        "nTest": int(len(y_true)),
        "rocPoints": [{"fpr": round(float(x), 4), "tpr": round(float(y), 4)} for x, y in zip(fpr, tpr)],
        "calibrationBins": build_reliability_bins(y_true, probs),
        "confusionMatrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
    }


def masked_bce_loss(
    logits: torch.Tensor,
    targets: torch.Tensor,
    pos_weight: torch.Tensor,
    active_drug_mask: Optional[torch.Tensor] = None,
) -> torch.Tensor:
    mask = targets != -1
    if active_drug_mask is not None:
        mask = mask & active_drug_mask.to(logits.device).unsqueeze(0)
    if not mask.any():
        return logits.sum() * 0.0
    safe_t = targets.clamp(min=0).float()
    loss_mat = F.binary_cross_entropy_with_logits(
        logits, safe_t, pos_weight=pos_weight.to(logits.device), reduction="none"
    )
    return loss_mat[mask].mean()


def train_torch_model(
    model_id: str,
    model: nn.Module,
    x_tr: np.ndarray,
    y_tr: np.ndarray,
    x_va: np.ndarray,
    y_va: np.ndarray,
    x_te: np.ndarray,
    edge_index: torch.Tensor,
    cfg: Dict[str, object],
    device: torch.device,
) -> Tuple[np.ndarray, np.ndarray, nn.Module, List[Dict[str, object]]]:
    model = model.to(device)
    edge_index = edge_index.to(device)
    max_pw = float(cfg.get("maxPosWeight", 30.0))
    pos_weight = compute_pos_weights(y_tr, bool(cfg.get("classWeighting", True)), max_pos_weight=max_pw).to(device)
    trainable_drugs = get_trainable_drugs(y_tr)
    active_mask = torch.tensor([d in trainable_drugs for d in ANTIBIOTICS], dtype=torch.bool, device=device)
    if not trainable_drugs:
        raise ValueError("No antibiotic has both R and S classes (>=4 labeled rows) in the training split.")
    opt = torch.optim.AdamW(model.parameters(), lr=float(cfg.get("learningRate", 5e-4)), weight_decay=1e-4)

    epochs = int(cfg.get("epochs", 80))
    batch_size = min(int(cfg.get("batchSize", 64)), max(4, len(x_tr)))

    x_tr_t = torch.tensor(x_tr, dtype=torch.float32)
    y_tr_t = torch.tensor(y_tr, dtype=torch.long)
    x_va_t = torch.tensor(x_va, dtype=torch.float32, device=device) if len(x_va) > 0 else None
    y_va_t = torch.tensor(y_va, dtype=torch.long, device=device) if len(y_va) > 0 else None
    x_te_t = torch.tensor(x_te, dtype=torch.float32, device=device)

    best_val_loss = float("inf")
    best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    history: List[Dict[str, object]] = []

    def forward_fn(xb: torch.Tensor) -> torch.Tensor:
        if model_id == "transformer":
            return model(xb)
        return model(xb, edge_index)

    for epoch in range(1, epochs + 1):
        model.train()
        perm = torch.randperm(len(x_tr_t))
        epoch_loss_sum = 0.0
        n_batches = 0
        for start in range(0, len(x_tr_t), batch_size):
            idx = perm[start : start + batch_size]
            xb = x_tr_t[idx].to(device)
            yb = y_tr_t[idx].to(device)
            opt.zero_grad()
            logits = forward_fn(xb)
            loss = masked_bce_loss(logits, yb, pos_weight, active_drug_mask=active_mask)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
            opt.step()
            epoch_loss_sum += float(loss.item())
            n_batches += 1

        avg_tr_loss = epoch_loss_sum / max(n_batches, 1)
        val_loss: Optional[float] = None
        if x_va_t is not None and y_va_t is not None and ((y_va_t != -1) & active_mask.unsqueeze(0)).any():
            model.eval()
            with torch.no_grad():
                val_loss = float(masked_bce_loss(forward_fn(x_va_t), y_va_t, pos_weight, active_drug_mask=active_mask).item())
            if val_loss < best_val_loss:
                best_val_loss = val_loss
                best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

        history.append(
            {
                "epoch": epoch,
                "trainLoss": round(avg_tr_loss, 6),
                "valLoss": round(val_loss, 6) if val_loss is not None else None,
            }
        )
        if epoch == 1 or epoch == epochs or epoch % max(1, epochs // 4) == 0:
            vl_str = f"{val_loss:.4f}" if val_loss is not None else "n/a"
            print(f"  [{model_id}] epoch {epoch}/{epochs} · train_loss={avg_tr_loss:.4f} · val_loss={vl_str}")

    model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        val_probs = (
            torch.sigmoid(forward_fn(x_va_t)).cpu().numpy()
            if x_va_t is not None
            else np.zeros((0, len(ANTIBIOTICS)), dtype=np.float32)
        )
        test_probs = torch.sigmoid(forward_fn(x_te_t)).cpu().numpy()

    return val_probs, test_probs, model, history


def parse_split_list(raw: str, cfg_default: str) -> List[str]:
    if not raw or raw.lower() == "config":
        return [cfg_default]
    if raw.lower() == "all":
        return ["random", "lineage_held_out", "temporal"]
    items = [s.strip() for s in raw.split(",") if s.strip()]
    allowed = {"random", "lineage_held_out", "temporal"}
    for item in items:
        if item not in allowed:
            raise ValueError(f"Unsupported split '{item}'. Choose from random, lineage_held_out, temporal, all.")
    return items


def _read_id_manifest(path: Path) -> List[str]:
    if not path.exists():
        raise ValueError(f"Required split manifest not found: {path}")
    ids = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate isolate IDs detected inside manifest: {path}")
    return ids


def load_split_from_manifests(
    merged: pd.DataFrame,
    split_dir: Path,
    split_type: str,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Dict[str, object]]:
    """Load exact train/val/test isolate IDs from verified manifests without regenerating or dropping IDs."""
    candidate = split_dir / split_type
    resolved_dir = candidate if (candidate / "train_ids.txt").exists() else split_dir

    train_ids = _read_id_manifest(resolved_dir / "train_ids.txt")
    val_ids = _read_id_manifest(resolved_dir / "val_ids.txt")
    test_ids = _read_id_manifest(resolved_dir / "test_ids.txt")

    tr_set, va_set, te_set = set(train_ids), set(val_ids), set(test_ids)
    id_overlap = len(tr_set & va_set) + len(tr_set & te_set) + len(va_set & te_set)
    if id_overlap > 0:
        raise ValueError(
            f"Leakage detected in manifests under {resolved_dir}: {id_overlap} overlapping isolate ID(s) across train/val/test."
        )

    all_df_ids = set(merged["isolate_id"].astype(str))
    missing_from_data = sorted((tr_set | va_set | te_set) - all_df_ids)
    if missing_from_data:
        raise ValueError(
            f"Split manifest {resolved_dir} references {len(missing_from_data)} isolate ID(s) missing from features/metadata (e.g. {missing_from_data[:5]})."
        )
    if not train_ids or not test_ids:
        raise ValueError(f"Split manifest {resolved_dir} must have non-empty train_ids.txt and test_ids.txt.")

    id_col = merged["isolate_id"].astype(str)
    train_df = merged[id_col.isin(tr_set)].sort_values("isolate_id").reset_index(drop=True)
    val_df = merged[id_col.isin(va_set)].sort_values("isolate_id").reset_index(drop=True)
    test_df = merged[id_col.isin(te_set)].sort_values("isolate_id").reset_index(drop=True)

    # Leakage verification respecting manifest columns
    def _overlap(a: pd.DataFrame, b: pd.DataFrame, col: str) -> int:
        if col not in a.columns or col not in b.columns or len(a) == 0 or len(b) == 0:
            return 0
        sa = set(a[col].dropna().astype(str).str.strip()) - {""}
        sb = set(b[col].dropna().astype(str).str.strip()) - {""}
        return len(sa & sb)

    lin_col = "lineage_group" if "lineage_group" in merged.columns else "lineage_mlst"
    lin_tr_te = _overlap(train_df, test_df, lin_col)
    lin_tr_va = _overlap(train_df, val_df, lin_col)
    lin_va_te = _overlap(val_df, test_df, lin_col)
    hash_tr_te = _overlap(train_df, test_df, "sequence_hash")
    hash_tr_va = _overlap(train_df, val_df, "sequence_hash")

    temporal_violations = 0
    if split_type == "temporal" and "year" in merged.columns:
        tr_yrs = pd.to_numeric(train_df["year"], errors="coerce").dropna().astype(int)
        va_yrs = pd.to_numeric(val_df["year"], errors="coerce").dropna().astype(int)
        te_yrs = pd.to_numeric(test_df["year"], errors="coerce").dropna().astype(int)
        if len(tr_yrs) and len(va_yrs) and tr_yrs.max() >= va_yrs.min():
            temporal_violations += int((tr_yrs >= va_yrs.min()).sum())
        if len(va_yrs) and len(te_yrs) and va_yrs.max() >= te_yrs.min():
            temporal_violations += int((va_yrs >= te_yrs.min()).sum())
        if len(tr_yrs) and len(te_yrs) and tr_yrs.max() >= te_yrs.min():
            temporal_violations += int((tr_yrs >= te_yrs.min()).sum())

    leakage_pass = (
        id_overlap == 0
        and hash_tr_te == 0
        and hash_tr_va == 0
        and (split_type != "lineage_held_out" or (lin_tr_te == 0 and lin_tr_va == 0 and lin_va_te == 0))
        and (split_type != "temporal" or temporal_violations == 0)
    )
    if not leakage_pass:
        raise ValueError(
            f"Leakage audit FAILED for manifest {resolved_dir} (lin={lin_tr_te}/{lin_tr_va}/{lin_va_te}, temporal={temporal_violations})."
        )

    def _balance(df_part: pd.DataFrame) -> Dict[str, Dict[str, int]]:
        stats: Dict[str, Dict[str, int]] = {}
        for drug in ANTIBIOTICS:
            col = f"{drug}_ast"
            vals = df_part[col].fillna("NA").astype(str).str.upper().str.strip()
            r_n = int(vals.isin(["R", "RESISTANT", "1", "NON-SUSCEPTIBLE"]).sum())
            s_n = int(vals.isin(["S", "SUSCEPTIBLE", "0"]).sum())
            stats[drug] = {"R": r_n, "S": s_n, "NA": len(df_part) - r_n - s_n}
        return stats

    excluded_count = len(all_df_ids - (tr_set | va_set | te_set))
    audit: Dict[str, object] = {
        "splitType": split_type,
        "splitSource": "external_manifest",
        "manifestDir": str(resolved_dir),
        "trainCount": len(train_df),
        "valCount": len(val_df),
        "testCount": len(test_df),
        "excludedFromManifestCount": excluded_count,
        "duplicateIdOverlap": id_overlap,
        "lineageColumnChecked": lin_col,
        "lineageOverlapTrainTest": lin_tr_te,
        "lineageOverlapTrainVal": lin_tr_va,
        "lineageOverlapValTest": lin_va_te,
        "duplicateHashOverlapTrainTest": hash_tr_te,
        "duplicateHashOverlapTrainVal": hash_tr_va,
        "temporalViolations": temporal_violations,
        "leakagePass": leakage_pass,
        "labelBalance": {
            "train": _balance(train_df),
            "val": _balance(val_df),
            "test": _balance(test_df),
        },
    }
    return train_df, val_df, test_df, audit


def run_single_split(
    merged: pd.DataFrame,
    feature_cols: List[str],
    split_type: str,
    seeds: List[int],
    cfg: Dict[str, object],
    device: torch.device,
    save_checkpoints_to: Optional[Path],
    dataset_name: str,
    run_id: str,
    split_dir: Optional[Path] = None,
) -> Dict[str, object]:
    """Train & evaluate all 5 models on one split strategy (optionally across multiple seeds)."""
    graph_mode = str(cfg.get("graphMode", "merged"))
    cal_method = str(cfg.get("calibrationMethod", "temperature_scaling"))

    per_seed_metrics: Dict[Tuple[str, str], List[Dict[str, object]]] = {}
    roc_curves: List[Dict[str, object]] = []
    cal_curves: List[Dict[str, object]] = []
    confusion_matrices: List[Dict[str, object]] = []
    calibration_params: Dict[str, Dict[str, Dict[str, object]]] = {}
    training_histories: Dict[str, List[Dict[str, object]]] = {}
    trained_drugs_by_model: Dict[str, List[str]] = {}
    first_audit: Optional[Dict[str, object]] = None

    for seed_idx, seed in enumerate(seeds):
        set_seed(seed)
        if split_dir is not None:
            train_df, val_df, test_df, audit = load_split_from_manifests(merged, split_dir, split_type)
        else:
            train_df, val_df, test_df, audit = make_splits(merged, split_type=split_type, seed=seed)
        if first_audit is None:
            first_audit = audit
        print(f"\n=== Split={split_type} · Seed={seed} ({seed_idx + 1}/{len(seeds)}) · source={audit.get('splitSource', 'internal')} ===")
        print(
            f"  n_train={audit['trainCount']} · n_val={audit['valCount']} · n_test={audit['testCount']} · leakagePass={audit['leakagePass']}"
        )

        x_tr = train_df[feature_cols].to_numpy(dtype=np.float32)
        y_tr = encode_targets(train_df)
        x_va = val_df[feature_cols].to_numpy(dtype=np.float32)
        y_va = encode_targets(val_df)
        x_te = test_df[feature_cols].to_numpy(dtype=np.float32)
        y_te = encode_targets(test_df)

        graph_data = build_graph_structure(
            feature_cols,
            x_tr,
            mode=graph_mode,
            cooccurrence_threshold=float(cfg.get("cooccurrenceThreshold", 0.25)),
        )
        edge_index_t = torch.tensor(graph_data["edgeIndex"], dtype=torch.long)

        save_now = save_checkpoints_to is not None and seed_idx == 0
        if save_now and save_checkpoints_to is not None:
            save_checkpoints_to.mkdir(parents=True, exist_ok=True)
            save_graph_artifact(graph_data, save_checkpoints_to / "graph_artifact.json")

        def record_eval(model_id: str, drug_idx: int, drug: str, val_p: np.ndarray, test_p: np.ndarray):
            v_mask = y_va[:, drug_idx] != -1 if len(y_va) > 0 else np.array([], dtype=bool)
            if len(v_mask) > 0 and v_mask.sum() > 0:
                _, c_params = fit_posthoc_calibrator(val_p[v_mask], y_va[v_mask, drug_idx], method=cal_method)
            else:
                c_params = {"method": "none", "temperature": 1.0}
            if seed_idx == 0:
                calibration_params.setdefault(model_id, {})[drug] = c_params

            t_mask = y_te[:, drug_idx] != -1
            if t_mask.sum() == 0:
                return
            calibrated_test = apply_calibration(test_p[t_mask], c_params)
            ev = evaluate_binary(y_te[t_mask, drug_idx], calibrated_test)
            per_seed_metrics.setdefault((model_id, drug), []).append(ev)

            if seed_idx == 0:
                roc_curves.append(
                    {"modelId": model_id, "antibiotic": drug, "splitType": split_type, "points": ev["rocPoints"]}
                )
                cal_curves.append(
                    {"modelId": model_id, "antibiotic": drug, "splitType": split_type, "bins": ev["calibrationBins"]}
                )
                cm = ev["confusionMatrix"]
                confusion_matrices.append(
                    {"modelId": model_id, "antibiotic": drug, "splitType": split_type, **cm}  # type: ignore[arg-type]
                )

        # 1. RF & XGBoost
        baselines = train_baselines(
            x_tr,
            y_tr,
            seed=seed,
            rf_estimators=int(cfg.get("rfEstimators", 500)),
            xgb_max_depth=int(cfg.get("xgbMaxDepth", 6)),
            xgb_lr=float(cfg.get("xgbLearningRate", 0.05)),
            class_weighting=bool(cfg.get("classWeighting", True)),
        )
        if save_now and save_checkpoints_to is not None:
            save_baselines(baselines, save_checkpoints_to)
        for mid in ("rf", "xgboost"):
            for j, drug in enumerate(ANTIBIOTICS):
                clf = baselines[mid].get(drug)
                if clf is None:
                    continue
                vp = clf.predict_proba(x_va)[:, 1] if len(x_va) > 0 else np.array([])
                tp = clf.predict_proba(x_te)[:, 1]
                record_eval(mid, j, drug, vp, tp)

        torch_trainable_drugs = get_trainable_drugs(y_tr)
        if seed_idx == 0:
            trained_drugs_by_model["rf"] = sorted(baselines["rf"].keys())
            trained_drugs_by_model["xgboost"] = sorted(baselines["xgboost"].keys())
            trained_drugs_by_model["transformer"] = list(torch_trainable_drugs)
            trained_drugs_by_model["gnn"] = list(torch_trainable_drugs)
            trained_drugs_by_model["hybrid"] = list(torch_trainable_drugs)
        print(
            f"  pos_weight={compute_pos_weights(y_tr, bool(cfg.get('classWeighting', True)), float(cfg.get('maxPosWeight', 30.0))).tolist()} "
            f"· trainable_drugs={torch_trainable_drugs}"
        )

        # 2. Transformer-only
        tf_model = TransformerOnlyClassifier(
            num_features=len(feature_cols),
            d_model=int(cfg.get("transformerDim", 128)),
            transformer_heads=int(cfg.get("transformerHeads", 4)),
            transformer_layers=int(cfg.get("transformerLayers", 3)),
            dropout=float(cfg.get("dropout", 0.2)),
        )
        tf_vp, tf_tp, tf_model, tf_hist = train_torch_model(
            "transformer", tf_model, x_tr, y_tr, x_va, y_va, x_te, edge_index_t, cfg, device
        )
        if seed_idx == 0:
            training_histories["transformer"] = tf_hist
        if save_now and save_checkpoints_to is not None:
            torch.save(
                {
                    "state_dict": tf_model.state_dict(),
                    "config": cfg,
                    "num_features": len(feature_cols),
                    "trained_drugs": list(torch_trainable_drugs),
                },
                save_checkpoints_to / "transformer_only.pt",
            )
        for j, drug in enumerate(ANTIBIOTICS):
            if drug not in torch_trainable_drugs:
                continue
            record_eval("transformer", j, drug, tf_vp[:, j] if len(x_va) > 0 else np.array([]), tf_tp[:, j])

        # 3. GNN-only (with learned node-identity embeddings)
        gnn_model = GNNOnlyClassifier(
            num_features=len(feature_cols),
            gnn_hidden=int(cfg.get("gnnHiddenDim", 128)),
            gnn_layers=int(cfg.get("gnnLayers", 2)),
            gnn_arch=str(cfg.get("gnnArch", "GAT")),
            dropout=float(cfg.get("dropout", 0.2)),
        )
        gnn_vp, gnn_tp, gnn_model, gnn_hist = train_torch_model(
            "gnn", gnn_model, x_tr, y_tr, x_va, y_va, x_te, edge_index_t, cfg, device
        )
        if seed_idx == 0:
            training_histories["gnn"] = gnn_hist
        if save_now and save_checkpoints_to is not None:
            torch.save(
                {
                    "state_dict": gnn_model.state_dict(),
                    "config": cfg,
                    "num_features": len(feature_cols),
                    "trained_drugs": list(torch_trainable_drugs),
                },
                save_checkpoints_to / "gnn_only.pt",
            )
        for j, drug in enumerate(ANTIBIOTICS):
            if drug not in torch_trainable_drugs:
                continue
            record_eval("gnn", j, drug, gnn_vp[:, j] if len(x_va) > 0 else np.array([]), gnn_tp[:, j])

        # 4. Hybrid Fusion
        hyb_model = HybridTransformerGNN(
            num_features=len(feature_cols),
            d_model=int(cfg.get("transformerDim", 128)),
            transformer_heads=int(cfg.get("transformerHeads", 4)),
            transformer_layers=int(cfg.get("transformerLayers", 3)),
            gnn_hidden=int(cfg.get("gnnHiddenDim", 128)),
            gnn_layers=int(cfg.get("gnnLayers", 2)),
            gnn_arch=str(cfg.get("gnnArch", "GAT")),
            fusion_method=str(cfg.get("fusionMethod", "gated_cross_attention")),
            dropout=float(cfg.get("dropout", 0.2)),
        )
        hyb_vp, hyb_tp, hyb_model, hyb_hist = train_torch_model(
            "hybrid", hyb_model, x_tr, y_tr, x_va, y_va, x_te, edge_index_t, cfg, device
        )
        if seed_idx == 0:
            training_histories["hybrid"] = hyb_hist
        if save_now and save_checkpoints_to is not None:
            torch.save(
                {
                    "state_dict": hyb_model.state_dict(),
                    "config": cfg,
                    "num_features": len(feature_cols),
                    "trained_drugs": list(torch_trainable_drugs),
                },
                save_checkpoints_to / "hybrid_transformer_gnn.pt",
            )
        for j, drug in enumerate(ANTIBIOTICS):
            if drug not in torch_trainable_drugs:
                continue
            record_eval("hybrid", j, drug, hyb_vp[:, j] if len(x_va) > 0 else np.array([]), hyb_tp[:, j])

        if save_now and save_checkpoints_to is not None:
            schema_meta = {
                "runId": run_id,
                "trainedAt": datetime.now(timezone.utc).isoformat(),
                "datasetName": dataset_name,
                "splitType": split_type,
                "graphMode": graph_mode,
                "calibrationMethod": cal_method,
                "featureNames": feature_cols,
                "trainedDrugsByModel": trained_drugs_by_model,
                "config": cfg,
                "splitAudit": first_audit,
            }
            (save_checkpoints_to / "feature_schema.json").write_text(json.dumps(schema_meta, indent=2), encoding="utf-8")
            (save_checkpoints_to / "calibration.json").write_text(json.dumps(calibration_params, indent=2), encoding="utf-8")

    # Aggregate mean + 95% CI across seeds
    metrics_rows: List[Dict[str, object]] = []
    for (mid, drug), ev_list in sorted(per_seed_metrics.items()):
        def avg(key: str) -> Optional[float]:
            vals = [float(e[key]) for e in ev_list if e.get(key) is not None]
            return round(float(np.mean(vals)), 4) if vals else None

        aucs = [float(e["rocAuc"]) for e in ev_list if e.get("rocAuc") is not None]
        ci_lo = ci_hi = None
        if len(aucs) >= 2:
            half = 1.96 * float(np.std(aucs, ddof=1)) / float(np.sqrt(len(aucs)))
            ci_lo = round(max(0.0, float(np.mean(aucs)) - half), 4)
            ci_hi = round(min(1.0, float(np.mean(aucs)) + half), 4)

        metrics_rows.append(
            {
                "modelId": mid,
                "splitType": split_type,
                "antibiotic": drug,
                "rocAuc": avg("rocAuc"),
                "prAuc": avg("prAuc"),
                "f1Score": avg("f1Score"),
                "precision": avg("precision"),
                "recall": avg("recall"),
                "accuracy": avg("accuracy"),
                "ece": avg("ece"),
                "brierScore": avg("brierScore"),
                "ciLower95": ci_lo,
                "ciUpper95": ci_hi,
                "seeds": len(ev_list),
                "nTest": int(ev_list[0]["nTest"]),
            }
        )

    return {
        "splitType": split_type,
        "audit": first_audit,
        "metrics": metrics_rows,
        "rocCurves": roc_curves,
        "calibrationCurves": cal_curves,
        "confusionMatrices": confusion_matrices,
        "trainingHistories": training_histories,
    }


def main():
    parser = argparse.ArgumentParser(description="Train RF, XGBoost, Transformer, GNN & Hybrid AMR models.")
    parser.add_argument("--features", required=True, help="CSV with isolate_id + binary/numeric gene-mutation features.")
    parser.add_argument("--metadata", required=True, help="CSV with isolate_id, year, lineage_mlst, and *_ast columns.")
    parser.add_argument("--config", required=True, help="Exported JSON config from the GonoAMR web studio.")
    parser.add_argument("--splits", default="config", help="'config', 'all', or comma-separated split list.")
    parser.add_argument(
        "--split-dir",
        default=None,
        help="Optional directory with verified train_ids.txt/val_ids.txt/test_ids.txt manifests (or <split_type>/ subdirs). Never silently regenerates.",
    )
    parser.add_argument("--multi-seed", action="store_true", help="Run all seeds listed in config.multiSeeds.")
    default_runs = os.getenv("RUNS_DIR", "runs")
    default_ckpt = os.getenv("CHECKPOINT_DIR", "checkpoints")
    parser.add_argument("--out", default=f"{default_runs}/latest", help="Output directory for evaluation_bundle.json & training_log.json.")
    parser.add_argument("--checkpoints", default=default_ckpt, help="Directory to write model checkpoints.")
    args = parser.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    base_seed = int(cfg.get("randomSeed", 42))
    seeds = [int(s) for s in cfg.get("multiSeeds", [base_seed])] if args.multi_seed else [base_seed]
    split_list = parse_split_list(args.splits, str(cfg.get("splitType", "lineage_held_out")))
    split_dir_path = Path(args.split_dir) if args.split_dir else None

    feat_df = pd.read_csv(args.features)
    meta_df = pd.read_csv(args.metadata)
    merged = meta_df.merge(feat_df, on="isolate_id", how="inner")

    feature_cols = [c for c in feat_df.columns if c != "isolate_id"]
    for drug in ANTIBIOTICS:
        if f"{drug}_ast" not in merged.columns:
            raise ValueError(f"Missing AST column: {drug}_ast")

    run_id = f"run_{int(datetime.now(timezone.utc).timestamp())}"
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    ckpt_dir = Path(args.checkpoints)
    ckpt_split = "lineage_held_out" if "lineage_held_out" in split_list else split_list[0]

    print(
        f"GonoAMR training run={run_id} · device={device} · features={len(feature_cols)} · splits={split_list} · split_dir={split_dir_path} · seeds={seeds}"
    )

    all_metrics: List[Dict[str, object]] = []
    all_roc: List[Dict[str, object]] = []
    all_cal: List[Dict[str, object]] = []
    all_cm: List[Dict[str, object]] = []
    all_logs: Dict[str, object] = {}
    skipped_splits: Dict[str, str] = {}

    for sp in split_list:
        try:
            res = run_single_split(
                merged=merged,
                feature_cols=feature_cols,
                split_type=sp,
                seeds=seeds,
                cfg=cfg,
                device=device,
                save_checkpoints_to=ckpt_dir if sp == ckpt_split else None,
                dataset_name=Path(args.metadata).name,
                run_id=run_id,
                split_dir=split_dir_path,
            )
            all_metrics.extend(res["metrics"])  # type: ignore[arg-type]
            all_roc.extend(res["rocCurves"])  # type: ignore[arg-type]
            all_cal.extend(res["calibrationCurves"])  # type: ignore[arg-type]
            all_cm.extend(res["confusionMatrices"])  # type: ignore[arg-type]
            all_logs[sp] = {"audit": res["audit"], "trainingHistories": res["trainingHistories"]}
        except ValueError as exc:
            if split_dir_path is not None:
                raise
            skipped_splits[sp] = str(exc)
            print(f"SKIP split={sp}: {exc}")

    if not all_metrics:
        raise RuntimeError(f"No splits completed successfully. Skipped: {skipped_splits}")

    evaluated_at = datetime.now(timezone.utc).isoformat()
    bundle = {
        "schemaVersion": "1.0",
        "datasetName": Path(args.metadata).name,
        "evaluatedAt": evaluated_at,
        "backendRunId": run_id,
        "metrics": all_metrics,
        "rocCurves": all_roc,
        "calibrationCurves": all_cal,
        "confusionMatrices": all_cm,
        "notes": (
            f"Real evaluation across splits={split_list}, seeds={seeds}, "
            f"graph={cfg.get('graphMode', 'merged')}, calibration={cfg.get('calibrationMethod', 'temperature_scaling')}."
            + (f" Skipped: {skipped_splits}" if skipped_splits else "")
        ),
    }

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "evaluation_bundle.json"
    out_file.write_text(json.dumps(bundle, indent=2), encoding="utf-8")
    (out_dir / "training_log.json").write_text(
        json.dumps({"runId": run_id, "evaluatedAt": evaluated_at, "skippedSplits": skipped_splits, "splits": all_logs}, indent=2),
        encoding="utf-8",
    )

    runs_root = Path(os.getenv("RUNS_DIR", "runs"))
    runs_root.mkdir(parents=True, exist_ok=True)
    (runs_root / "latest_evaluation.json").write_text(json.dumps(bundle, indent=2), encoding="utf-8")
    print(f"\nSaved checkpoints ({ckpt_split}) to {ckpt_dir.resolve()} and evaluation bundle to {out_file.resolve()}")


if __name__ == "__main__":
    main()
