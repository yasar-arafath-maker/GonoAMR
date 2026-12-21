import { useState } from 'react';
import { Download, Plus, Trash2 } from 'lucide-react';
import type { ExperimentRecord, ModuleKey, SplitType } from '../types/amr';
import { downloadTextFile } from '../utils/reports';
import { ModuleHeader } from './ModuleHeader';

interface ExperimentsViewProps {
  experiments: ExperimentRecord[];
  onDelete: (id: string) => void;
  onUpdateStatus: (id: string, status: ExperimentRecord['status']) => void;
  onNavigate: (module: ModuleKey) => void;
}

export function ExperimentsView({
  experiments,
  onDelete,
  onUpdateStatus,
  onNavigate,
}: ExperimentsViewProps) {
  const [splitFilter, setSplitFilter] = useState<'all' | SplitType>('all');
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const filtered = experiments.filter((e) => splitFilter === 'all' || e.splitType === splitFilter);
  const selected = experiments.find((e) => e.id === selectedId) || null;

  const exportExperiment = (exp: ExperimentRecord) => {
    downloadTextFile(
      `${exp.name.toLowerCase().replace(/[^a-z0-9_-]/g, '_')}_experiment.json`,
      JSON.stringify(exp, null, 2),
      'application/json'
    );
  };

  return (
    <div className="space-y-8">
      <ModuleHeader
        title="08. Experiment Management & Registry"
        description="Track experiment hypotheses, split strategies, graph construction modes, and exported configurations locally in your browser. Completed metrics are recorded only after real backend execution or evaluation JSON import."
        capabilityTier="functional"
        capabilityDetail="Persisted locally · Links to Python train.py configs"
      />

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-1 p-1 bg-[#EEF2F6] rounded-md" role="group" aria-label="Filter experiments by split type">
          {(
            [
              { id: 'all', label: 'All Splits' },
              { id: 'lineage_held_out', label: 'Lineage-Held-Out' },
              { id: 'temporal', label: 'Temporal' },
              { id: 'random', label: 'Random' },
            ] as const
          ).map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setSplitFilter(opt.id)}
              className={`px-3 py-1.5 text-[12px] font-medium rounded whitespace-nowrap transition-colors ${
                splitFilter === opt.id
                  ? 'bg-white text-[#0F172A] shadow-sm'
                  : 'text-[#526071] hover:text-[#0F172A]'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={() => onNavigate('training')}
          className="inline-flex items-center gap-1.5 px-4 py-2 text-[13px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] rounded-md"
        >
          <Plus className="w-4 h-4" aria-hidden="true" />
          New Experiment Config
        </button>
      </div>

      {filtered.length === 0 ? (
        <div className="bg-white border border-[#D8E0E8] rounded-lg p-10 text-center">
          <h2 className="text-[16px] font-semibold text-[#0F172A]">No matching experiments</h2>
          <p className="mt-1 text-[13.5px] text-[#526071]">
            Configure and save an experiment in the Model Training studio to track reproducible runs here.
          </p>
        </div>
      ) : (
        <div className="bg-white border border-[#D8E0E8] rounded-lg overflow-hidden">
          <div className="overflow-x-auto scientific-scroll">
            <table className="w-full text-left border-collapse text-[13px]">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                  <th className="py-2.5 px-4 font-medium whitespace-nowrap">Experiment</th>
                  <th className="py-2.5 px-4 font-medium whitespace-nowrap">Split</th>
                  <th className="py-2.5 px-4 font-medium whitespace-nowrap">Graph Mode</th>
                  <th className="py-2.5 px-4 font-medium whitespace-nowrap">GNN</th>
                  <th className="py-2.5 px-4 font-medium whitespace-nowrap">Status</th>
                  <th className="py-2.5 px-4 font-medium text-right whitespace-nowrap">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {filtered.map((exp) => (
                  <tr key={exp.id} className="hover:bg-[#F8FAFC]">
                    <td className="py-2.5 px-4">
                      <button
                        type="button"
                        onClick={() => setSelectedId(exp.id === selectedId ? null : exp.id)}
                        className="font-medium text-[#0B5C6E] hover:underline text-left"
                      >
                        {exp.name}
                      </button>
                      <div className="text-[11.5px] text-[#526071] font-mono">
                        Seed {exp.hyperparameters.randomSeed} · {exp.createdAt.slice(0, 10)}
                      </div>
                    </td>
                    <td className="py-2.5 px-4 text-[#334155] whitespace-nowrap">
                      {exp.splitType.replace(/_/g, ' ')}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[12px] text-[#334155] whitespace-nowrap">
                      {exp.graphMode}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[12px] text-[#334155] whitespace-nowrap">
                      {exp.modelsIncluded.includes('gnn') || exp.modelsIncluded.includes('hybrid')
                        ? `${exp.hyperparameters.gnnArch} (${exp.hyperparameters.gnnLayers}L)`
                        : '—'}
                    </td>
                    <td className="py-2.5 px-4 whitespace-nowrap">
                      <select
                        aria-label={`Status for ${exp.name}`}
                        value={exp.status}
                        onChange={(e) =>
                          onUpdateStatus(exp.id, e.target.value as ExperimentRecord['status'])
                        }
                        className="px-2 py-1 text-[12px] border border-[#D8E0E8] rounded bg-white text-[#0F172A]"
                      >
                        <option value="draft">Draft</option>
                        <option value="config_exported">Config exported</option>
                        <option value="awaiting_backend">Awaiting backend</option>
                        <option value="completed">Completed (verified)</option>
                      </select>
                    </td>
                    <td className="py-2.5 px-4 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => exportExperiment(exp)}
                          aria-label={`Export ${exp.name}`}
                          className="p-1.5 rounded border border-[#D8E0E8] hover:bg-[#EEF2F6] text-[#334155]"
                        >
                          <Download className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            if (selectedId === exp.id) setSelectedId(null);
                            onDelete(exp.id);
                          }}
                          aria-label={`Delete ${exp.name}`}
                          className="p-1.5 rounded border border-[#D8E0E8] hover:bg-[#FEF3F2] text-[#B42318]"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {selected && (
        <section className="bg-white border border-[#D8E0E8] rounded-lg p-5 space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2 border-b border-[#E2E8F0]">
            <h2 className="text-[16px] font-semibold text-[#0F172A]">{selected.name}</h2>
            <span className="text-[12px] font-mono text-[#526071]">{selected.datasetReference}</span>
          </div>
          <p className="text-[13.5px] text-[#334155]">{selected.hypothesis}</p>
          <pre className="p-3.5 rounded-md bg-[#F8FAFC] border border-[#E2E8F0] font-mono text-[12px] text-[#0F172A] overflow-x-auto">
            {JSON.stringify(selected.hyperparameters, null, 2)}
          </pre>
        </section>
      )}
    </div>
  );
}
