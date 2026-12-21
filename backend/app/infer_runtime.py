"""Real checkpoint loader, calibrated 5-model inference & attribution runtime."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch

from .baselines import ANTIBIOTICS, extract_baseline_feature_importance, load_baselines
from .calibration import apply_calibration, apply_uncertainty_policy
from .genomics import determinants_to_feature_vector
from .graph_builder import load_graph_artifact
from .models import GNNOnlyClassifier, HybridTransformerGNN, TransformerOnlyClassifier
from .schemas import (
    AntibioticPrediction,
    EdgeAttribution,
    GenomicDeterminant,
    InferenceResponse,
    ModelId,
    ModelInfoResponse,
    ModelPrediction,
)

MODEL_DISPLAY: Dict[ModelId, str] = {
    "rf": "Random Forest",
    "xgboost": "XGBoost",
    "transformer": "Transformer",
    "gnn": "GNN (PyG)",
    "hybrid": "Hybrid Fusion",
}


class CheckpointManager:
    """Loads persisted ML artifacts safely without fabricating missing models."""

    def __init__(self, checkpoint_dir: Path = Path("checkpoints")):
        self.checkpoint_dir = checkpoint_dir

    def status_map(self) -> Dict[ModelId, bool]:
        return {
            "rf": (self.checkpoint_dir / "rf_baselines.joblib").exists(),
            "xgboost": (self.checkpoint_dir / "xgb_baselines.joblib").exists(),
            "transformer": (self.checkpoint_dir / "transformer_only.pt").exists(),
            "gnn": (self.checkpoint_dir / "gnn_only.pt").exists(),
            "hybrid": (self.checkpoint_dir / "hybrid_transformer_gnn.pt").exists(),
        }

    def has_schema(self) -> bool:
        return (self.checkpoint_dir / "feature_schema.json").exists()

    def read_schema(self) -> Optional[Dict[str, object]]:
        p = self.checkpoint_dir / "feature_schema.json"
        if not p.exists():
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    def read_calibration(self) -> Dict[str, Dict[str, Dict[str, object]]]:
        p = self.checkpoint_dir / "calibration.json"
        if not p.exists():
            return {}
        return json.loads(p.read_text(encoding="utf-8"))

    def get_model_info(self) -> ModelInfoResponse:
        schema = self.read_schema()
        trained = self.status_map()
        feats = list(schema.get("featureNames", [])) if schema else []
        return ModelInfoResponse(
            checkpointDir=str(self.checkpoint_dir.resolve()),
            loaded=bool(schema and any(trained.values())),
            runId=str(schema.get("runId")) if schema and schema.get("runId") else None,
            trainedAt=str(schema.get("trainedAt")) if schema and schema.get("trainedAt") else None,
            datasetName=str(schema.get("datasetName")) if schema and schema.get("datasetName") else None,
            splitType=str(schema.get("splitType")) if schema and schema.get("splitType") else None,
            graphMode=str(schema.get("graphMode")) if schema and schema.get("graphMode") else None,
            featureCount=len(feats),
            featureNamesPreview=feats[:30],
            calibrationMethod=str(schema.get("calibrationMethod")) if schema and schema.get("calibrationMethod") else None,
            trainedModels=trained,
            notes="Ready for live calibrated inference." if (schema and any(trained.values())) else "Run `python -m app.train` to generate checkpoints.",
        )

    @staticmethod
    def _safe_torch_load(path: Path) -> Dict[str, object]:
        """Load PyTorch checkpoints safely across PyTorch 2.4/2.5 and 2.6+ (weights_only default change)."""
        try:
            return torch.load(path, map_location="cpu", weights_only=True)
        except TypeError:
            return torch.load(path, map_location="cpu")
        except Exception:
            # Trusted locally trained GonoAMR checkpoint containing Python config/trained_drugs dicts.
            return torch.load(path, map_location="cpu", weights_only=False)

    def _load_torch_artifact(self, path: Path, model_id: ModelId, num_features: int, cfg: Dict[str, object]):
        ckpt = self._safe_torch_load(path)
        model_cfg = dict(ckpt.get("config", cfg))  # type: ignore[arg-type]
        state_dict = ckpt["state_dict"]  # type: ignore[index]
        trained_drugs_raw = ckpt.get("trained_drugs")
        trained_drugs = list(trained_drugs_raw) if isinstance(trained_drugs_raw, list) else None
        ckpt_n_feat = int(ckpt.get("num_features", num_features))  # type: ignore[arg-type]

        if model_id == "transformer":
            model = TransformerOnlyClassifier(
                num_features=ckpt_n_feat,
                d_model=int(model_cfg.get("transformerDim", 128)),
                transformer_heads=int(model_cfg.get("transformerHeads", 4)),
                transformer_layers=int(model_cfg.get("transformerLayers", 3)),
                dropout=float(model_cfg.get("dropout", 0.2)),
            )
        elif model_id == "gnn":
            has_node_emb = any("node_id_embed" in k for k in state_dict.keys())
            model = GNNOnlyClassifier(
                num_features=ckpt_n_feat if has_node_emb else None,
                gnn_hidden=int(model_cfg.get("gnnHiddenDim", 128)),
                gnn_layers=int(model_cfg.get("gnnLayers", 2)),
                gnn_arch=str(model_cfg.get("gnnArch", "GAT")),
                dropout=float(model_cfg.get("dropout", 0.2)),
            )
        else:
            model = HybridTransformerGNN(
                num_features=ckpt_n_feat,
                d_model=int(model_cfg.get("transformerDim", 128)),
                transformer_heads=int(model_cfg.get("transformerHeads", 4)),
                transformer_layers=int(model_cfg.get("transformerLayers", 3)),
                gnn_hidden=int(model_cfg.get("gnnHiddenDim", 128)),
                gnn_layers=int(model_cfg.get("gnnLayers", 2)),
                gnn_arch=str(model_cfg.get("gnnArch", "GAT")),
                fusion_method=str(model_cfg.get("fusionMethod", "gated_cross_attention")),
                dropout=float(model_cfg.get("dropout", 0.2)),
            )
        model.load_state_dict(state_dict)
        model.eval()
        return model, trained_drugs

    def predict(
        self,
        file_name: str,
        isolate_hash: str,
        determinants: List[GenomicDeterminant],
        amrfinder_executed: bool,
        abstain_threshold: float = 0.65,
    ) -> InferenceResponse:
        schema = self.read_schema()
        trained = self.status_map()
        if not schema or not any(trained.values()):
            raise RuntimeError("No trained checkpoints + feature_schema.json found in ./checkpoints.")

        feature_names: List[str] = list(schema.get("featureNames", []))
        cfg: Dict[str, object] = dict(schema.get("config", {}))
        cal_params = self.read_calibration()
        vec_dict, oov = determinants_to_feature_vector(determinants, feature_names)
        x_np = np.array([[vec_dict[f] for f in feature_names]], dtype=np.float32)
        x_t = torch.tensor(x_np, dtype=torch.float32)

        graph_path = self.checkpoint_dir / "graph_artifact.json"
        graph_data = load_graph_artifact(graph_path) if graph_path.exists() else None
        edge_index = (
            torch.tensor(graph_data["edgeIndex"], dtype=torch.long)
            if graph_data is not None
            else torch.tensor([list(range(len(feature_names))), list(range(len(feature_names)))], dtype=torch.long)
        )

        # Raw probability cache per model_id -> drug -> float
        raw_scores: Dict[ModelId, Dict[str, float]] = {}
        model_errors: Dict[ModelId, str] = {}
        gene_importance: Dict[str, float] = {}
        importance_source = "not_computed"
        edge_attributions: List[EdgeAttribution] = []

        # RF & XGBoost
        baselines = load_baselines(self.checkpoint_dir)
        for mid in ("rf", "xgboost"):
            if baselines.get(mid):
                raw_scores[mid] = {}
                for drug, clf in baselines[mid].items():
                    try:
                        raw_scores[mid][drug] = float(clf.predict_proba(x_np)[0, 1])
                    except Exception as exc:
                        model_errors[mid] = str(exc)
        if baselines.get("rf"):
            gene_importance = extract_baseline_feature_importance(baselines["rf"], feature_names)
            importance_source = "rf_gini_importance"

        schema_trained_map = dict(schema.get("trainedDrugsByModel", {})) if isinstance(schema.get("trainedDrugsByModel"), dict) else {}

        def _allowed_drugs(model_id: ModelId, ckpt_drugs: Optional[List[str]]) -> set[str]:
            if ckpt_drugs is not None:
                return set(ckpt_drugs)
            from_schema = schema_trained_map.get(model_id)
            if isinstance(from_schema, list):
                return set(from_schema)
            return set(ANTIBIOTICS)

        # Transformer-only
        tf_path = self.checkpoint_dir / "transformer_only.pt"
        if tf_path.exists():
            try:
                tf_model, tf_drugs = self._load_torch_artifact(tf_path, "transformer", len(feature_names), cfg)
                allowed = _allowed_drugs("transformer", tf_drugs)
                with torch.no_grad():
                    logits, _attn = tf_model(x_t, return_attention=True)
                    probs = torch.sigmoid(logits)[0].cpu().numpy()
                raw_scores["transformer"] = {d: float(probs[i]) for i, d in enumerate(ANTIBIOTICS) if d in allowed}
            except Exception as exc:
                model_errors["transformer"] = str(exc)

        # GNN-only
        gnn_path = self.checkpoint_dir / "gnn_only.pt"
        if gnn_path.exists():
            try:
                gnn_model, gnn_drugs = self._load_torch_artifact(gnn_path, "gnn", len(feature_names), cfg)
                allowed = _allowed_drugs("gnn", gnn_drugs)
                with torch.no_grad():
                    logits = gnn_model(x_t, edge_index)
                    probs = torch.sigmoid(logits)[0].cpu().numpy()
                raw_scores["gnn"] = {d: float(probs[i]) for i, d in enumerate(ANTIBIOTICS) if d in allowed}
            except Exception as exc:
                model_errors["gnn"] = str(exc)

        # Hybrid Transformer-GNN + real attention rollout
        hyb_path = self.checkpoint_dir / "hybrid_transformer_gnn.pt"
        if hyb_path.exists():
            try:
                hyb_model, hyb_drugs = self._load_torch_artifact(hyb_path, "hybrid", len(feature_names), cfg)
                allowed = _allowed_drugs("hybrid", hyb_drugs)
                with torch.no_grad():
                    logits, attn = hyb_model(x_t, edge_index, return_attention=True)
                    probs = torch.sigmoid(logits)[0].cpu().numpy()
                raw_scores["hybrid"] = {d: float(probs[i]) for i, d in enumerate(ANTIBIOTICS) if d in allowed}
                if attn is not None:
                    # attn: [1, F, F] averaged over heads
                    attn_np = attn[0].cpu().numpy()
                    col_scores = attn_np.mean(axis=0)
                    total = float(col_scores.sum()) or 1.0
                    gene_importance = {
                        feature_names[i]: round(float(col_scores[i] / total), 6)
                        for i in range(len(feature_names))
                    }
                    importance_source = "hybrid_transformer_attention"
                    if graph_data is not None:
                        name_to_idx = {fn: i for i, fn in enumerate(feature_names)}
                        for em in graph_data.get("edges", [])[:60]:
                            si = name_to_idx.get(str(em["source"]))
                            ti = name_to_idx.get(str(em["target"]))
                            if si is not None and ti is not None:
                                w = float((attn_np[si, ti] + attn_np[ti, si]) / 2.0)
                                edge_attributions.append(
                                    EdgeAttribution(
                                        source=str(em["source"]),
                                        target=str(em["target"]),
                                        weight=round(w, 5),
                                        edgeType=str(em["edgeType"]),  # type: ignore[arg-type]
                                        method="hybrid_attention_cross_score",
                                    )
                                )
            except Exception as exc:
                model_errors["hybrid"] = str(exc)

        present_count = int(x_np.sum())
        coverage_ratio = round(present_count / float(max(len(feature_names), 1)), 4)

        predictions: List[AntibioticPrediction] = []
        for drug in ANTIBIOTICS:
            drug_dets = [d for d in determinants if drug in d.antibiotics]
            comparisons: List[ModelPrediction] = []

            primary_call = "Pending"
            primary_prob: Optional[float] = None
            primary_temp: Optional[float] = None
            primary_low_conf = True
            primary_msg: Optional[str] = "No trained checkpoint returned a score for this antibiotic."

            for mid in ("rf", "xgboost", "transformer", "gnn", "hybrid"):
                if mid in model_errors and mid not in raw_scores:
                    comparisons.append(
                        ModelPrediction(
                            modelId=mid,
                            modelName=MODEL_DISPLAY[mid],
                            status="error",
                            call="Pending",
                            abstainThreshold=abstain_threshold,
                            lowConfidence=True,
                            uncertaintyReason=model_errors[mid],
                            note=f"Model execution error: {model_errors[mid]}",
                        )
                    )
                    continue

                raw_p = raw_scores.get(mid, {}).get(drug)
                if raw_p is None:
                    comparisons.append(
                        ModelPrediction(
                            modelId=mid,
                            modelName=MODEL_DISPLAY[mid],
                            status="not_trained",
                            call="Pending",
                            abstainThreshold=abstain_threshold,
                            lowConfidence=True,
                            note="NOT TRAINED / NOT AVAILABLE: Checkpoint was not trained for this antibiotic.",
                        )
                    )
                    continue

                c_meta = cal_params.get(mid, {}).get(drug, {"method": "none", "temperature": 1.0})
                cal_p = float(apply_calibration(np.array([raw_p]), c_meta)[0])
                call, low_conf, reason = apply_uncertainty_policy(cal_p, abstain_threshold)

                comparisons.append(
                    ModelPrediction(
                        modelId=mid,
                        modelName=MODEL_DISPLAY[mid],
                        status="ml_predicted",
                        call=call,  # type: ignore[arg-type]
                        calibratedProbability=round(cal_p, 4),
                        rawScore=round(raw_p, 4),
                        abstainThreshold=abstain_threshold,
                        lowConfidence=low_conf,
                        uncertaintyReason=reason,
                        note=f"Calibrated via {c_meta.get('method', 'none')} (T={c_meta.get('temperature', 1.0)}).",
                    )
                )

                if mid == "hybrid" or (primary_prob is None and mid in ("gnn", "transformer", "xgboost", "rf")):
                    primary_call = call
                    primary_prob = round(cal_p, 4)
                    primary_temp = float(c_meta.get("temperature", 1.0))
                    primary_low_conf = low_conf
                    primary_msg = reason

            if not amrfinder_executed:
                primary_low_conf = True
                extra = " AMRFinderPlus did not execute — zeroed feature vector warning."
                primary_msg = (primary_msg or "") + extra

            predictions.append(
                AntibioticPrediction(
                    antibiotic=drug,  # type: ignore[arg-type]
                    call=primary_call,  # type: ignore[arg-type]
                    calibratedProbability=primary_prob,
                    calibrationTemperature=primary_temp,
                    lowConfidence=primary_low_conf,
                    lowConfidenceMessage=primary_msg.strip() if primary_msg else None,
                    determinants=drug_dets,
                    modelComparison=comparisons,
                )
            )

        return InferenceResponse(
            isolateHash=isolate_hash,
            fileName=file_name,
            checkpointDir=str(self.checkpoint_dir.resolve()),
            modelRunId=str(schema.get("runId")) if schema.get("runId") else None,
            amrfinderExecuted=amrfinder_executed,
            featureCoverageRatio=coverage_ratio,
            outOfVocabularyMarkers=oov,
            abstainThreshold=abstain_threshold,
            predictions=predictions,
            geneImportance=gene_importance,
            geneImportanceSource=importance_source,
            edgeAttributions=edge_attributions,
        )
