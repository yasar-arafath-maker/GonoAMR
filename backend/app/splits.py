"""Leakage-free Random, Lineage-held-out (MLST/clade), and Temporal split utilities."""
from __future__ import annotations

from typing import Dict, Tuple
import numpy as np
import pandas as pd

ANTIBIOTICS = ["ceftriaxone", "azithromycin", "ciprofloxacin"]


def deduplicate_isolates(df: pd.DataFrame, hash_col: str = "sequence_hash") -> Tuple[pd.DataFrame, Dict[str, int]]:
    """Remove duplicate isolate IDs and identical sequence hashes prior to splitting."""
    initial_n = len(df)
    cleaned = df.drop_duplicates(subset=["isolate_id"], keep="first").copy()
    id_dups_removed = initial_n - len(cleaned)
    hash_dups_removed = 0

    if hash_col in cleaned.columns:
        non_empty = cleaned[hash_col].fillna("").astype(str).str.strip() != ""
        hashed = cleaned[non_empty]
        kept_hashed = hashed.drop_duplicates(subset=[hash_col], keep="first")
        hash_dups_removed = len(hashed) - len(kept_hashed)
        cleaned = pd.concat([kept_hashed, cleaned[~non_empty]], ignore_index=True)

    return cleaned.reset_index(drop=True), {
        "initialCount": initial_n,
        "idDuplicatesRemoved": id_dups_removed,
        "hashDuplicatesRemoved": hash_dups_removed,
        "uniqueCount": len(cleaned),
    }


def _overlap_count(a: pd.DataFrame, b: pd.DataFrame, col: str) -> int:
    if col not in a.columns or col not in b.columns or len(a) == 0 or len(b) == 0:
        return 0
    sa = set(a[col].dropna().astype(str).str.strip()) - {""}
    sb = set(b[col].dropna().astype(str).str.strip()) - {""}
    return len(sa & sb)


def _label_balance(df: pd.DataFrame) -> Dict[str, Dict[str, int]]:
    stats: Dict[str, Dict[str, int]] = {}
    for drug in ANTIBIOTICS:
        col = f"{drug}_ast"
        if col not in df.columns:
            stats[drug] = {"R": 0, "S": 0, "NA": len(df)}
            continue
        vals = df[col].fillna("NA").astype(str).str.upper().str.strip()
        r_count = int(vals.isin(["R", "RESISTANT", "1", "NON-SUSCEPTIBLE"]).sum())
        s_count = int(vals.isin(["S", "SUSCEPTIBLE", "0"]).sum())
        stats[drug] = {"R": r_count, "S": s_count, "NA": len(df) - r_count - s_count}
    return stats


def make_splits(
    metadata: pd.DataFrame,
    split_type: str,
    seed: int = 42,
    test_ratio: float = 0.25,
    val_ratio: float = 0.15,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Dict[str, object]]:
    df, dedup_info = deduplicate_isolates(metadata)
    if len(df) < 6:
        raise ValueError(f"Need at least 6 unique isolates after deduplication (got {len(df)}).")

    rng = np.random.default_rng(seed)
    cutoff_year = None

    if split_type == "random":
        perm = rng.permutation(len(df))
        n_test = max(1, int(round(len(df) * test_ratio)))
        n_val = max(1, int(round(len(df) * val_ratio)))
        if n_test + n_val >= len(df):
            n_val = max(1, len(df) - n_test - 1)
        test_df = df.iloc[perm[:n_test]]
        val_df = df.iloc[perm[n_test : n_test + n_val]]
        train_df = df.iloc[perm[n_test + n_val :]]
    elif split_type == "lineage_held_out":
        if "lineage_mlst" not in df.columns:
            raise ValueError("Column 'lineage_mlst' is required for lineage-held-out split.")
        lineages = np.array(sorted(df["lineage_mlst"].fillna("Unknown").astype(str).unique()))
        if len(lineages) < 3:
            raise ValueError(f"Lineage-held-out split needs >= 3 distinct lineages (found {len(lineages)}).")
        rng.shuffle(lineages)
        n_test = max(1, int(round(len(lineages) * test_ratio)))
        n_val = max(1, int(round(len(lineages) * val_ratio))) if len(lineages) >= 4 else 1
        if n_test + n_val >= len(lineages):
            n_val = max(0, len(lineages) - n_test - 1)
        test_lin = set(lineages[:n_test])
        val_lin = set(lineages[n_test : n_test + n_val])
        test_df = df[df["lineage_mlst"].fillna("Unknown").astype(str).isin(test_lin)]
        val_df = df[df["lineage_mlst"].fillna("Unknown").astype(str).isin(val_lin)]
        train_df = df[~df["lineage_mlst"].fillna("Unknown").astype(str).isin(test_lin | val_lin)]
    elif split_type == "temporal":
        if "year" not in df.columns:
            raise ValueError("Column 'year' is required for temporal split.")
        valid_years = df["year"].dropna().astype(int)
        years = np.sort(valid_years.unique())
        if len(years) < 2:
            raise ValueError(f"Temporal split requires >= 2 distinct collection years (found {len(years)}).")
        cutoff_idx = max(0, min(len(years) - 2, int(round(len(years) * (1 - test_ratio))) - 1))
        cutoff_year = int(years[cutoff_idx])
        test_df = df[df["year"].astype("Int64") > cutoff_year]
        val_df = df[df["year"].astype("Int64") == cutoff_year]
        train_df = df[df["year"].astype("Int64") < cutoff_year]
        if len(train_df) == 0:
            # Promote validation year into train/val split when dataset spans only 2 years
            train_df = val_df
            val_df = df.iloc[0:0]
    else:
        raise ValueError(f"Unsupported split_type: {split_type}")

    if len(train_df) == 0 or len(test_df) == 0:
        raise ValueError(
            f"Split '{split_type}' produced an empty partition (train={len(train_df)}, val={len(val_df)}, test={len(test_df)})."
        )

    lin_tr_te = _overlap_count(train_df, test_df, "lineage_mlst")
    lin_tr_va = _overlap_count(train_df, val_df, "lineage_mlst")
    lin_va_te = _overlap_count(val_df, test_df, "lineage_mlst")
    hash_tr_te = _overlap_count(train_df, test_df, "sequence_hash")
    hash_tr_va = _overlap_count(train_df, val_df, "sequence_hash")

    temporal_violations = 0
    if split_type == "temporal" and cutoff_year is not None:
        temporal_violations += int((train_df["year"].dropna().astype(int) > cutoff_year).sum())
        temporal_violations += int((test_df["year"].dropna().astype(int) <= cutoff_year).sum())

    leakage_pass = (
        hash_tr_te == 0
        and hash_tr_va == 0
        and (split_type != "lineage_held_out" or (lin_tr_te == 0 and lin_tr_va == 0 and lin_va_te == 0))
        and (split_type != "temporal" or temporal_violations == 0)
    )

    audit: Dict[str, object] = {
        "splitType": split_type,
        "seed": seed,
        "deduplication": dedup_info,
        "trainCount": len(train_df),
        "valCount": len(val_df),
        "testCount": len(test_df),
        "temporalCutoffYear": cutoff_year,
        "lineageOverlapTrainTest": lin_tr_te,
        "lineageOverlapTrainVal": lin_tr_va,
        "lineageOverlapValTest": lin_va_te,
        "duplicateHashOverlapTrainTest": hash_tr_te,
        "duplicateHashOverlapTrainVal": hash_tr_va,
        "temporalViolations": temporal_violations,
        "leakagePass": leakage_pass,
        "labelBalance": {
            "train": _label_balance(train_df),
            "val": _label_balance(val_df),
            "test": _label_balance(test_df),
        },
    }
    return train_df.reset_index(drop=True), val_df.reset_index(drop=True), test_df.reset_index(drop=True), audit
