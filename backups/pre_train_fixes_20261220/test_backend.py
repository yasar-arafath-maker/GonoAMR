"""Backend unit & API contract tests.

Run on Windows/Linux after installing requirements.txt:
  cd backend
  pytest -v
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.calibration import (
    apply_calibration,
    apply_uncertainty_policy,
    expected_calibration_error,
    fit_temperature_scalar_numpy,
)
from app.genomics import (
    compute_n50_l50,
    determinants_to_feature_vector,
    map_gene_to_antibiotics,
    parse_amrfinder_tsv,
    validate_fasta_bytes,
)
from app.graph_builder import build_graph_structure
from app.main import app
from app.splits import make_splits


def test_n50_l50():
    n50, l50 = compute_n50_l50([100, 300, 200, 400])
    assert n50 == 300
    assert l50 == 2


def test_keyword_mapping_case_insensitive():
    assert "ciprofloxacin" in map_gene_to_antibiotics("norM")
    assert "ciprofloxacin" in map_gene_to_antibiotics("gyrA_S91F")
    assert "ceftriaxone" in map_gene_to_antibiotics("penA")
    assert "azithromycin" in map_gene_to_antibiotics("23S_rRNA")


def test_validate_fasta_separates_iupac_and_invalid():
    fasta = b">c1\nACGTNNRYACGT1234ZZZZ"
    res = validate_fasta_bytes("sample.fasta", fasta)
    assert res.contigCount == 1
    assert res.invalidCharCount == 8
    assert res.ambiguousPercent > 0


def test_parse_amrfinder_tsv_and_encode():
    tsv = (
        "Protein identifier\tContig id\tStart\tStop\tStrand\tGene symbol\tSequence name\tScope\tElement type\tElement subtype\tClass\tSubclass\tMethod\t% Coverage of reference sequence\t% Identity to reference sequence\n"
        "NA\tcontig1\t10\t500\t+\tgyrA\tgyrA_S91F\tplus\tAMR\tPOINT\tQUINOLONE\tCIPROFLOXACIN\tPOINTX\t100.0\t99.5\n"
        "NA\tcontig2\t20\t600\t+\tpenA\tpenA_mosaic\tplus\tAMR\tALLELE\tBETA-LACTAM\tCEPHALOSPORIN\tALLELEX\t98.0\t96.0\n"
    )
    dets = parse_amrfinder_tsv(tsv)
    assert len(dets) == 2
    vec, oov = determinants_to_feature_vector(dets, ["gyrA:gyrA_S91F", "mtrR:del"])
    assert vec["gyrA:gyrA_S91F"] == 1.0
    assert vec["mtrR:del"] == 0.0
    assert "penA:penA_mosaic" in oov


def test_splits_prevent_lineage_and_hash_leakage():
    rows = []
    for i in range(12):
        rows.append(
            {
                "isolate_id": f"ISO_{i}",
                "year": 2018 + (i % 6),
                "lineage_mlst": f"ST-{i % 6}",
                "sequence_hash": f"h_{i if i != 11 else 0}",
                "ceftriaxone_ast": "R" if i % 3 == 0 else "S",
                "azithromycin_ast": "R" if i % 4 == 0 else "S",
                "ciprofloxacin_ast": "R" if i % 2 == 0 else "S",
            }
        )
    df = pd.DataFrame(rows)
    _tr, _va, _te, audit = make_splits(df, "lineage_held_out", seed=42)
    assert audit["lineageOverlapTrainTest"] == 0
    assert audit["duplicateHashOverlapTrainTest"] == 0
    assert audit["leakagePass"] is True


def test_calibration_and_abstention():
    y = np.array([0, 0, 0, 1, 1, 1, 0, 1])
    logits = np.array([-3.0, -2.0, -0.5, 0.4, 2.0, 3.0, -1.0, 1.5])
    temp = fit_temperature_scalar_numpy(logits, y)
    assert temp > 0
    probs = apply_calibration(np.array([0.85, 0.55]), {"method": "temperature_scaling", "temperature": temp})
    assert len(probs) == 2
    assert 0.0 <= expected_calibration_error(y, np.array([0.1, 0.2, 0.4, 0.6, 0.8, 0.9, 0.3, 0.7])) <= 1.0

    call_hi, low_hi, _ = apply_uncertainty_policy(0.9, abstain_threshold=0.65)
    assert call_hi == "Resistant" and low_hi is False
    call_mid, low_mid, reason = apply_uncertainty_policy(0.55, abstain_threshold=0.65)
    assert call_mid == "Abstained" and low_mid is True and reason is not None


def test_graph_builder_curated_edges():
    feats = ["penA:mosaic", "mtrR:del", "gyrA:S91F", "parC:S87R"]
    x = np.array([[1, 1, 0, 0], [0, 0, 1, 1], [1, 1, 1, 1]], dtype=np.float32)
    g = build_graph_structure(feats, x, mode="curated")
    pairs = {(e["source"], e["target"]) for e in g["edges"]}
    assert ("penA:mosaic", "mtrR:del") in pairs or ("mtrR:del", "penA:mosaic") in pairs
    assert ("gyrA:S91F", "parC:S87R") in pairs or ("parC:S87R", "gyrA:S91F") in pairs


def test_fastapi_endpoints_honest_without_checkpoints():
    client = TestClient(app)
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "trainedModels" in body

    val = client.post(
        "/validate-text",
        json={"fileName": "test.fasta", "content": ">c1\nACGTACGTGCGC"},
    )
    assert val.status_code == 200
    assert val.json()["totalLengthBp"] == 12

    # Must refuse to fabricate predictions if checkpoints aren't trained
    if not any(body["trainedModels"].values()):
        inf = client.post(
            "/infer-text",
            json={"fileName": "test.fasta", "content": ">c1\nACGTACGTGCGC", "abstainThreshold": 0.65},
        )
        assert inf.status_code == 503
    assert body.get("service") == "gonoamr-hybrid-backend"


def test_mic_to_ast_derivation_eucast():
    from app.dataset_prep import mic_to_ast_label

    assert mic_to_ast_label("0.25", "ceftriaxone") == "R"
    assert mic_to_ast_label("<=0.016", "ceftriaxone") == "S"
    assert mic_to_ast_label(">0.032", "ceftriaxone") == "NA"
    assert mic_to_ast_label("2", "azithromycin") == "R"
    assert mic_to_ast_label("0.5", "azithromycin") == "S"
    assert mic_to_ast_label("0.06", "ciprofloxacin") == "S"
    assert mic_to_ast_label("0.125", "ciprofloxacin") == "R"


def test_isotonic_calibration_roundtrip():
    from app.calibration import fit_posthoc_calibrator

    probs = np.array([0.05, 0.1, 0.2, 0.4, 0.6, 0.75, 0.85, 0.95])
    targets = np.array([0, 0, 0, 0, 1, 1, 1, 1])
    _, params = fit_posthoc_calibrator(probs, targets, method="isotonic")
    assert params["method"] == "isotonic"
    assert len(params["xThresholds"]) >= 2
    out = apply_calibration(np.array([0.02, 0.5, 0.98]), params)
    assert out[0] <= out[1] <= out[2]


def test_evaluate_binary_includes_pr_auc():
    from app.train import evaluate_binary

    y = np.array([0, 0, 1, 1, 0, 1])
    probs = np.array([0.1, 0.25, 0.85, 0.9, 0.4, 0.7])
    res = evaluate_binary(y, probs)
    assert res["rocAuc"] is not None
    assert res["prAuc"] is not None
    assert 0.0 <= float(res["prAuc"]) <= 1.0

    # Single-class test slice should safely emit None instead of crashing
    single = evaluate_binary(np.array([1, 1, 1]), np.array([0.7, 0.8, 0.9]))
    assert single["rocAuc"] is None
    assert single["prAuc"] is None


def test_amrfinder_db_args_and_logs_endpoint(tmp_path):
    from app.genomics import build_amrfinder_db_args

    missing = tmp_path / "does_not_exist"
    assert build_amrfinder_db_args(str(missing)) == []

    # Empty bind-mount directory before amrfinder_update must return []
    empty_db = tmp_path / "amrfinder_empty"
    empty_db.mkdir()
    assert build_amrfinder_db_args(str(empty_db)) == []

    # Populated flat DB directory
    populated_db = tmp_path / "amrfinder_db"
    populated_db.mkdir()
    (populated_db / "version.txt").write_text("2026-01-01.1", encoding="utf-8")
    assert build_amrfinder_db_args(str(populated_db)) == ["--database", str(populated_db)]

    # Standard amrfinder_update layout with latest/ pointer subdirectory
    latest_dir = populated_db / "latest"
    latest_dir.mkdir()
    assert build_amrfinder_db_args(str(populated_db)) == ["--database", str(latest_dir)]

    client = TestClient(app)
    r = client.get("/logs?lines=20")
    assert r.status_code == 200
    body = r.json()
    assert "lines" in body and isinstance(body["lines"], list)
