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


def test_amrfinder_v4_element_symbol_alignment():
    """Blocker #1: AMRFinderPlus v4 Element symbol keys match Track A vocab 1:1."""
    import json
    from pathlib import Path

    from app.genomics import normalize_element_symbol

    tsv_v4 = (
        "Protein identifier\tContig id\tStart\tStop\tStrand\tElement symbol\tElement name\tScope\tElement Type\tSubtype\tClass\tSubclass\tMethod\t% Coverage of reference\t% Identity to reference\n"
        "NA\tc1\t10\t500\t+\tgyrA_S91F\tDNA gyrase subunit A S91F\tcore\tAMR\tPOINT\tQUINOLONE\tCIPROFLOXACIN\tPOINTN\t100.0\t99.5\n"
        "NA\tc2\t20\t600\t+\tpenA_A501V\tPBP2 A501V\tcore\tAMR\tPOINT\tBETA-LACTAM\tCEPHALOSPORIN\tPOINTN\t100.0\t99.1\n"
        "NA\tc3\t30\t700\t+\term(B)\t23S rRNA methyltransferase Erm(B)\tcore\tAMR\tAMR\tMACROLIDE\tERYTHROMYCIN\tALLELE\t100.0\t100.0\n"
        "NA\tc4\t40\t800\t+\ttet(M)\ttetracycline resistance ribosomal protection protein Tet(M)\tcore\tAMR\tAMR\tTETRACYCLINE\tTETRACYCLINE\tALLELE\t100.0\t99.8\n"
        "NA\tc5\t50\t900\t+\tfolP_R228S\tdihydropteroate synthase R228S\tcore\tAMR\tPOINT\tSULFONAMIDE\tSULFONAMIDE\tPOINTN\t100.0\t99.0\n"
        "NA\tc6\t60\t950\t+\tpbp2\tpenicillin-binding protein 2\tcore\tAMR\tAMR\tBETA-LACTAM\tCEPHALOSPORIN\tEXACT\t100.0\t100.0\n"
        "NA\tc7\t70\t990\t+\tblaTEM-1\tbroad-spectrum class A beta-lactamase TEM-1\tcore\tAMR\tAMR\tBETA-LACTAM\tBETA-LACTAM\tEXACT\t100.0\t100.0\n"
    )
    vocab = ["gyrA_S91F", "penA_A501V", "erm(B)", "tet(M)", "folP_R228S", "pbp2", "blaTEM-1", "23S_A2059G"]
    dets = parse_amrfinder_tsv(tsv_v4, allowed_vocab=set(vocab))
    assert {d.featureKey for d in dets} == set(vocab) - {"23S_A2059G"}
    assert "ceftriaxone" in map_gene_to_antibiotics("pbp2")
    vec, oov = determinants_to_feature_vector(dets, vocab)
    assert oov == []
    assert vec["23S_A2059G"] == 0.0
    assert all(vec[k] == 1.0 for k in vocab if k != "23S_A2059G")

    # If the real Track A schema preview exists alongside the repo, verify all 70 features align 1:1.
    schema_preview = Path(__file__).resolve().parents[2] / "real_data" / "processed" / "amrgen_amrfp" / "feature_schema_preview.json"
    if schema_preview.exists():
        raw_schema = json.loads(schema_preview.read_text(encoding="utf-8"))
        feats = list(raw_schema.get("featureNames", raw_schema.get("features", [])))
        assert len(feats) == 70
        rows = [
            "Element symbol\tElement name\tSubclass\tMethod",
            *[f"{f}\tdesc {f}\t\tPOINTN" for f in feats],
        ]
        all_dets = parse_amrfinder_tsv("\n".join(rows), allowed_vocab=set(feats))
        all_vec, all_oov = determinants_to_feature_vector(all_dets, feats)
        assert all_oov == []
        assert sum(all_vec.values()) == float(len(feats))
        assert all(normalize_element_symbol(f) == f for f in feats)


def test_load_split_from_manifests_strict_no_leakage(tmp_path):
    """Blocker #2: --split-dir loads exact verified manifests and fails loudly on leakage/missing IDs."""
    from app.train import load_split_from_manifests

    df = pd.DataFrame(
        [
            {"isolate_id": "A1", "year": 2016, "lineage_group": "L1", "sequence_hash": "h1", "ceftriaxone_ast": "S", "azithromycin_ast": "S", "ciprofloxacin_ast": "S"},
            {"isolate_id": "A2", "year": 2017, "lineage_group": "L1", "sequence_hash": "h2", "ceftriaxone_ast": "R", "azithromycin_ast": "S", "ciprofloxacin_ast": "R"},
            {"isolate_id": "A3", "year": 2018, "lineage_group": "L2", "sequence_hash": "h3", "ceftriaxone_ast": "S", "azithromycin_ast": "R", "ciprofloxacin_ast": "R"},
            {"isolate_id": "A4", "year": 2019, "lineage_group": "L3", "sequence_hash": "h4", "ceftriaxone_ast": "R", "azithromycin_ast": "R", "ciprofloxacin_ast": "S"},
        ]
    )
    split_dir = tmp_path / "splits"
    lin_dir = split_dir / "lineage_held_out"
    lin_dir.mkdir(parents=True)
    (lin_dir / "train_ids.txt").write_text("A1\nA2\n", encoding="utf-8")
    (lin_dir / "val_ids.txt").write_text("A3\n", encoding="utf-8")
    (lin_dir / "test_ids.txt").write_text("A4\n", encoding="utf-8")

    tr, va, te, audit = load_split_from_manifests(df, split_dir, "lineage_held_out")
    assert list(tr["isolate_id"]) == ["A1", "A2"]
    assert list(va["isolate_id"]) == ["A3"]
    assert list(te["isolate_id"]) == ["A4"]
    assert audit["splitSource"] == "external_manifest"
    assert audit["leakagePass"] is True

    # Overlapping ID must raise ValueError rather than silently regenerating.
    (lin_dir / "test_ids.txt").write_text("A2\nA4\n", encoding="utf-8")
    with pytest.raises(ValueError, match="overlapping"):
        load_split_from_manifests(df, split_dir, "lineage_held_out")

    # Missing ID must raise ValueError.
    (lin_dir / "test_ids.txt").write_text("MISSING_ID\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing from features/metadata"):
        load_split_from_manifests(df, split_dir, "lineage_held_out")

    # Lineage overlap must raise ValueError on lineage_held_out.
    (lin_dir / "train_ids.txt").write_text("A1\nA3\n", encoding="utf-8")
    (lin_dir / "val_ids.txt").write_text("A4\n", encoding="utf-8")
    (lin_dir / "test_ids.txt").write_text("A2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Leakage audit FAILED"):
        load_split_from_manifests(df, split_dir, "lineage_held_out")

    # Temporal order violation must raise ValueError on temporal split.
    temp_dir = split_dir / "temporal"
    temp_dir.mkdir(parents=True)
    (temp_dir / "train_ids.txt").write_text("A1\nA3\n", encoding="utf-8")
    (temp_dir / "val_ids.txt").write_text("A2\n", encoding="utf-8")
    (temp_dir / "test_ids.txt").write_text("A4\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Leakage audit FAILED"):
        load_split_from_manifests(df, split_dir, "temporal")


def test_gnn_node_identity_and_ermb_graph_edges():
    """Blocker #3: Node-identity embeddings + erm(B)/pbp2/blaTEM stems without fake unrelated edges."""
    import torch

    from app.graph_builder import _gene_stem
    from app.models import GNNOnlyClassifier

    assert _gene_stem("erm(B)") == "ermb"
    assert _gene_stem("pbp2") == "pena"
    assert _gene_stem("blaTEM-1") == "blatem"

    feats = ["erm(B)", "23S_A2059G", "pbp2", "penA_A501V", "blaTEM-1", "blaI", "rpoB_H553N", "qacC"]
    x = np.zeros((3, len(feats)), dtype=np.float32)
    g = build_graph_structure(feats, x, mode="curated")
    pairs = {tuple(sorted((e["source"], e["target"]))) for e in g["edges"]}
    assert tuple(sorted(("erm(B)", "23S_A2059G"))) in pairs
    assert tuple(sorted(("pbp2", "penA_A501V"))) in pairs
    assert tuple(sorted(("blaTEM-1", "penA_A501V"))) in pairs
    assert tuple(sorted(("blaTEM-1", "blaI"))) in pairs
    # Unrelated loci must stay isolated in curated mode.
    assert not any("rpoB_H553N" in p or "qacC" in p for p in pairs)

    gnn = GNNOnlyClassifier(num_features=4, gnn_hidden=16, gnn_layers=1, gnn_arch="GCN", dropout=0.0)
    assert gnn.encoder.node_id_embed is not None
    assert tuple(gnn.encoder.node_id_embed.weight.shape) == (4, 16)
    e0 = gnn.encoder.node_id_embed.weight[0]
    e1 = gnn.encoder.node_id_embed.weight[1]
    assert not torch.allclose(e0, e1)


def test_torch_checkpoint_roundtrip_and_weights_only(tmp_path):
    """Blocker #4: Checkpoints round-trip safely through _safe_torch_load and _load_torch_artifact."""
    import torch

    from app.infer_runtime import CheckpointManager
    from app.models import GNNOnlyClassifier, HybridTransformerGNN, TransformerOnlyClassifier

    ckpt_dir = tmp_path / "ckpts"
    ckpt_dir.mkdir()
    cfg = {
        "transformerDim": 16,
        "transformerHeads": 2,
        "transformerLayers": 1,
        "gnnHiddenDim": 16,
        "gnnLayers": 1,
        "gnnArch": "GCN",
        "fusionMethod": "concat_mlp",
        "dropout": 0.0,
    }
    models = {
        "transformer": TransformerOnlyClassifier(num_features=4, d_model=16, transformer_heads=2, transformer_layers=1, dropout=0.0),
        "gnn": GNNOnlyClassifier(num_features=4, gnn_hidden=16, gnn_layers=1, gnn_arch="GCN", dropout=0.0),
        "hybrid": HybridTransformerGNN(
            num_features=4, d_model=16, transformer_heads=2, transformer_layers=1,
            gnn_hidden=16, gnn_layers=1, gnn_arch="GCN", fusion_method="concat_mlp", dropout=0.0,
        ),
    }
    mgr = CheckpointManager(checkpoint_dir=ckpt_dir)
    for mid, model in models.items():
        p = ckpt_dir / f"{mid}.pt"
        torch.save(
            {
                "state_dict": model.state_dict(),
                "config": cfg,
                "num_features": 4,
                "trained_drugs": ["ciprofloxacin", "azithromycin"],
            },
            p,
        )
        loaded, trained_drugs = mgr._load_torch_artifact(p, mid, num_features=4, cfg=cfg)  # type: ignore[arg-type]
        assert trained_drugs == ["ciprofloxacin", "azithromycin"]
        assert loaded is not None


def test_class_weighting_and_untrained_head_suppression(tmp_path):
    """Blocker #5: Configurable maxPosWeight (>10) and untrained heads return NOT TRAINED / NOT AVAILABLE."""
    import json

    import torch

    from app.genomics import GenomicDeterminant
    from app.infer_runtime import CheckpointManager
    from app.models import GNNOnlyClassifier
    from app.train import compute_pos_weights, get_trainable_drugs

    # Imbalanced ceftriaxone ~25.5:1 must not be capped at 10 when max_pos_weight=30.
    y_rows = [[1, 0, 1]] * 2 + [[0, 0, 0]] * 51  # CRO=2R/51S (25.5:1), AZM single-class, CIP=2R/51S
    y_arr = np.array(y_rows, dtype=np.int64)
    pw = compute_pos_weights(y_arr, enabled=True, max_pos_weight=30.0)
    assert float(pw[0]) == pytest.approx(25.5)
    assert get_trainable_drugs(y_arr) == ["ceftriaxone", "ciprofloxacin"]

    ckpt_dir = tmp_path / "ckpts_head"
    ckpt_dir.mkdir()
    feats = ["gyrA_S91F", "parC_S87R", "penA_A501V", "23S_A2059G"]
    cfg = {"gnnHiddenDim": 16, "gnnLayers": 1, "gnnArch": "GCN", "dropout": 0.0}
    gnn = GNNOnlyClassifier(num_features=len(feats), gnn_hidden=16, gnn_layers=1, gnn_arch="GCN", dropout=0.0)
    torch.save(
        {
            "state_dict": gnn.state_dict(),
            "config": cfg,
            "num_features": len(feats),
            "trained_drugs": ["ciprofloxacin", "ceftriaxone"],
        },
        ckpt_dir / "gnn_only.pt",
    )
    (ckpt_dir / "feature_schema.json").write_text(
        json.dumps(
            {
                "runId": "test-run",
                "featureNames": feats,
                "config": cfg,
                "trainedDrugsByModel": {"gnn": ["ciprofloxacin", "ceftriaxone"]},
            }
        ),
        encoding="utf-8",
    )
    mgr = CheckpointManager(checkpoint_dir=ckpt_dir)
    resp = mgr.predict(
        file_name="sample.fasta",
        isolate_hash="abc123",
        determinants=[GenomicDeterminant(gene="gyrA_S91F", variant="S91F", antibiotics=["ciprofloxacin"], method="POINTN", featureKey="gyrA_S91F")],
        amrfinder_executed=True,
    )
    azm = next(p for p in resp.predictions if p.antibiotic == "azithromycin")
    gnn_azm = next(m for m in azm.modelComparison if m.modelId == "gnn")
    assert gnn_azm.status == "not_trained"
    assert gnn_azm.call == "Pending"
    assert gnn_azm.calibratedProbability is None
    assert "NOT TRAINED / NOT AVAILABLE" in gnn_azm.note
    cip = next(p for p in resp.predictions if p.antibiotic == "ciprofloxacin")
    gnn_cip = next(m for m in cip.modelComparison if m.modelId == "gnn")
    assert gnn_cip.status == "ml_predicted"
    assert gnn_cip.calibratedProbability is not None

