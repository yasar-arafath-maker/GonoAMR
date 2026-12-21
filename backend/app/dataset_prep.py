"""Real dataset preparation CLI converting AMRFinderPlus TSVs + lab AST metadata into aligned CSVs and splits.

Supports:
- Real laboratory R/S columns (`ceftriaxone_ast`, `azithromycin_ast`, `ciprofloxacin_ast`)
- Optional EUCAST breakpoint conversion from raw numeric MIC columns (`*_mic`) via `--derive-ast-from-mic`
- Automatic SHA-256 sequence hashing from `--fasta-dir` when `sequence_hash` is missing
- Deduplication by isolate_id and sequence_hash
- Automatic export of `random`, `lineage_held_out`, and `temporal` train/val/test CSVs + leakage audit

Usage:
  python -m app.dataset_prep \
    --amr-dir data/amrfinder_tsvs \
    --metadata-in data/raw_metadata.csv \
    --fasta-dir data/genomes \
    --derive-ast-from-mic \
    --export-splits \
    --out-dir data/prepared
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import pandas as pd

from .genomics import normalize_feature_key, parse_amrfinder_tsv
from .splits import ANTIBIOTICS, deduplicate_isolates, make_splits

# EUCAST clinical breakpoints / ECOFF matching the GonoAMR Hybrid UI (mg/L)
# CRO R > 0.125 mg/L | AZM ECOFF > 1.0 mg/L | CIP R > 0.06 mg/L
EUCAST_MIC_CUTOFF_R: Dict[str, float] = {
    "ceftriaxone": 0.125,
    "azithromycin": 1.0,
    "ciprofloxacin": 0.06,
}

FASTA_EXTENSIONS = (".fasta", ".fa", ".fna", ".fas")


def parse_mic_value(raw: object) -> Optional[Tuple[str, float]]:
    """Parse a lab MIC entry like '0.032', '<=0.016', '>256' into (operator, float_value)."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    text = str(raw).strip().replace(",", ".")
    if not text or text.upper() in ("NA", "N/A", "ND", "UNKNOWN", "-"):
        return None
    match = re.match(r"^(<=|>=|<|>|=)?\s*([0-9]*\.?[0-9]+)$", text)
    if not match:
        return None
    op = match.group(1) or "="
    return op, float(match.group(2))


def mic_to_ast_label(raw: object, drug: str, cutoffs: Dict[str, float] = EUCAST_MIC_CUTOFF_R) -> str:
    """Convert numeric laboratory MIC (mg/L) to 'R' / 'S' / 'NA' strictly using drug cutoff."""
    parsed = parse_mic_value(raw)
    if parsed is None:
        return "NA"
    op, val = parsed
    cutoff = cutoffs[drug]
    if op == ">":
        return "R" if val >= cutoff else "NA"
    if op == ">=":
        return "R" if val > cutoff else "NA"
    if op in ("<=", "<"):
        return "S" if val <= cutoff else "NA"
    return "R" if val > cutoff else "S"


def apply_mic_derivation(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, int]]:
    """Fill missing/NA `*_ast` entries from numeric `*_mic` columns when present."""
    out = df.copy()
    derived_counts: Dict[str, int] = {}
    for drug in ANTIBIOTICS:
        ast_col = f"{drug}_ast"
        mic_col = f"{drug}_mic"
        if ast_col not in out.columns:
            out[ast_col] = "NA"
        if mic_col not in out.columns:
            derived_counts[drug] = 0
            continue

        count = 0
        new_vals: List[str] = []
        for cur_ast, cur_mic in zip(out[ast_col], out[mic_col]):
            cur_str = "" if pd.isna(cur_ast) else str(cur_ast).strip().upper()
            if cur_str in ("R", "RESISTANT", "1", "NON-SUSCEPTIBLE"):
                new_vals.append("R")
            elif cur_str in ("S", "SUSCEPTIBLE", "0"):
                new_vals.append("S")
            else:
                inferred = mic_to_ast_label(cur_mic, drug)
                if inferred in ("R", "S"):
                    count += 1
                new_vals.append(inferred)
        out[ast_col] = new_vals
        derived_counts[drug] = count
    return out, derived_counts


def populate_sequence_hashes(df: pd.DataFrame, fasta_dir: Path) -> Tuple[pd.DataFrame, int]:
    """Compute SHA-256 hashes from matching FASTA files when sequence_hash is missing."""
    out = df.copy()
    if "sequence_hash" not in out.columns:
        out["sequence_hash"] = ""

    lookup: Dict[str, Path] = {}
    for p in fasta_dir.iterdir():
        if p.is_file() and p.suffix.lower() in FASTA_EXTENSIONS:
            lookup[p.stem] = p

    hashed = 0
    hashes: List[str] = []
    for iso_id, existing in zip(out["isolate_id"].astype(str), out["sequence_hash"]):
        ex_str = "" if pd.isna(existing) else str(existing).strip()
        if ex_str:
            hashes.append(ex_str)
            continue
        fp = lookup.get(iso_id)
        if fp is not None:
            hashes.append(hashlib.sha256(fp.read_bytes()).hexdigest())
            hashed += 1
        else:
            hashes.append("")
    out["sequence_hash"] = hashes
    return out, hashed


def build_feature_matrix_from_amr_dir(amr_dir: Path) -> pd.DataFrame:
    """Scan a directory of `<isolate_id>.tsv` AMRFinderPlus outputs into a binary feature matrix."""
    tsv_files = sorted(amr_dir.glob("*.tsv"))
    if not tsv_files:
        raise FileNotFoundError(f"No AMRFinderPlus .tsv files found in {amr_dir}")

    isolate_features: Dict[str, Set[str]] = {}
    vocab: Set[str] = set()
    for tsv_path in tsv_files:
        isolate_id = tsv_path.stem
        dets = parse_amrfinder_tsv(tsv_path.read_text(encoding="utf-8", errors="replace"))
        keys = {(d.featureKey or normalize_feature_key(d.gene, d.variant)) for d in dets}
        isolate_features[isolate_id] = keys
        vocab.update(keys)

    ordered_vocab = sorted(vocab)
    rows: List[Dict[str, object]] = []
    for iso_id, present in sorted(isolate_features.items()):
        row: Dict[str, object] = {"isolate_id": iso_id}
        for feat in ordered_vocab:
            row[feat] = 1 if feat in present else 0
        rows.append(row)

    return pd.DataFrame(rows)


def validate_ast_metadata(df: pd.DataFrame) -> Dict[str, object]:
    if "isolate_id" not in df.columns:
        raise ValueError("Missing required metadata column: 'isolate_id'")

    ast_summary: Dict[str, Dict[str, int]] = {}
    for drug in ANTIBIOTICS:
        col = f"{drug}_ast"
        if col not in df.columns:
            raise ValueError(
                f"Missing laboratory AST column '{col}'. "
                "Provide laboratory-confirmed R/S labels or pass --derive-ast-from-mic with numeric *_mic columns."
            )
        vals = df[col].fillna("NA").astype(str).str.upper().str.strip()
        r_n = int(vals.isin(["R", "RESISTANT", "1", "NON-SUSCEPTIBLE"]).sum())
        s_n = int(vals.isin(["S", "SUSCEPTIBLE", "0"]).sum())
        ast_summary[drug] = {"R": r_n, "S": s_n, "NA": len(df) - r_n - s_n}

    return {
        "rowCount": len(df),
        "hasLineageMlst": "lineage_mlst" in df.columns,
        "hasYear": "year" in df.columns,
        "hasSequenceHash": "sequence_hash" in df.columns,
        "astSummary": ast_summary,
    }


def export_all_splits(
    meta_aligned: pd.DataFrame,
    feat_aligned: pd.DataFrame,
    out_dir: Path,
    seed: int = 42,
) -> Dict[str, object]:
    """Generate and persist random, lineage_held_out, and temporal train/val/test CSVs."""
    merged = meta_aligned.merge(feat_aligned, on="isolate_id", how="inner")
    split_reports: Dict[str, object] = {}
    for sp in ("random", "lineage_held_out", "temporal"):
        try:
            tr, va, te, audit = make_splits(merged, split_type=sp, seed=seed)
            sp_dir = out_dir / "splits" / sp
            sp_dir.mkdir(parents=True, exist_ok=True)
            tr.to_csv(sp_dir / "train.csv", index=False)
            va.to_csv(sp_dir / "val.csv", index=False)
            te.to_csv(sp_dir / "test.csv", index=False)
            (sp_dir / "split_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
            split_reports[sp] = {"status": "exported", "audit": audit}
        except ValueError as exc:
            split_reports[sp] = {"status": "skipped", "reason": str(exc)}
    return split_reports


def main():
    parser = argparse.ArgumentParser(description="Prepare deduplicated N. gonorrhoeae AMR training matrices.")
    parser.add_argument("--amr-dir", required=True, help="Directory containing <isolate_id>.tsv AMRFinderPlus outputs.")
    parser.add_argument("--metadata-in", required=True, help="CSV with isolate_id, year, lineage_mlst, and *_ast (or *_mic) columns.")
    parser.add_argument("--fasta-dir", default=None, help="Optional FASTA directory to compute SHA-256 sequence_hash values.")
    parser.add_argument("--derive-ast-from-mic", action="store_true", help="Derive missing *_ast R/S labels from numeric *_mic columns using EUCAST cutoffs.")
    parser.add_argument("--export-splits", action="store_true", help="Also write random, lineage_held_out, and temporal train/val/test CSVs.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for split export.")
    parser.add_argument("--out-dir", default="data/prepared", help="Output directory for features.csv and metadata.csv.")
    args = parser.parse_args()

    meta_raw = pd.read_csv(args.metadata_in)
    mic_derived: Dict[str, int] = {}
    if args.derive_ast_from_mic:
        meta_raw, mic_derived = apply_mic_derivation(meta_raw)

    hashed_from_fasta = 0
    if args.fasta_dir:
        meta_raw, hashed_from_fasta = populate_sequence_hashes(meta_raw, Path(args.fasta_dir))

    report = validate_ast_metadata(meta_raw)
    meta_dedup, dedup_info = deduplicate_isolates(meta_raw)
    feat_df = build_feature_matrix_from_amr_dir(Path(args.amr_dir))

    common_ids = sorted(set(meta_dedup["isolate_id"].astype(str)) & set(feat_df["isolate_id"].astype(str)))
    if len(common_ids) < 6:
        raise ValueError(
            f"Only {len(common_ids)} isolates matched between metadata and AMRFinderPlus TSVs (need >= 6)."
        )

    meta_aligned = meta_dedup[meta_dedup["isolate_id"].astype(str).isin(common_ids)].sort_values("isolate_id")
    feat_aligned = feat_df[feat_df["isolate_id"].astype(str).isin(common_ids)].sort_values("isolate_id")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_aligned.to_csv(out_dir / "metadata.csv", index=False)
    feat_aligned.to_csv(out_dir / "features.csv", index=False)

    feature_names = [c for c in feat_aligned.columns if c != "isolate_id"]
    (out_dir / "feature_schema_preview.json").write_text(
        json.dumps({"featureCount": len(feature_names), "featureNames": feature_names}, indent=2),
        encoding="utf-8",
    )

    split_reports = {}
    if args.export_splits:
        split_reports = export_all_splits(meta_aligned, feat_aligned, out_dir, seed=args.seed)

    summary = {
        "alignedIsolates": len(common_ids),
        "featureCount": len(feature_names),
        "sequenceHashesComputedFromFasta": hashed_from_fasta,
        "astDerivedFromMic": mic_derived,
        "eucastMicCutoffsMgL": EUCAST_MIC_CUTOFF_R if args.derive_ast_from_mic else None,
        "deduplication": dedup_info,
        "metadataReport": report,
        "splits": split_reports,
    }
    (out_dir / "prep_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
