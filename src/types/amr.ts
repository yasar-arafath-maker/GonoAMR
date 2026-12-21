export type AntibioticId = 'ceftriaxone' | 'azithromycin' | 'ciprofloxacin';

export type ModelId = 'rf' | 'xgboost' | 'transformer' | 'gnn' | 'hybrid';

export type SplitType = 'random' | 'lineage_held_out' | 'temporal';

export type ModuleKey =
  | 'upload'
  | 'preprocess'
  | 'inference'
  | 'xai'
  | 'datasets'
  | 'training'
  | 'dashboard'
  | 'experiments';

export type CapabilityTier = 'functional' | 'hybrid' | 'backend_required';

export type QualityStatus = 'pass' | 'warn' | 'fail';

export interface ContigRecord {
  id: string;
  header: string;
  length: number;
  gcPercent: number;
  ambiguousCount: number;
  invalidChars: number;
}

export interface QualityCheckItem {
  id: string;
  label: string;
  value: string;
  expected: string;
  status: QualityStatus;
  detail: string;
}

export interface ScreenedDeterminant {
  id: string;
  gene: string;
  variant: string;
  antibiotics: AntibioticId[];
  mechanism: string;
  detectionMethod: 'motif_screen' | 'header_annotation' | 'amrfinderplus';
  confidenceLabel: string;
  knownMarker: boolean;
  evidenceNote: string;
  contigId: string;
  position?: number;
  citation: string;
}

export interface KmerSummary {
  k: number;
  totalKmers: number;
  topKmers: Array<{ kmer: string; count: number; frequency: number }>;
  gcSkew: number;
}

export interface GenomeAnalysis {
  id: string;
  fileName: string;
  fileSizeBytes: number;
  uploadedAt: string;
  isSyntheticFixture: boolean;
  contigCount: number;
  totalLengthBp: number;
  gcPercent: number;
  n50: number;
  l50: number;
  longestContig: number;
  shortestContig: number;
  meanContigLength: number;
  ambiguousBaseCount: number;
  ambiguousPercent: number;
  invalidCharCount: number;
  canonicalDnaPercent: number;
  overallStatus: QualityStatus;
  speciesCheckNote: string;
  checks: QualityCheckItem[];
  contigs: ContigRecord[];
  determinants: ScreenedDeterminant[];
  kmerSummary: KmerSummary;
  featureVectorPreview: Array<{
    featureName: string;
    gene: string;
    featureType: 'allele' | 'mutation' | 'presence_absence';
    value: number;
    source: string;
  }>;
  sha256Prefix: string;
  warnings: string[];
}

export type PredictionCall = 'Resistant' | 'Susceptible' | 'Pending' | 'Abstained';

export interface ModelPredictionCell {
  modelId: ModelId;
  modelName: string;
  status: 'ml_predicted' | 'awaiting_backend' | 'not_trained';
  call: PredictionCall;
  calibratedProbability: number | null;
  rawScore: number | null;
  abstainThreshold: number;
  lowConfidence: boolean;
  note: string;
}

export interface AntibioticResult {
  antibiotic: AntibioticId;
  label: string;
  classLabel: string;
  code: string;
  breakpointNote: string;
  hybridStatus: 'ml_predicted' | 'awaiting_backend';
  call: PredictionCall;
  calibratedProbability: number | null;
  lowConfidence: boolean;
  lowConfidenceMessage: string | null;
  matchedDeterminants: ScreenedDeterminant[];
  modelComparison: ModelPredictionCell[];
}

export interface KnowledgeNode {
  id: string;
  label: string;
  category: 'gene' | 'mutation' | 'antibiotic' | 'regulatory';
  antibiotics: AntibioticId[];
  mechanism: string;
  knownMutations: string[];
  literatureWeight: number; // Relative literature-curated relevance indicator (NOT a trained attention weight)
  citation: string;
  x: number;
  y: number;
  description: string;
}

export interface KnowledgeEdge {
  id: string;
  source: string;
  target: string;
  edgeType: 'curated' | 'cooccurrence_candidate';
  relationship: string;
  evidenceLevel: 'established' | 'associated' | 'hypothesis';
  citation: string;
}

export interface IsolateMetadataRow {
  isolateId: string;
  year: number | null;
  lineageMlst: string;
  accession: string;
  sequenceHash: string;
  ceftriaxoneAst: 'R' | 'S' | 'NA';
  azithromycinAst: 'R' | 'S' | 'NA';
  ciprofloxacinAst: 'R' | 'S' | 'NA';
}

export interface SplitPartitionSummary {
  splitType: SplitType;
  trainCount: number;
  valCount: number;
  testCount: number;
  duplicateIsolateIds: string[];
  duplicateHashes: string[];
  lineageOverlapTrainTest: number;
  duplicateOverlapTrainTest: number;
  temporalViolations: number;
  temporalCutoffYear: number | null;
  testLineages: string[];
  antibioticBalance: Record<
    AntibioticId,
    { trainR: number; trainS: number; testR: number; testS: number }
  >;
  assignments: Array<{
    isolateId: string;
    partition: 'train' | 'val' | 'test';
    lineageMlst: string;
    year: number | null;
  }>;
  leakagePass: boolean;
}

export interface BenchmarkMetricRow {
  modelId: ModelId;
  splitType: SplitType;
  antibiotic: AntibioticId;
  rocAuc: number | null;
  prAuc?: number | null;
  f1Score: number | null;
  precision: number | null;
  recall: number | null;
  accuracy: number | null;
  ece: number | null; // Expected Calibration Error
  brierScore?: number | null;
  ciLower95?: number | null;
  ciUpper95?: number | null;
  seeds?: number;
  nTest?: number;
}

export interface RocPoint {
  fpr: number;
  tpr: number;
}

export interface CalibrationBin {
  binCenter: number;
  avgConfidence: number;
  empiricalAccuracy: number;
  count: number;
}

export interface ConfusionMatrixData {
  modelId: ModelId;
  antibiotic: AntibioticId;
  splitType: SplitType;
  tn: number;
  fp: number;
  fn: number;
  tp: number;
}

export interface ImportedEvaluationBundle {
  schemaVersion: string;
  datasetName: string;
  evaluatedAt: string;
  backendRunId: string;
  metrics: BenchmarkMetricRow[];
  rocCurves?: Array<{
    modelId: ModelId;
    antibiotic: AntibioticId;
    splitType: SplitType;
    points: RocPoint[];
  }>;
  calibrationCurves?: Array<{
    modelId: ModelId;
    antibiotic: AntibioticId;
    splitType: SplitType;
    bins: CalibrationBin[];
  }>;
  confusionMatrices?: ConfusionMatrixData[];
  notes?: string;
}

export interface ModelHyperparameters {
  randomSeed: number;
  multiSeeds: number[];
  splitType: SplitType;
  graphMode: 'curated' | 'cooccurrence' | 'merged';
  rfEstimators: number;
  xgbMaxDepth: number;
  xgbLearningRate: number;
  transformerLayers: number;
  transformerHeads: number;
  transformerDim: number;
  gnnArch: 'GCN' | 'GAT' | 'GraphSAGE';
  gnnLayers: number;
  gnnHiddenDim: number;
  fusionMethod: 'gated_cross_attention' | 'concat_mlp' | 'bilinear';
  dropout: number;
  epochs: number;
  batchSize: number;
  learningRate: number;
  calibrationMethod: 'temperature_scaling' | 'isotonic' | 'platt';
  abstainThreshold: number;
  classWeighting: boolean;
}

export interface ExperimentRecord {
  id: string;
  name: string;
  hypothesis: string;
  createdAt: string;
  splitType: SplitType;
  graphMode: 'curated' | 'cooccurrence' | 'merged';
  modelsIncluded: ModelId[];
  status: 'draft' | 'config_exported' | 'awaiting_backend' | 'completed';
  hyperparameters: ModelHyperparameters;
  datasetReference: string;
  notes: string;
  importedRocAucHybrid: number | null;
}

export interface BackendHealthStatus {
  reachable: boolean;
  backendUrlConfigured: boolean;
  backendUrlMasked: string | null;
  checkedAt: string;
  trainedModels: Record<ModelId, boolean>;
  checkpointMetadataAvailable?: boolean;
  amrfinderAvailable: boolean;
  biopythonAvailable: boolean;
  pytorchAvailable: boolean;
  pygAvailable: boolean;
  sklearnAvailable?: boolean;
  xgboostAvailable?: boolean;
  message: string;
}
