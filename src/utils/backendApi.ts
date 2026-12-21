import type {
  AntibioticResult,
  BackendHealthStatus,
  ImportedEvaluationBundle,
} from '../types/amr';

export interface BackendPreprocessResult {
  amrfinderExecuted: boolean;
  amrfinderVersion?: string | null;
  determinants: Array<{
    gene: string;
    variant: string;
    antibiotics: Array<'ceftriaxone' | 'azithromycin' | 'ciprofloxacin'>;
    method: string;
    elementType?: string | null;
    elementSubtype?: string | null;
    coverage?: number | null;
    identity?: number | null;
    contig?: string | null;
    start?: number | null;
    end?: number | null;
    featureKey?: string | null;
  }>;
  featureVector: Record<string, number>;
  outOfVocabularyMarkers: string[];
  message: string;
}

export interface BackendInferenceResult {
  isolateHash: string;
  fileName: string;
  checkpointDir: string;
  modelRunId?: string | null;
  amrfinderExecuted: boolean;
  featureCoverageRatio?: number | null;
  outOfVocabularyMarkers: string[];
  abstainThreshold: number;
  predictions: Array<{
    antibiotic: 'ceftriaxone' | 'azithromycin' | 'ciprofloxacin';
    call: AntibioticResult['call'];
    calibratedProbability: number | null;
    calibrationTemperature?: number | null;
    lowConfidence: boolean;
    lowConfidenceMessage?: string | null;
    determinants: BackendPreprocessResult['determinants'];
    modelComparison: Array<{
      modelId: 'rf' | 'xgboost' | 'transformer' | 'gnn' | 'hybrid';
      modelName: string;
      status: 'ml_predicted' | 'not_trained' | 'error';
      call: AntibioticResult['call'];
      calibratedProbability: number | null;
      rawScore: number | null;
      abstainThreshold: number;
      lowConfidence: boolean;
      uncertaintyReason?: string | null;
      note: string;
    }>;
  }>;
  geneImportance: Record<string, number>;
  geneImportanceSource: string;
  edgeAttributions: Array<{
    source: string;
    target: string;
    weight: number;
    edgeType: 'curated' | 'cooccurrence' | 'merged';
    method: string;
  }>;
  disclaimer: string;
}

async function parseErrorDetail(res: Response, fallback: string): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data?.detail === 'string') return data.detail;
    if (typeof data?.error === 'string') return data.error;
  } catch {
    // Ignore non-JSON body
  }
  return `${fallback} (HTTP ${res.status})`;
}

export async function fetchBackendHealth(): Promise<BackendHealthStatus> {
  const res = await fetch('/api/status');
  if (!res.ok) {
    throw new Error(await parseErrorDetail(res, 'Status probe failed'));
  }
  return (await res.json()) as BackendHealthStatus;
}

export async function runBackendPreprocess(
  fileName: string,
  content: string
): Promise<BackendPreprocessResult> {
  const res = await fetch('/api/backend/preprocess-text', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ fileName, content }),
  });
  if (!res.ok) {
    throw new Error(await parseErrorDetail(res, 'Backend preprocessing failed'));
  }
  return (await res.json()) as BackendPreprocessResult;
}

export async function runBackendInference(
  fileName: string,
  content: string,
  abstainThreshold: number
): Promise<BackendInferenceResult> {
  const res = await fetch('/api/backend/infer-text', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ fileName, content, abstainThreshold }),
  });
  if (!res.ok) {
    throw new Error(await parseErrorDetail(res, 'Backend inference failed'));
  }
  return (await res.json()) as BackendInferenceResult;
}

export async function fetchBackendBenchmarks(): Promise<ImportedEvaluationBundle> {
  const res = await fetch('/api/backend/benchmarks');
  if (!res.ok) {
    throw new Error(await parseErrorDetail(res, 'No evaluation bundle returned from backend'));
  }
  return (await res.json()) as ImportedEvaluationBundle;
}
