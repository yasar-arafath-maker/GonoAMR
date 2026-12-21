import { useRef, useState } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Download, RefreshCw, Upload } from 'lucide-react';
import { LITERATURE_REVIEW, METHODOLOGY_TIMELINE } from '../data/proposalData';
import type {
  AntibioticId,
  ImportedEvaluationBundle,
  ModelId,
  SplitType,
} from '../types/amr';
import { downloadTextFile } from '../utils/reports';
import { EMPTY_EVALUATION_SCHEMA } from '../utils/testFixtures';
import { ModuleHeader } from './ModuleHeader';

interface ResearchDashboardViewProps {
  evaluationBundle: ImportedEvaluationBundle | null;
  onImportBundle: (bundle: ImportedEvaluationBundle | null) => void;
  backendReachable: boolean;
  onFetchFromBackend: () => Promise<string | null>;
}

const MODEL_ORDER: Array<{ id: ModelId; label: string }> = [
  { id: 'rf', label: 'Random Forest' },
  { id: 'xgboost', label: 'XGBoost' },
  { id: 'transformer', label: 'Transformer-only' },
  { id: 'gnn', label: 'GNN-only' },
  { id: 'hybrid', label: 'Hybrid Fusion' },
];

export function ResearchDashboardView({
  evaluationBundle,
  onImportBundle,
  backendReachable,
  onFetchFromBackend,
}: ResearchDashboardViewProps) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [selectedDrug, setSelectedDrug] = useState<AntibioticId>('ceftriaxone');
  const [selectedSplit, setSelectedSplit] = useState<SplitType>('lineage_held_out');
  const [importError, setImportError] = useState<string | null>(null);
  const [fetchingBackend, setFetchingBackend] = useState(false);

  const handleFetchBackend = async () => {
    setFetchingBackend(true);
    setImportError(null);
    const err = await onFetchFromBackend();
    if (err) setImportError(err);
    setFetchingBackend(false);
  };

  const handleImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const parsed = JSON.parse(await file.text()) as ImportedEvaluationBundle;
      if (!parsed || !Array.isArray(parsed.metrics)) {
        setImportError('Invalid evaluation JSON: expected object with a "metrics" array.');
        return;
      }
      setImportError(null);
      onImportBundle(parsed);
    } catch {
      setImportError('Could not parse JSON file. Ensure it matches evaluation_bundle.json schema.');
    }
    e.target.value = '';
  };

  const getMetric = (modelId: ModelId) =>
    evaluationBundle?.metrics.find(
      (m) =>
        m.modelId === modelId &&
        m.antibiotic === selectedDrug &&
        m.splitType === selectedSplit
    );

  const activeRoc = evaluationBundle?.rocCurves?.filter(
    (c) => c.antibiotic === selectedDrug && c.splitType === selectedSplit
  );

  // Merge ROC points for plotting
  const rocSeriesData = (() => {
    if (!activeRoc || activeRoc.length === 0) return [];
    const basePoints = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0];
    return basePoints.map((fpr) => {
      const row: Record<string, number> = { fpr, random: fpr };
      for (const curve of activeRoc) {
        const closest = curve.points.reduce(
          (best, pt) => (Math.abs(pt.fpr - fpr) < Math.abs(best.fpr - fpr) ? pt : best),
          curve.points[0]
        );
        if (closest) row[curve.modelId] = Number(closest.tpr.toFixed(4));
      }
      return row;
    });
  })();

  const activeCalibration = evaluationBundle?.calibrationCurves?.find(
    (c) => c.antibiotic === selectedDrug && c.splitType === selectedSplit
  );

  return (
    <div className="space-y-8">
      <ModuleHeader
        title="07. Research Dashboard & Benchmark Evaluation"
        description="Research question: Does combining contextual (Transformer) and relational (GNN) learning improve generalisation to unseen lineages and years in genomic AMR prediction? Cells remain Pending until real evaluation JSON from backend/app/train.py is imported."
        capabilityTier="hybrid"
        capabilityDetail="Proposal workspace & JSON evaluation importer active · Zero fabricated metrics"
      />

      {/* Evaluation import bar */}
      <div className="bg-white border border-[#D8E0E8] rounded-lg p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="text-[13px] text-[#334155]">
          {evaluationBundle ? (
            <span>
              Loaded bundle: <strong className="text-[#0F172A]">{evaluationBundle.datasetName}</strong>
              {' · '}Run <span className="font-mono">{evaluationBundle.backendRunId}</span>
            </span>
          ) : (
            <span>
              No evaluation bundle loaded yet — showing clean <span className="font-mono text-[#B54708]">Pending</span> benchmark table.
            </span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <input
            ref={fileRef}
            type="file"
            accept=".json"
            onChange={handleImport}
            className="sr-only"
            id="evaluation-json-input"
          />
          <button
            type="button"
            onClick={handleFetchBackend}
            disabled={!backendReachable || fetchingBackend}
            title={
              backendReachable
                ? 'Fetch latest evaluation JSON from /api/backend/benchmarks'
                : 'Connect Python FastAPI backend to fetch evaluations directly'
            }
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[12.5px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] disabled:opacity-50 disabled:cursor-not-allowed rounded-md whitespace-nowrap"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${fetchingBackend ? 'animate-spin' : ''}`} aria-hidden="true" />
            {fetchingBackend ? 'Fetching...' : 'Fetch from Backend'}
          </button>
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-[12.5px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] rounded-md whitespace-nowrap"
          >
            <Upload className="w-3.5 h-3.5" aria-hidden="true" />
            Import Evaluation JSON
          </button>
          <button
            type="button"
            onClick={() =>
              downloadTextFile(
                'evaluation_bundle_schema.json',
                JSON.stringify(EMPTY_EVALUATION_SCHEMA, null, 2),
                'application/json'
              )
            }
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[12.5px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            Download Schema
          </button>
          {evaluationBundle && (
            <button
              type="button"
              onClick={() => onImportBundle(null)}
              className="px-3 py-2 text-[12.5px] font-medium text-[#B42318] hover:underline"
            >
              Clear
            </button>
          )}
        </div>
      </div>

      {importError && (
        <div role="alert" className="p-3.5 rounded-md border border-[#FECDCA] bg-[#FEF3F2] text-[13px] text-[#B42318]">
          {importError}
        </div>
      )}

      {/* Filter controls */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-1 p-1 bg-[#EEF2F6] rounded-md" role="group" aria-label="Select antibiotic for benchmark">
          {(['ceftriaxone', 'azithromycin', 'ciprofloxacin'] as const).map((drug) => (
            <button
              key={drug}
              type="button"
              onClick={() => setSelectedDrug(drug)}
              className={`px-3.5 py-1.5 text-[12.5px] font-medium rounded capitalize transition-colors ${
                selectedDrug === drug
                  ? 'bg-white text-[#0F172A] shadow-sm'
                  : 'text-[#526071] hover:text-[#0F172A]'
              }`}
            >
              {drug}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1 p-1 bg-[#EEF2F6] rounded-md" role="group" aria-label="Select split strategy for benchmark">
          {(
            [
              { id: 'random', label: 'Random Split' },
              { id: 'lineage_held_out', label: 'Lineage-Held-Out' },
              { id: 'temporal', label: 'Temporal Split' },
            ] as const
          ).map((sp) => (
            <button
              key={sp.id}
              type="button"
              onClick={() => setSelectedSplit(sp.id)}
              className={`px-3.5 py-1.5 text-[12.5px] font-medium rounded whitespace-nowrap transition-colors ${
                selectedSplit === sp.id
                  ? 'bg-white text-[#0F172A] shadow-sm'
                  : 'text-[#526071] hover:text-[#0F172A]'
              }`}
            >
              {sp.label}
            </button>
          ))}
        </div>
      </div>

      {/* 5-Model Ablation Matrix */}
      <section className="bg-white border border-[#D8E0E8] rounded-lg overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[#D8E0E8] flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-[15px] font-semibold text-[#0F172A] capitalize">
            Ablation Table: {selectedDrug} · {selectedSplit.replace(/_/g, ' ')}
          </h2>
          <span className="text-[12px] text-[#526071] font-mono">
            Metrics: ROC-AUC · PR-AUC · F1 · Precision · Recall · Accuracy · ECE
          </span>
        </div>
        <div className="overflow-x-auto scientific-scroll">
          <table className="w-full text-left border-collapse text-[13px]">
            <thead>
              <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                <th className="py-2.5 px-4 font-medium">Model</th>
                <th className="py-2.5 px-4 font-medium text-right whitespace-nowrap">ROC-AUC</th>
                <th className="py-2.5 px-4 font-medium text-right whitespace-nowrap">PR-AUC</th>
                <th className="py-2.5 px-4 font-medium text-right whitespace-nowrap">F1 Score</th>
                <th className="py-2.5 px-4 font-medium text-right whitespace-nowrap">Precision</th>
                <th className="py-2.5 px-4 font-medium text-right whitespace-nowrap">Recall</th>
                <th className="py-2.5 px-4 font-medium text-right whitespace-nowrap">Accuracy</th>
                <th className="py-2.5 px-4 font-medium text-right whitespace-nowrap">ECE</th>
                <th className="py-2.5 px-4 font-medium text-right whitespace-nowrap">n (Test)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {MODEL_ORDER.map(({ id, label }) => {
                const m = getMetric(id);
                const fmt = (v: number | null | undefined) =>
                  typeof v === 'number' ? v.toFixed(3) : 'Pending';
                return (
                  <tr key={id} className="hover:bg-[#F8FAFC]">
                    <td className="py-2.5 px-4 font-medium text-[#0F172A] whitespace-nowrap">{label}</td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums text-[#334155]">
                      {fmt(m?.rocAuc)}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums text-[#334155]">
                      {fmt(m?.prAuc)}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums text-[#334155]">
                      {fmt(m?.f1Score)}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums text-[#334155]">
                      {fmt(m?.precision)}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums text-[#334155]">
                      {fmt(m?.recall)}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums text-[#334155]">
                      {fmt(m?.accuracy)}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums text-[#334155]">
                      {fmt(m?.ece)}
                    </td>
                    <td className="py-2.5 px-4 text-right font-mono tabular-nums text-[#526071]">
                      {m?.nTest ?? '—'}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* ROC & Calibration Curves */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-stretch">
        <section className="bg-white border border-[#D8E0E8] rounded-lg p-5 flex flex-col">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">ROC Curves</h2>
          <p className="text-[12.5px] text-[#526071] mt-0.5 mb-4">
            False positive rate vs true positive rate across models.
          </p>
          {rocSeriesData.length > 0 ? (
            <div className="h-[250px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={rocSeriesData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="fpr" type="number" domain={[0, 1]} tick={{ fontSize: 11 }} />
                  <YAxis domain={[0, 1]} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Line type="linear" dataKey="random" stroke="#94A3B8" strokeDasharray="4 4" dot={false} name="Chance" />
                  <Line type="monotone" dataKey="rf" stroke="#64748B" dot={false} strokeWidth={1.8} name="RF" />
                  <Line type="monotone" dataKey="xgboost" stroke="#B54708" dot={false} strokeWidth={1.8} name="XGBoost" />
                  <Line type="monotone" dataKey="transformer" stroke="#2563EB" dot={false} strokeWidth={1.8} name="Transformer" />
                  <Line type="monotone" dataKey="gnn" stroke="#067647" dot={false} strokeWidth={1.8} name="GNN" />
                  <Line type="monotone" dataKey="hybrid" stroke="#0B5C6E" dot={false} strokeWidth={2.5} name="Hybrid" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="flex-1 min-h-[220px] flex items-center justify-center border border-dashed border-[#D8E0E8] rounded-md bg-[#F8FAFC] p-6 text-center text-[13px] text-[#526071]">
              Awaiting real ROC coordinates from <code className="font-mono text-[#0F172A] mx-1">evaluation_bundle.json</code>.
            </div>
          )}
        </section>

        <section className="bg-white border border-[#D8E0E8] rounded-lg p-5 flex flex-col">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">Calibration Reliability Diagram</h2>
          <p className="text-[12.5px] text-[#526071] mt-0.5 mb-4">
            Empirical accuracy vs mean calibrated predicted confidence (lower ECE is better).
          </p>
          {activeCalibration && activeCalibration.bins.length > 0 ? (
            <div className="h-[250px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={activeCalibration.bins}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="avgConfidence" type="number" domain={[0, 1]} tick={{ fontSize: 11 }} />
                  <YAxis domain={[0, 1]} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Line type="monotone" dataKey="empiricalAccuracy" stroke="#0B5C6E" strokeWidth={2.4} name="Empirical Acc." />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="flex-1 min-h-[220px] flex items-center justify-center border border-dashed border-[#D8E0E8] rounded-md bg-[#F8FAFC] p-6 text-center text-[13px] text-[#526071]">
              Awaiting temperature-scaling calibration bins from <code className="font-mono text-[#0F172A] mx-1">evaluation_bundle.json</code>.
            </div>
          )}
        </section>
      </div>

      {/* Proposal Literature Review */}
      <section className="bg-white border border-[#D8E0E8] rounded-lg overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[#D8E0E8]">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">Literature Review (Project Proposal)</h2>
        </div>
        <div className="overflow-x-auto scientific-scroll">
          <table className="w-full text-left border-collapse text-[13px]">
            <thead>
              <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                <th className="py-2.5 px-4 font-medium w-12">No.</th>
                <th className="py-2.5 px-4 font-medium">Title</th>
                <th className="py-2.5 px-4 font-medium">Year</th>
                <th className="py-2.5 px-4 font-medium">Author</th>
                <th className="py-2.5 px-4 font-medium">Relevance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {LITERATURE_REVIEW.map((lit) => (
                <tr key={lit.no} className="hover:bg-[#F8FAFC]">
                  <td className="py-2.5 px-4 font-mono text-[#526071] tabular-nums">{lit.no}</td>
                  <td className="py-2.5 px-4 font-medium text-[#0F172A] min-w-[260px]">{lit.title}</td>
                  <td className="py-2.5 px-4 font-mono tabular-nums text-[#334155] whitespace-nowrap">{lit.year}</td>
                  <td className="py-2.5 px-4 text-[#334155] whitespace-nowrap">{lit.author}</td>
                  <td className="py-2.5 px-4 text-[#526071] min-w-[220px]">{lit.relevance}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Methodology 15-week Flow */}
      <section className="bg-white border border-[#D8E0E8] rounded-lg overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[#D8E0E8]">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">Methodology & 15-Week Project Flow</h2>
        </div>
        <div className="overflow-x-auto scientific-scroll">
          <table className="w-full text-left border-collapse text-[13px]">
            <thead>
              <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                <th className="py-2 px-4 font-medium w-24">When</th>
                <th className="py-2 px-4 font-medium w-36">Stage</th>
                <th className="py-2 px-4 font-medium">Activities</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {METHODOLOGY_TIMELINE.map((st) => (
                <tr key={st.week + st.stage} className="hover:bg-[#F8FAFC]">
                  <td className="py-2 px-4 font-mono text-[12px] text-[#0B5C6E] whitespace-nowrap">{st.week}</td>
                  <td className="py-2 px-4 font-medium text-[#0F172A] whitespace-nowrap">{st.stage}</td>
                  <td className="py-2 px-4 text-[#334155]">{st.activities}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
