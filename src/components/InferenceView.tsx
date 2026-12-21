import { Download, Network, Play } from 'lucide-react';
import type { AntibioticResult, BackendHealthStatus, GenomeAnalysis, ModuleKey } from '../types/amr';
import {
  downloadResearchPdf,
  downloadTextFile,
  generateResearchCsv,
} from '../utils/reports';
import { ModuleHeader } from './ModuleHeader';

interface InferenceViewProps {
  genome: GenomeAnalysis | null;
  results: AntibioticResult[];
  abstainThreshold: number;
  onChangeAbstainThreshold: (val: number) => void;
  backendHealth: BackendHealthStatus | null;
  backendInferenceActive: boolean;
  backendRunId: string | null;
  backendBusy: boolean;
  backendError: string | null;
  onRunBackendInference: () => void;
  onLoadFixture: () => void;
  onOpenBackendModal: () => void;
  onNavigate: (module: ModuleKey) => void;
}

export function InferenceView({
  genome,
  results,
  abstainThreshold,
  onChangeAbstainThreshold,
  backendHealth,
  backendInferenceActive,
  backendRunId,
  backendBusy,
  backendError,
  onRunBackendInference,
  onLoadFixture,
  onOpenBackendModal,
  onNavigate,
}: InferenceViewProps) {
  if (!genome) {
    return (
      <div className="space-y-6">
        <ModuleHeader
          title="03. Multi-Antibiotic Model Inference"
          description="Receive calibrated Resistant / Susceptible predictions, uncertainty flags, 5-model comparisons, and downloadable PDF/CSV research reports for ceftriaxone, azithromycin, and ciprofloxacin."
          capabilityTier="hybrid"
          capabilityDetail="Report & schema functional · ML scoring requires trained FastAPI checkpoint"
        />
        <div className="bg-white border border-[#D8E0E8] rounded-lg p-10 text-center">
          <h2 className="text-[17px] font-semibold text-[#0F172A]">Upload a genome to run inference</h2>
          <p className="mt-1.5 text-[13.5px] text-[#526071] max-w-md mx-auto">
            No FASTA file is currently loaded. Upload an assembly or load the synthetic parser fixture to inspect the inference output schema and generate a report.
          </p>
          <div className="mt-5 flex flex-wrap justify-center gap-3">
            <button
              type="button"
              onClick={() => onNavigate('upload')}
              className="px-4 py-2 text-[13px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] rounded-md"
            >
              Upload FASTA
            </button>
            <button
              type="button"
              onClick={onLoadFixture}
              className="px-4 py-2 text-[13px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md"
            >
              Load Test Fixture
            </button>
          </div>
        </div>
      </div>
    );
  }

  const anyCheckpointReady = Boolean(
    backendHealth?.reachable &&
      backendHealth?.checkpointMetadataAvailable &&
      Object.values(backendHealth.trainedModels || {}).some(Boolean)
  );

  const callColor = (call: AntibioticResult['call']) => {
    if (call === 'Resistant') return 'text-[#B42318]';
    if (call === 'Susceptible') return 'text-[#067647]';
    return 'text-[#B54708]';
  };

  const barColor = (call: AntibioticResult['call']) => {
    if (call === 'Resistant') return 'bg-[#B42318]';
    if (call === 'Susceptible') return 'bg-[#067647]';
    return 'bg-[#B54708]';
  };

  const handleExportCsv = () => {
    const csv = generateResearchCsv(genome, results);
    downloadTextFile(`gonoamr_report_${genome.sha256Prefix}.csv`, csv, 'text/csv');
  };

  const handleExportPdf = () => {
    downloadResearchPdf(genome, results);
  };

  return (
    <div className="space-y-8">
      <ModuleHeader
        title="03. Multi-Antibiotic Model Inference & Research Report"
        description={
          backendInferenceActive
            ? `Evaluated isolate: ${genome.fileName}. Showing live calibrated predictions returned by the connected Python FastAPI backend${backendRunId ? ` (run ${backendRunId})` : ''}.`
            : `Evaluated isolate: ${genome.fileName}. Because no trained PyTorch / PyG / baseline checkpoint is currently connected, ML probability slots remain honestly uncomputed — zero fabricated probabilities are shown.`
        }
        capabilityTier="hybrid"
        capabilityDetail={
          backendInferenceActive
            ? 'Live FastAPI checkpoint active · PDF/CSV export functional'
            : 'PDF/CSV export functional · Calibrated ML scoring requires Python FastAPI'
        }
      />

      {/* Explicit Scientific Honesty / Live Checkpoint Banner */}
      {backendInferenceActive ? (
        <div className="p-4 rounded-lg border border-[#ABEFC6] bg-[#ECFDF3] flex flex-wrap items-center justify-between gap-4">
          <div className="text-[13px] text-[#065F46] max-w-3xl leading-relaxed">
            <strong className="font-semibold">Live backend predictions loaded.</strong>{' '}
            {backendRunId ? (
              <>
                Checkpoint run <span className="font-mono font-medium">{backendRunId}</span> scored this FASTA sequence.{' '}
              </>
            ) : (
              'Connected FastAPI checkpoints scored this FASTA sequence. '
            )}
            Outputs remain research estimates and do not replace laboratory AST confirmation.
          </div>
          <div className="flex flex-wrap items-center gap-2.5 max-w-full">
            <button
              type="button"
              onClick={onRunBackendInference}
              disabled={!anyCheckpointReady || backendBusy}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[12.5px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] disabled:opacity-50 rounded-md whitespace-nowrap"
            >
              <Play className="w-3.5 h-3.5" aria-hidden="true" />
              {backendBusy ? 'Running...' : 'Re-run Backend Inference'}
            </button>
            <button
              type="button"
              onClick={onOpenBackendModal}
              className="px-3.5 py-2 text-[12.5px] font-medium text-[#065F46] bg-white border border-[#ABEFC6] hover:bg-[#D1FADF]/40 rounded-md whitespace-nowrap"
            >
              Backend Status
            </button>
          </div>
        </div>
      ) : (
        <div className="p-4 rounded-lg border border-[#F5D0A9] bg-[#FFFAEB] flex flex-wrap items-center justify-between gap-4">
          <div className="text-[13px] text-[#7A2E0E] max-w-3xl leading-relaxed">
            <strong className="font-semibold">No trained ML checkpoint connected.</strong>{' '}
            {backendHealth?.reachable
              ? 'FastAPI responded, but checkpoints or feature_schema.json are missing in ./checkpoints.'
              : 'The Python FastAPI backend is offline.'}{' '}
            Matched determinants below reflect transparent preview screening only — do not interpret them as calibrated Resistance/Susceptibility predictions. Always confirm by laboratory AST.
          </div>
          <div className="flex flex-wrap items-center gap-2.5 max-w-full">
            <button
              type="button"
              onClick={onRunBackendInference}
              disabled={!anyCheckpointReady || backendBusy}
              title={
                anyCheckpointReady
                  ? 'Run trained FastAPI models on this FASTA sequence'
                  : 'Connect a Python backend with trained checkpoints to enable live inference'
              }
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[12.5px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] disabled:opacity-50 disabled:cursor-not-allowed rounded-md whitespace-nowrap"
            >
              <Play className="w-3.5 h-3.5" aria-hidden="true" />
              {backendBusy ? 'Running...' : 'Run Live Backend Inference'}
            </button>
            <button
              type="button"
              onClick={onOpenBackendModal}
              className="px-3.5 py-2 text-[12.5px] font-medium text-[#7A2E0E] bg-white border border-[#EAB308]/50 hover:bg-[#FEF3C7] rounded-md whitespace-nowrap"
            >
              Configure Python Backend
            </button>
          </div>
        </div>
      )}

      {backendError && (
        <div role="alert" className="p-3.5 rounded-md border border-[#FECDCA] bg-[#FEF3F2] text-[13px] text-[#B42318]">
          {backendError}
        </div>
      )}

      {/* Controls & export bar */}
      <div className="flex flex-wrap items-center justify-between gap-4 bg-white border border-[#D8E0E8] rounded-lg p-4">
        <div className="flex flex-wrap items-center gap-4">
          <label htmlFor="abstain-slider" className="text-[13px] font-medium text-[#0F172A] whitespace-nowrap">
            Abstain threshold (low-confidence gate)
          </label>
          <input
            id="abstain-slider"
            type="range"
            min={0.5}
            max={0.9}
            step={0.05}
            value={abstainThreshold}
            onChange={(e) => onChangeAbstainThreshold(Number(e.target.value))}
            className="w-36 accent-[#0B5C6E]"
          />
          <span className="font-mono text-[13px] font-semibold text-[#0B5C6E] tabular-nums">
            {abstainThreshold.toFixed(2)}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => onNavigate('xai')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[12.5px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md"
          >
            <Network className="w-3.5 h-3.5" aria-hidden="true" />
            Inspect Evidence Graph
          </button>
          <button
            type="button"
            onClick={handleExportCsv}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[12.5px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            Download CSV
          </button>
          <button
            type="button"
            onClick={handleExportPdf}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-[12.5px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] rounded-md"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            Download PDF Report
          </button>
        </div>
      </div>

      {/* 3 Antibiotic Output Cards */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-stretch">
        {results.map((res) => (
          <article
            key={res.antibiotic}
            className="bg-white border border-[#D8E0E8] rounded-lg p-5 flex flex-col justify-between gap-5"
          >
            <div>
              <div className="flex items-baseline justify-between gap-2 pb-3 border-b border-[#E2E8F0]">
                <div>
                  <div className="text-[11.5px] font-mono text-[#526071]">
                    {res.code} · {res.classLabel}
                  </div>
                  <h2 className="text-[20px] font-semibold text-[#0F172A] mt-0.5">{res.label}</h2>
                </div>
                <span className={`font-mono text-[12px] font-semibold whitespace-nowrap ${callColor(res.call)}`}>
                  {res.call}
                </span>
              </div>

              <div className="mt-4">
                <div className="flex items-baseline justify-between text-[12.5px]">
                  <span className="text-[#526071]">Calibrated probability</span>
                  <span className="font-mono font-semibold text-[#0F172A] tabular-nums">
                    {res.calibratedProbability !== null
                      ? `${(res.calibratedProbability * 100).toFixed(1)}%`
                      : 'Not computed'}
                  </span>
                </div>
                {/* Honest probability axis (empty when uncomputed) */}
                <div className="mt-2 relative h-2.5 bg-[#EEF2F6] rounded-full overflow-hidden">
                  {res.calibratedProbability !== null && (
                    <div
                      className={`h-full rounded-full transition-all ${barColor(res.call)}`}
                      style={{ width: `${Math.min(100, Math.max(0, res.calibratedProbability * 100))}%` }}
                    />
                  )}
                  <div
                    className="absolute top-0 bottom-0 w-px bg-[#B54708]"
                    style={{ left: `${abstainThreshold * 100}%` }}
                    title={`Abstain threshold: ${abstainThreshold.toFixed(2)}`}
                  />
                </div>
                <div className="mt-1 flex justify-between text-[11px] font-mono text-[#526071] tabular-nums">
                  <span>0.0 (S)</span>
                  <span>Gate {abstainThreshold.toFixed(2)}</span>
                  <span>1.0 (R)</span>
                </div>
              </div>

              <div className="mt-4 text-[12.5px] text-[#334155]">
                <div className="font-medium text-[#0F172A] mb-1">
                  {backendInferenceActive ? 'AMRFinderPlus markers' : 'Screened markers'} ({res.matchedDeterminants.length})
                </div>
                {res.matchedDeterminants.length === 0 ? (
                  <p className="text-[#526071]">
                    {backendInferenceActive ? 'No markers linked to this drug.' : 'None matched in preview screen.'}
                  </p>
                ) : (
                  <ul className="space-y-1 font-mono text-[12px]">
                    {res.matchedDeterminants.map((d) => (
                      <li key={d.id} className="text-[#0F172A]">
                        {d.gene} <span className="text-[#526071]">· {d.variant}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>

            <div className="pt-3 border-t border-[#E2E8F0] space-y-1.5">
              <div
                className={`text-[12px] font-medium ${
                  res.lowConfidence ? 'text-[#B54708]' : 'text-[#067647]'
                }`}
              >
                {res.lowConfidence
                  ? res.lowConfidenceMessage || 'Low confidence: confirm by laboratory testing'
                  : 'Confident prediction (above abstain gate)'}
              </div>
              <p className="text-[11.5px] text-[#526071] leading-snug">{res.breakpointNote}</p>
            </div>
          </article>
        ))}
      </div>

      {/* Side-by-side 5-model comparison table */}
      <section className="bg-white border border-[#D8E0E8] rounded-lg overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[#D8E0E8] flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">
            Transformer vs GNN vs Hybrid vs Baselines (Per-Antibiotic Comparison)
          </h2>
          <span className="text-[12px] font-mono text-[#526071]">
            Abstain threshold: {abstainThreshold.toFixed(2)}
          </span>
        </div>
        <div className="overflow-x-auto scientific-scroll">
          <table className="w-full text-left border-collapse text-[13px]">
            <thead>
              <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                <th className="py-2.5 px-4 font-medium">Antibiotic</th>
                <th className="py-2.5 px-4 font-medium">Model</th>
                <th className="py-2.5 px-4 font-medium">Prediction Call</th>
                <th className="py-2.5 px-4 font-medium text-right">Calibrated Prob.</th>
                <th className="py-2.5 px-4 font-medium">Uncertainty</th>
                <th className="py-2.5 px-4 font-medium">Runtime Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {results.flatMap((res) =>
                res.modelComparison.map((m, idx) => (
                  <tr key={`${res.antibiotic}_${m.modelId}`} className="hover:bg-[#F8FAFC]">
                    <td className="py-2 px-4 font-medium text-[#0F172A] whitespace-nowrap">
                      {idx === 0 ? res.label : <span className="text-[#94A3B8]">〃</span>}
                    </td>
                    <td className="py-2 px-4 text-[#0F172A] whitespace-nowrap">
                      {m.modelId === 'hybrid' ? <strong>{m.modelName}</strong> : m.modelName}
                    </td>
                    <td className={`py-2 px-4 font-mono text-[12px] font-semibold whitespace-nowrap ${callColor(m.call)}`}>
                      {m.call}
                    </td>
                    <td className="py-2 px-4 font-mono text-[12px] text-right tabular-nums text-[#526071] whitespace-nowrap">
                      {m.calibratedProbability !== null
                        ? `${(m.calibratedProbability * 100).toFixed(1)}%`
                        : '—'}
                    </td>
                    <td className="py-2 px-4 text-[12px] text-[#526071] whitespace-nowrap">
                      {m.lowConfidence ? 'Flagged (confirm AST)' : 'Confident'}
                    </td>
                    <td className="py-2 px-4 text-[12px] text-[#526071] whitespace-nowrap">
                      {m.status === 'ml_predicted' ? (
                        <span className="text-[#067647] font-medium">Live checkpoint</span>
                      ) : (
                        'Awaiting FastAPI checkpoint'
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      <p className="text-[12px] text-[#526071]">
        Research prototype disclaimer: this platform does not replace laboratory susceptibility testing or clinical decision-making.
      </p>
    </div>
  );
}
