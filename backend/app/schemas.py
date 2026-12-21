"""Pydantic v2 request/response contracts matching the React/TypeScript frontend."""
from __future__ import annotations

from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field

AntibioticId = Literal["ceftriaxone", "azithromycin", "ciprofloxacin"]
ModelId = Literal["rf", "xgboost", "transformer", "gnn", "hybrid"]
SplitType = Literal["random", "lineage_held_out", "temporal"]
PredictionCall = Literal["Resistant", "Susceptible", "Abstained", "Pending"]


class HealthResponse(BaseModel):
    service: str = "gonoamr-hybrid-backend"
    version: str = "0.2.0"
    status: str = "ok"
    trainedModels: Dict[ModelId, bool]
    checkpointMetadataAvailable: bool = False
    amrfinderAvailable: bool
    biopythonAvailable: bool
    pytorchAvailable: bool
    pygAvailable: bool
    sklearnAvailable: bool = False
    xgboostAvailable: bool = False
    message: str


class FastaTextRequest(BaseModel):
    fileName: str = Field(..., min_length=1, max_length=255)
    content: str = Field(..., min_length=1)
    abstainThreshold: float = Field(default=0.65, ge=0.5, le=0.95)


class QualityCheckItem(BaseModel):
    id: str
    label: str
    value: str
    expected: str
    status: Literal["pass", "warn", "fail"]
    detail: str


class GenomicDeterminant(BaseModel):
    gene: str
    variant: str
    antibiotics: List[AntibioticId]
    method: str
    elementType: Optional[str] = None
    elementSubtype: Optional[str] = None
    coverage: Optional[float] = None
    identity: Optional[float] = None
    contig: Optional[str] = None
    start: Optional[int] = None
    end: Optional[int] = None
    featureKey: Optional[str] = None


class ValidationResponse(BaseModel):
    fileName: str
    contigCount: int
    totalLengthBp: int
    gcPercent: float
    n50: int
    l50: int
    ambiguousPercent: float
    invalidCharCount: int = 0
    canonicalDnaPercent: float = 100.0
    sha256: str
    overallStatus: Literal["pass", "warn", "fail"] = "pass"
    checks: List[QualityCheckItem]
    speciesConfirmed: Optional[bool] = None
    speciesNote: str


class PreprocessResponse(BaseModel):
    validation: ValidationResponse
    amrfinderExecuted: bool
    amrfinderVersion: Optional[str] = None
    determinants: List[GenomicDeterminant] = Field(default_factory=list)
    featureVector: Dict[str, float] = Field(default_factory=dict)
    outOfVocabularyMarkers: List[str] = Field(default_factory=list)
    message: str


class ModelPrediction(BaseModel):
    modelId: ModelId
    modelName: str
    status: Literal["ml_predicted", "not_trained", "error"]
    call: PredictionCall
    calibratedProbability: Optional[float] = None
    rawScore: Optional[float] = None
    abstainThreshold: float = 0.65
    lowConfidence: bool = True
    uncertaintyReason: Optional[str] = None
    note: str


class AntibioticPrediction(BaseModel):
    antibiotic: AntibioticId
    call: PredictionCall
    calibratedProbability: Optional[float] = None
    calibrationTemperature: Optional[float] = None
    lowConfidence: bool = True
    lowConfidenceMessage: Optional[str] = None
    determinants: List[GenomicDeterminant] = Field(default_factory=list)
    modelComparison: List[ModelPrediction] = Field(default_factory=list)


class EdgeAttribution(BaseModel):
    source: str
    target: str
    weight: float
    edgeType: Literal["curated", "cooccurrence", "merged"]
    method: str


class InferenceResponse(BaseModel):
    isolateHash: str
    fileName: str
    checkpointDir: str
    modelRunId: Optional[str] = None
    amrfinderExecuted: bool = False
    featureCoverageRatio: Optional[float] = None
    outOfVocabularyMarkers: List[str] = Field(default_factory=list)
    abstainThreshold: float
    predictions: List[AntibioticPrediction]
    geneImportance: Dict[str, float] = Field(default_factory=dict)
    geneImportanceSource: str = "not_computed"
    edgeAttributions: List[EdgeAttribution] = Field(default_factory=list)
    disclaimer: str = (
        "Research prototype only. Does not replace laboratory susceptibility testing or clinical decision-making."
    )


class ModelInfoResponse(BaseModel):
    checkpointDir: str
    loaded: bool
    runId: Optional[str] = None
    trainedAt: Optional[str] = None
    datasetName: Optional[str] = None
    splitType: Optional[str] = None
    graphMode: Optional[str] = None
    featureCount: int = 0
    featureNamesPreview: List[str] = Field(default_factory=list)
    calibrationMethod: Optional[str] = None
    trainedModels: Dict[ModelId, bool]
    notes: Optional[str] = None


class GraphArtifactResponse(BaseModel):
    source: Literal["trained_artifact", "curated_schema"]
    graphMode: str
    nodes: List[str]
    edges: List[Dict[str, object]]
    note: str


class TrainingConfig(BaseModel):
    randomSeed: int = 42
    multiSeeds: List[int] = Field(default_factory=lambda: [42, 1337, 2025, 77, 999])
    splitType: SplitType = "lineage_held_out"
    graphMode: Literal["curated", "cooccurrence", "merged"] = "merged"
    rfEstimators: int = Field(default=500, ge=50, le=5000)
    xgbMaxDepth: int = Field(default=6, ge=2, le=16)
    xgbLearningRate: float = Field(default=0.05, gt=0.0, le=0.5)
    transformerLayers: int = Field(default=3, ge=1, le=8)
    transformerHeads: int = Field(default=4, ge=1, le=16)
    transformerDim: int = Field(default=128, ge=32, le=512)
    gnnArch: Literal["GCN", "GAT", "GraphSAGE"] = "GAT"
    gnnLayers: int = Field(default=2, ge=1, le=6)
    gnnHiddenDim: int = Field(default=128, ge=32, le=512)
    fusionMethod: Literal["gated_cross_attention", "concat_mlp", "bilinear"] = "gated_cross_attention"
    dropout: float = Field(default=0.2, ge=0.0, le=0.7)
    epochs: int = Field(default=80, ge=1, le=1000)
    batchSize: int = Field(default=64, ge=4, le=1024)
    learningRate: float = Field(default=5e-4, gt=0.0, le=0.1)
    calibrationMethod: Literal["temperature_scaling", "isotonic", "platt"] = "temperature_scaling"
    abstainThreshold: float = Field(default=0.65, ge=0.5, le=0.95)
    classWeighting: bool = True
    maxPosWeight: float = Field(default=30.0, ge=1.0, le=100.0)
    cooccurrenceThreshold: float = Field(default=0.25, ge=0.05, le=0.95)


class ExperimentEntry(BaseModel):
    id: str
    name: str
    hypothesis: str = ""
    createdAt: str
    splitType: SplitType
    graphMode: Literal["curated", "cooccurrence", "merged"]
    modelsIncluded: List[ModelId]
    status: Literal["draft", "config_exported", "awaiting_backend", "completed"]
    hyperparameters: Dict[str, object]
    datasetReference: str = ""
    notes: str = ""
    importedRocAucHybrid: Optional[float] = None
