"""FastAPI server exposing honest health, FASTA QC, AMRFinderPlus, calibrated inference, graph, benchmarks & experiments."""
from __future__ import annotations

import importlib.util
import json
import logging
import os
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import List

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from .genomics import (
    amrfinder_available,
    determinants_to_feature_vector,
    get_amrfinder_version,
    run_amrfinderplus,
    validate_fasta_bytes,
)
from .graph_builder import load_graph_artifact
from .infer_runtime import CheckpointManager
from .schemas import (
    ExperimentEntry,
    FastaTextRequest,
    GraphArtifactResponse,
    HealthResponse,
    InferenceResponse,
    ModelInfoResponse,
    PreprocessResponse,
    ValidationResponse,
)

CHECKPOINT_DIR = Path(os.getenv("CHECKPOINT_DIR", "checkpoints"))
RUNS_DIR = Path(os.getenv("RUNS_DIR", "runs"))
DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
EXPERIMENTS_FILE = RUNS_DIR / "experiments.json"
LATEST_EVAL_FILE = RUNS_DIR / "latest_evaluation.json"
PROCESSING_LOG_FILE = RUNS_DIR / "processing.log"

_raw_origins = os.getenv("CORS_ORIGINS", "*").strip()
ALLOWED_ORIGINS = ["*"] if _raw_origins == "*" else [o.strip() for o in _raw_origins.split(",") if o.strip()]

logger = logging.getLogger("gonoamr")
if not logger.handlers:
    logger.setLevel(logging.INFO)
    _stream_handler = logging.StreamHandler()
    _stream_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(_stream_handler)


def _log_event(action: str, detail: str, level: str = "INFO") -> None:
    """Emit structured log entry to stdout and persist to <RUNS_DIR>/processing.log."""
    safe_detail = detail.replace("\r", " ").replace("\n", " ")[:400]
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    line = f"[{stamp}] [{level}] {action}: {safe_detail}"
    if level == "ERROR":
        logger.error("%s: %s", action, safe_detail)
    elif level == "WARN":
        logger.warning("%s: %s", action, safe_detail)
    else:
        logger.info("%s: %s", action, safe_detail)
    try:
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        with PROCESSING_LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


checkpoints = CheckpointManager(CHECKPOINT_DIR)

app = FastAPI(
    title="GonoAMR Hybrid ML Backend",
    description="Python FastAPI backend for N. gonorrhoeae AMR prediction using Biopython, AMRFinderPlus, RF/XGBoost, PyTorch Transformer & PyG GNN.",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _has_pkg(pkg: str) -> bool:
    return importlib.util.find_spec(pkg) is not None


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    trained = checkpoints.status_map()
    has_schema = checkpoints.has_schema()
    ready = has_schema and any(trained.values())
    return HealthResponse(
        trainedModels=trained,
        checkpointMetadataAvailable=has_schema,
        amrfinderAvailable=amrfinder_available(),
        biopythonAvailable=_has_pkg("Bio"),
        pytorchAvailable=_has_pkg("torch"),
        pygAvailable=_has_pkg("torch_geometric"),
        sklearnAvailable=_has_pkg("sklearn"),
        xgboostAvailable=_has_pkg("xgboost"),
        message=(
            "Trained checkpoints and feature_schema.json loaded; ready for calibrated inference."
            if ready
            else f"Backend running, but no trained checkpoints + feature_schema.json found in {CHECKPOINT_DIR}. Run `python -m app.train` first."
        ),
    )


@app.get("/models/info", response_model=ModelInfoResponse)
def models_info() -> ModelInfoResponse:
    return checkpoints.get_model_info()


def _execute_preprocess(file_name: str, data: bytes) -> PreprocessResponse:
    qc = validate_fasta_bytes(file_name, data)
    schema = checkpoints.read_schema()
    vocab = list(schema.get("featureNames", [])) if schema else None

    if not amrfinder_available():
        _log_event("preprocess", f"file={file_name} status=amrfinder_missing bp={qc.totalLengthBp}", level="WARN")
        return PreprocessResponse(
            validation=qc,
            amrfinderExecuted=False,
            determinants=[],
            featureVector={},
            outOfVocabularyMarkers=[],
            message="AMRFinderPlus CLI not found in PATH. Install `ncbi-amrfinderplus` (Linux/WSL2/conda/Docker) for allele and point-mutation calling.",
        )

    dets = run_amrfinderplus(data, allowed_vocab=set(vocab) if vocab else None)
    vec, oov = determinants_to_feature_vector(dets, vocab)
    _log_event("preprocess", f"file={file_name} status=ok determinants={len(dets)} oov={len(oov)} bp={qc.totalLengthBp}")
    return PreprocessResponse(
        validation=qc,
        amrfinderExecuted=True,
        amrfinderVersion=get_amrfinder_version(),
        determinants=dets,
        featureVector=vec,
        outOfVocabularyMarkers=oov,
        message=f"AMRFinderPlus extracted {len(dets)} resistance determinant(s).",
    )


def _execute_inference(file_name: str, data: bytes, abstain_threshold: float) -> InferenceResponse:
    qc = validate_fasta_bytes(file_name, data)
    if not (checkpoints.has_schema() and any(checkpoints.status_map().values())):
        _log_event("infer", f"file={file_name} status=503_no_checkpoints", level="WARN")
        raise HTTPException(
            status_code=503,
            detail="No trained model checkpoints + feature_schema.json found in checkpoint directory. Refusing to return fabricated predictions.",
        )

    schema = checkpoints.read_schema()
    vocab = list(schema.get("featureNames", [])) if schema else None
    executed = False
    dets = []
    if amrfinder_available():
        dets = run_amrfinderplus(data, allowed_vocab=set(vocab) if vocab else None)
        executed = True

    try:
        resp = checkpoints.predict(
            file_name=file_name,
            isolate_hash=qc.sha256,
            determinants=dets,
            amrfinder_executed=executed,
            abstain_threshold=abstain_threshold,
        )
        _log_event("infer", f"file={file_name} status=ok amrfinder={executed} determinants={len(dets)} threshold={abstain_threshold}")
        return resp
    except RuntimeError as exc:
        _log_event("infer", f"file={file_name} status=error detail={exc}", level="ERROR")
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/validate", response_model=ValidationResponse)
async def validate_upload(file: UploadFile = File(...)) -> ValidationResponse:
    data = await file.read()
    try:
        return validate_fasta_bytes(file.filename or "upload.fasta", data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/validate-text", response_model=ValidationResponse)
def validate_text(req: FastaTextRequest) -> ValidationResponse:
    try:
        return validate_fasta_bytes(req.fileName, req.content.encode("utf-8"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/preprocess", response_model=PreprocessResponse)
async def preprocess_upload(file: UploadFile = File(...)) -> PreprocessResponse:
    data = await file.read()
    try:
        return _execute_preprocess(file.filename or "upload.fasta", data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/preprocess-text", response_model=PreprocessResponse)
def preprocess_text(req: FastaTextRequest) -> PreprocessResponse:
    try:
        return _execute_preprocess(req.fileName, req.content.encode("utf-8"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/infer", response_model=InferenceResponse)
async def infer_upload(file: UploadFile = File(...), abstain_threshold: float = 0.65) -> InferenceResponse:
    data = await file.read()
    try:
        return _execute_inference(file.filename or "upload.fasta", data, abstain_threshold)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/infer-text", response_model=InferenceResponse)
def infer_text(req: FastaTextRequest) -> InferenceResponse:
    try:
        return _execute_inference(req.fileName, req.content.encode("utf-8"), req.abstainThreshold)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/graph", response_model=GraphArtifactResponse)
def get_graph() -> GraphArtifactResponse:
    g_path = CHECKPOINT_DIR / "graph_artifact.json"
    if g_path.exists():
        data = load_graph_artifact(g_path)
        return GraphArtifactResponse(
            source="trained_artifact",
            graphMode=str(data.get("mode", "merged")),
            nodes=list(data.get("nodes", [])),
            edges=list(data.get("edges", [])),
            note="Loaded graph topology constructed strictly on curated biology and the training split.",
        )
    return GraphArtifactResponse(
        source="curated_schema",
        graphMode="curated",
        nodes=[],
        edges=[],
        note="No trained graph_artifact.json found yet. Run `python -m app.train` to generate the training-split graph.",
    )


@app.get("/benchmarks")
def get_benchmarks():
    if not LATEST_EVAL_FILE.exists():
        raise HTTPException(
            status_code=404,
            detail=f"No evaluation_bundle.json found in {LATEST_EVAL_FILE}. Run `python -m app.train` first.",
        )
    return json.loads(LATEST_EVAL_FILE.read_text(encoding="utf-8"))


@app.get("/experiments", response_model=List[ExperimentEntry])
def list_experiments() -> List[ExperimentEntry]:
    if not EXPERIMENTS_FILE.exists():
        return []
    raw = json.loads(EXPERIMENTS_FILE.read_text(encoding="utf-8"))
    return [ExperimentEntry(**item) for item in raw]


@app.post("/experiments", response_model=ExperimentEntry)
def save_experiment(entry: ExperimentEntry) -> ExperimentEntry:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    current: List[dict] = []
    if EXPERIMENTS_FILE.exists():
        current = json.loads(EXPERIMENTS_FILE.read_text(encoding="utf-8"))
    current = [item for item in current if item.get("id") != entry.id]
    current.insert(0, entry.model_dump())
    EXPERIMENTS_FILE.write_text(json.dumps(current, indent=2), encoding="utf-8")
    _log_event("experiment_saved", f"id={entry.id} split={entry.splitType}")
    return entry


@app.get("/logs")
def get_processing_logs(lines: int = Query(default=100, ge=1, le=500)):
    """Return bounded tail of backend processing logs (read-only)."""
    if not PROCESSING_LOG_FILE.exists():
        return {"logFile": PROCESSING_LOG_FILE.name, "lines": [], "note": "No processing events recorded yet."}
    with PROCESSING_LOG_FILE.open("r", encoding="utf-8", errors="replace") as fh:
        tail = list(deque(fh, maxlen=lines))
    return {"logFile": PROCESSING_LOG_FILE.name, "lines": [ln.rstrip("\n") for ln in tail]}
