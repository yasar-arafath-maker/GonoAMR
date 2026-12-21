/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Menu } from 'lucide-react';
import type {
  BackendHealthStatus,
  ExperimentRecord,
  GenomeAnalysis,
  ImportedEvaluationBundle,
  ModuleKey,
} from './types/amr';
import { analyzeGenomeFasta } from './utils/fasta';
import {
  fetchBackendBenchmarks,
  fetchBackendHealth,
  runBackendInference,
  runBackendPreprocess,
  type BackendInferenceResult,
  type BackendPreprocessResult,
} from './utils/backendApi';
import { buildAntibioticResultsFromScreening } from './utils/reports';
import { ANTIBIOTIC_INFO } from './data/knowledgeGraph';
import { DEFAULT_HYPERPARAMETERS, SYNTHETIC_TEST_FASTA } from './utils/testFixtures';
import { Sidebar } from './components/Sidebar';
import { BackendModal } from './components/BackendModal';
import { GenomeUploadView } from './components/GenomeUploadView';
import { PreprocessingView } from './components/PreprocessingView';
import { InferenceView } from './components/InferenceView';
import { ExplainableAiView } from './components/ExplainableAiView';
import { DatasetManagerView } from './components/DatasetManagerView';
import { ModelTrainingView } from './components/ModelTrainingView';
import { ResearchDashboardView } from './components/ResearchDashboardView';
import { ExperimentsView } from './components/ExperimentsView';

const EXPERIMENTS_STORAGE_KEY = 'gonoamr_experiments_v1';

const SEED_EXPERIMENTS: ExperimentRecord[] = [
  {
    id: 'exp_baseline_lineage',
    name: 'Baseline-RF-XGB-LineageSplit',
    hypothesis: 'Establish honest random-split vs lineage-held-out baseline gap before evaluating GNN/Transformer models.',
    createdAt: '2026-12-19T00:00:00.000Z',
    splitType: 'lineage_held_out',
    graphMode: 'curated',
    modelsIncluded: ['rf', 'xgboost'],
    status: 'awaiting_backend',
    hyperparameters: { ...DEFAULT_HYPERPARAMETERS, splitType: 'lineage_held_out', graphMode: 'curated' },
    datasetReference: 'Attach public Pathogenwatch / ENA cohort CSV',
    notes: 'Initial template experiment aligned with Proposal Week 4.',
    importedRocAucHybrid: null,
  },
  {
    id: 'exp_hybrid_merged',
    name: 'Hybrid-GAT-MergedGraph-Temporal',
    hypothesis: 'Merged curated + training-only co-occurrence graph improves temporal generalization on emerging lineages.',
    createdAt: '2026-12-19T00:00:00.000Z',
    splitType: 'temporal',
    graphMode: 'merged',
    modelsIncluded: ['rf', 'xgboost', 'transformer', 'gnn', 'hybrid'],
    status: 'draft',
    hyperparameters: { ...DEFAULT_HYPERPARAMETERS, splitType: 'temporal', graphMode: 'merged' },
    datasetReference: 'Attach public Euro-GASP / NCBI BioProject cohort',
    notes: 'Initial template experiment aligned with Proposal Week 6–10.',
    importedRocAucHybrid: null,
  },
];

const MODULE_TITLES: Record<ModuleKey, string> = {
  upload: 'Genome Upload & Validation',
  preprocess: 'Genomic Preprocessing',
  inference: 'Model Inference & Reports',
  xai: 'Explainable AI & Evidence Graph',
  datasets: 'Dataset Manager & Split Audit',
  training: 'Model Training Studio',
  dashboard: 'Research Dashboard',
  experiments: 'Experiment Registry',
};

export default function App() {
  const [activeModule, setActiveModule] = useState<ModuleKey>('upload');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [backendModalOpen, setBackendModalOpen] = useState(false);

  const [genome, setGenome] = useState<GenomeAnalysis | null>(null);
  const [rawFastaContent, setRawFastaContent] = useState<string>('');
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [abstainThreshold, setAbstainThreshold] = useState<number>(0.65);

  const [backendPreprocess, setBackendPreprocess] = useState<BackendPreprocessResult | null>(null);
  const [backendInference, setBackendInference] = useState<BackendInferenceResult | null>(null);
  const [backendBusy, setBackendBusy] = useState(false);
  const [backendActionError, setBackendActionError] = useState<string | null>(null);

  const [evaluationBundle, setEvaluationBundle] = useState<ImportedEvaluationBundle | null>(null);

  const [experiments, setExperiments] = useState<ExperimentRecord[]>(() => {
    try {
      const saved = localStorage.getItem(EXPERIMENTS_STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved) as ExperimentRecord[];
        if (Array.isArray(parsed)) return parsed;
      }
    } catch {
      // Fallback to seed template experiments
    }
    return SEED_EXPERIMENTS;
  });

  const [backendHealth, setBackendHealth] = useState<BackendHealthStatus | null>(null);
  const [checkingBackend, setCheckingBackend] = useState(false);

  useEffect(() => {
    try {
      localStorage.setItem(EXPERIMENTS_STORAGE_KEY, JSON.stringify(experiments));
    } catch {
      // Ignore storage quota issues
    }
  }, [experiments]);

  const checkBackendStatus = useCallback(async () => {
    setCheckingBackend(true);
    try {
      const data = await fetchBackendHealth();
      setBackendHealth(data);
    } catch {
      setBackendHealth({
        reachable: false,
        backendUrlConfigured: false,
        backendUrlMasked: null,
        checkedAt: new Date().toISOString(),
        trainedModels: {
          rf: false,
          xgboost: false,
          transformer: false,
          gnn: false,
          hybrid: false,
        },
        checkpointMetadataAvailable: false,
        amrfinderAvailable: false,
        biopythonAvailable: false,
        pytorchAvailable: false,
        pygAvailable: false,
        sklearnAvailable: false,
        xgboostAvailable: false,
        message: 'Could not reach gateway /api/status. Operating in local browser screening mode.',
      });
    } finally {
      setCheckingBackend(false);
    }
  }, []);

  useEffect(() => {
    checkBackendStatus();
  }, [checkBackendStatus]);

  const handleLoadFasta = useCallback(
    (fileName: string, content: string, isSyntheticFixture = false) => {
      const { analysis, error } = analyzeGenomeFasta(fileName, content, { isSyntheticFixture });
      if (error || !analysis) {
        setUploadError(error || 'Failed to parse FASTA.');
        return;
      }
      setUploadError(null);
      setRawFastaContent(content);
      setBackendPreprocess(null);
      setBackendInference(null);
      setBackendActionError(null);
      setGenome(analysis);
    },
    []
  );

  const handleLoadFixture = useCallback(() => {
    handleLoadFasta('synthetic_ngono_parser_fixture.fasta', SYNTHETIC_TEST_FASTA, true);
  }, [handleLoadFasta]);

  const handleRunBackendPreprocess = useCallback(async () => {
    if (!genome || !rawFastaContent) return;
    setBackendBusy(true);
    setBackendActionError(null);
    try {
      const res = await runBackendPreprocess(genome.fileName, rawFastaContent);
      setBackendPreprocess(res);
    } catch (err) {
      setBackendActionError(err instanceof Error ? err.message : 'AMRFinderPlus request failed.');
    } finally {
      setBackendBusy(false);
    }
  }, [genome, rawFastaContent]);

  const handleRunBackendInference = useCallback(async () => {
    if (!genome || !rawFastaContent) return;
    setBackendBusy(true);
    setBackendActionError(null);
    try {
      const res = await runBackendInference(genome.fileName, rawFastaContent, abstainThreshold);
      setBackendInference(res);
    } catch (err) {
      setBackendActionError(err instanceof Error ? err.message : 'Backend inference request failed.');
    } finally {
      setBackendBusy(false);
    }
  }, [genome, rawFastaContent, abstainThreshold]);

  const handleFetchBackendBenchmarks = useCallback(async (): Promise<string | null> => {
    setBackendBusy(true);
    try {
      const bundle = await fetchBackendBenchmarks();
      setEvaluationBundle(bundle);
      return null;
    } catch (err) {
      return err instanceof Error ? err.message : 'Could not fetch benchmarks from backend.';
    } finally {
      setBackendBusy(false);
    }
  }, []);

  const antibioticResults = useMemo(() => {
    if (backendInference) {
      return ANTIBIOTIC_INFO.map((drug) => {
        const pred = backendInference.predictions.find((p) => p.antibiotic === drug.id);
        if (!pred) {
          return buildAntibioticResultsFromScreening(genome, abstainThreshold).find(
            (r) => r.antibiotic === drug.id
          )!;
        }
        return {
          antibiotic: drug.id,
          label: drug.label,
          classLabel: drug.classLabel,
          code: drug.code,
          breakpointNote: drug.breakpointNote,
          hybridStatus: pred.calibratedProbability !== null ? ('ml_predicted' as const) : ('awaiting_backend' as const),
          call: pred.call,
          calibratedProbability: pred.calibratedProbability,
          lowConfidence: pred.lowConfidence,
          lowConfidenceMessage: pred.lowConfidenceMessage ?? null,
          matchedDeterminants: pred.determinants.map((d, idx) => ({
            id: `amr_${drug.id}_${idx}`,
            gene: d.gene,
            variant: d.variant,
            antibiotics: d.antibiotics,
            mechanism: `${d.elementType ?? 'AMR'} ${d.elementSubtype ?? ''} (${d.method})`.trim(),
            detectionMethod: 'amrfinderplus' as const,
            confidenceLabel: d.identity ? `AMRFinderPlus (${d.identity.toFixed(1)}% id)` : 'AMRFinderPlus',
            knownMarker: true,
            evidenceNote: d.method,
            contigId: d.contig || 'contig',
            position: d.start ?? undefined,
            citation: 'NCBI AMRFinderPlus',
          })),
          modelComparison: pred.modelComparison.map((m) => ({
            modelId: m.modelId,
            modelName: m.modelName,
            status: m.status === 'ml_predicted' ? ('ml_predicted' as const) : ('awaiting_backend' as const),
            call: m.call,
            calibratedProbability: m.calibratedProbability,
            rawScore: m.rawScore,
            abstainThreshold: m.abstainThreshold,
            lowConfidence: m.lowConfidence,
            note: m.note,
          })),
        };
      });
    }
    return buildAntibioticResultsFromScreening(genome, abstainThreshold);
  }, [genome, abstainThreshold, backendInference]);

  const handleSaveExperiment = useCallback(
    (payload: {
      name: string;
      hypothesis: string;
      datasetReference: string;
      hyperparameters: ExperimentRecord['hyperparameters'];
    }) => {
      const newExp: ExperimentRecord = {
        id: `exp_${Date.now()}`,
        name: payload.name,
        hypothesis: payload.hypothesis,
        createdAt: new Date().toISOString(),
        splitType: payload.hyperparameters.splitType,
        graphMode: payload.hyperparameters.graphMode,
        modelsIncluded: ['rf', 'xgboost', 'transformer', 'gnn', 'hybrid'],
        status: 'awaiting_backend',
        hyperparameters: payload.hyperparameters,
        datasetReference: payload.datasetReference,
        notes: '',
        importedRocAucHybrid: null,
      };
      setExperiments((prev) => [newExp, ...prev]);
    },
    []
  );

  const handleDeleteExperiment = useCallback((id: string) => {
    setExperiments((prev) => prev.filter((e) => e.id !== id));
  }, []);

  const handleUpdateExperimentStatus = useCallback(
    (id: string, status: ExperimentRecord['status']) => {
      setExperiments((prev) => prev.map((e) => (e.id === id ? { ...e, status } : e)));
    },
    []
  );

  return (
    <div className="min-h-screen flex bg-[#F6F8FA] text-[#0F172A]">
      <Sidebar
        activeModule={activeModule}
        onSelect={setActiveModule}
        hasGenome={Boolean(genome)}
        backendHealth={backendHealth}
        onOpenBackendModal={() => setBackendModalOpen(true)}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="flex-1 min-w-0 flex flex-col">
        {/* Clean single-row top bar */}
        <header className="sticky top-0 z-30 h-14 bg-white border-b border-[#D8E0E8] px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Open navigation menu"
              className="lg:hidden p-1.5 rounded text-[#334155] hover:bg-[#EEF2F6]"
            >
              <Menu className="w-5 h-5" />
            </button>
            <div className="text-[13.5px] font-medium text-[#0F172A] truncate whitespace-nowrap">
              {MODULE_TITLES[activeModule]}
            </div>
          </div>

          <div className="flex items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={() => setActiveModule(activeModule === 'upload' ? 'inference' : 'upload')}
              className="px-3.5 py-1.5 text-[12.5px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] rounded-md whitespace-nowrap shrink-0 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0B5C6E]"
            >
              {activeModule === 'upload' ? 'View Inference' : 'Upload FASTA'}
            </button>
          </div>
        </header>

        <main className="flex-1 px-4 sm:px-6 lg:px-8 py-6 md:py-8 max-w-[1280px] w-full mx-auto">
          {activeModule === 'upload' && (
            <GenomeUploadView
              genome={genome}
              uploadError={uploadError}
              onLoadFasta={handleLoadFasta}
              onLoadFixture={handleLoadFixture}
              onNavigate={setActiveModule}
            />
          )}
          {activeModule === 'preprocess' && (
            <PreprocessingView
              genome={genome}
              backendHealth={backendHealth}
              backendPreprocess={backendPreprocess}
              backendBusy={backendBusy}
              backendError={backendActionError}
              onRunBackendPreprocess={handleRunBackendPreprocess}
              onLoadFixture={handleLoadFixture}
              onNavigate={setActiveModule}
            />
          )}
          {activeModule === 'inference' && (
            <InferenceView
              genome={genome}
              results={antibioticResults}
              abstainThreshold={abstainThreshold}
              onChangeAbstainThreshold={setAbstainThreshold}
              backendHealth={backendHealth}
              backendInferenceActive={Boolean(backendInference)}
              backendRunId={backendInference?.modelRunId ?? null}
              backendBusy={backendBusy}
              backendError={backendActionError}
              onRunBackendInference={handleRunBackendInference}
              onLoadFixture={handleLoadFixture}
              onOpenBackendModal={() => setBackendModalOpen(true)}
              onNavigate={setActiveModule}
            />
          )}
          {activeModule === 'xai' && (
            <ExplainableAiView
              genome={genome}
              backendDeterminants={
                backendPreprocess?.determinants ??
                backendInference?.predictions.flatMap((p) => p.determinants) ??
                null
              }
              backendInference={backendInference}
            />
          )}
          {activeModule === 'datasets' && <DatasetManagerView />}
          {activeModule === 'training' && (
            <ModelTrainingView
              backendHealth={backendHealth}
              onSaveExperiment={handleSaveExperiment}
              onOpenBackendModal={() => setBackendModalOpen(true)}
            />
          )}
          {activeModule === 'dashboard' && (
            <ResearchDashboardView
              evaluationBundle={evaluationBundle}
              onImportBundle={setEvaluationBundle}
              backendReachable={Boolean(backendHealth?.reachable)}
              onFetchFromBackend={handleFetchBackendBenchmarks}
            />
          )}
          {activeModule === 'experiments' && (
            <ExperimentsView
              experiments={experiments}
              onDelete={handleDeleteExperiment}
              onUpdateStatus={handleUpdateExperimentStatus}
              onNavigate={setActiveModule}
            />
          )}
        </main>

        <footer className="mt-auto border-t border-[#D8E0E8] bg-white px-4 sm:px-6 lg:px-8 py-4 text-[12px] text-[#526071] flex flex-wrap items-center justify-between gap-2">
          <span>GonoAMR Hybrid · Research Prototype for Neisseria gonorrhoeae AMR Prediction</span>
          <span>Does not replace laboratory susceptibility testing or clinical decision-making.</span>
        </footer>
      </div>

      <BackendModal
        open={backendModalOpen}
        onClose={() => setBackendModalOpen(false)}
        health={backendHealth}
        checking={checkingBackend}
        onRefresh={checkBackendStatus}
      />
    </div>
  );
}
