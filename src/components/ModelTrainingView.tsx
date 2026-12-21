import { useState } from 'react';
import { Copy, Download, Save } from 'lucide-react';
import type { BackendHealthStatus, ModelHyperparameters, SplitType } from '../types/amr';
import { downloadTextFile } from '../utils/reports';
import { DEFAULT_HYPERPARAMETERS } from '../utils/testFixtures';
import { ModuleHeader } from './ModuleHeader';

interface ModelTrainingViewProps {
  backendHealth: BackendHealthStatus | null;
  onSaveExperiment: (params: {
    name: string;
    hypothesis: string;
    datasetReference: string;
    hyperparameters: ModelHyperparameters;
  }) => void;
  onOpenBackendModal: () => void;
}

export function ModelTrainingView({
  backendHealth,
  onSaveExperiment,
  onOpenBackendModal,
}: ModelTrainingViewProps) {
  const [hp, setHp] = useState<ModelHyperparameters>(DEFAULT_HYPERPARAMETERS);
  const [expName, setExpName] = useState('Hybrid-GAT-LineageSplit-v1');
  const [hypothesis, setHypothesis] = useState(
    'Fusing curated + training-only co-occurrence GNN representations with contextual Transformer embeddings improves lineage-held-out ROC-AUC and calibration over RF/XGBoost.'
  );
  const [datasetRef, setDatasetRef] = useState('Pathogenwatch N. gonorrhoeae (specify accession)');
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const cliCommand = `python -m app.train --features data/features.csv --metadata data/metadata.csv --config ${expName.toLowerCase().replace(/[^a-z0-9_-]/g, '_')}.json --out runs/${expName.toLowerCase().replace(/[^a-z0-9_-]/g, '_')}`;

  const update = <K extends keyof ModelHyperparameters>(key: K, value: ModelHyperparameters[K]) => {
    setHp((prev) => ({ ...prev, [key]: value }));
    setSavedNotice(null);
  };

  const handleExportJson = () => {
    const filename = `${expName.toLowerCase().replace(/[^a-z0-9_-]/g, '_')}.json`;
    downloadTextFile(filename, JSON.stringify(hp, null, 2), 'application/json');
  };

  const handleCopyCli = async () => {
    try {
      await navigator.clipboard.writeText(cliCommand);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    if (!expName.trim()) return;
    onSaveExperiment({
      name: expName.trim(),
      hypothesis: hypothesis.trim(),
      datasetReference: datasetRef.trim(),
      hyperparameters: hp,
    });
    setSavedNotice(`Saved "${expName.trim()}" to Experiment Registry (status: Awaiting backend).`);
  };

  return (
    <div className="space-y-8">
      <ModuleHeader
        title="06. Model Training & Hyperparameter Studio"
        description="Configure reproducible training specifications for Random Forest, XGBoost, Transformer-only, GNN-only, and Hybrid Fusion models. Export the config JSON and execute training via the Python FastAPI backend."
        capabilityTier="backend_required"
        capabilityDetail="PyTorch & PyG training execute in /backend/app/train.py"
      />

      {/* Honest runtime gate */}
      <div className="p-4 rounded-lg border border-[#F5D0A9] bg-[#FFFAEB] flex flex-wrap items-center justify-between gap-4">
        <div className="text-[13px] text-[#7A2E0E] max-w-3xl">
          <strong className="font-semibold">Training runtime status:</strong>{' '}
          {backendHealth?.reachable && backendHealth?.pytorchAvailable
            ? 'Python FastAPI backend detected. Run CLI training against your real AST cohort to emit checkpoints and evaluation_bundle.json.'
            : 'No PyTorch / PyG GPU training worker connected. This browser workspace generates validated JSON configs and reproducible CLI runs — it never fakes training curves or epochs.'}
        </div>
        <button
          type="button"
          onClick={onOpenBackendModal}
          className="px-3.5 py-2 text-[12.5px] font-medium text-[#7A2E0E] bg-white border border-[#EAB308]/50 hover:bg-[#FEF3C7] rounded-md whitespace-nowrap"
        >
          Backend Setup
        </button>
      </div>

      <form onSubmit={handleSave} className="space-y-6">
        {/* Experiment meta */}
        <section className="bg-white border border-[#D8E0E8] rounded-lg p-5 space-y-4">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">Experiment Metadata</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <label className="block space-y-1">
              <span className="text-[12.5px] font-medium text-[#334155]">Run Name</span>
              <input
                type="text"
                required
                value={expName}
                onChange={(e) => setExpName(e.target.value)}
                className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md text-[13.5px] text-[#0F172A] focus:outline-none focus:ring-2 focus:ring-[#0B5C6E]"
              />
            </label>
            <label className="block space-y-1">
              <span className="text-[12.5px] font-medium text-[#334155]">Dataset Reference</span>
              <input
                type="text"
                value={datasetRef}
                onChange={(e) => setDatasetRef(e.target.value)}
                className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md text-[13.5px] text-[#0F172A] focus:outline-none focus:ring-2 focus:ring-[#0B5C6E]"
              />
            </label>
          </div>
          <label className="block space-y-1">
            <span className="text-[12.5px] font-medium text-[#334155]">Research Hypothesis</span>
            <textarea
              rows={2}
              value={hypothesis}
              onChange={(e) => setHypothesis(e.target.value)}
              className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md text-[13px] text-[#0F172A] focus:outline-none focus:ring-2 focus:ring-[#0B5C6E]"
            />
          </label>
        </section>

        {/* Architecture & Split Configuration Grid */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 items-stretch">
          {/* Split & Baselines */}
          <section className="bg-white border border-[#D8E0E8] rounded-lg p-5 space-y-4">
            <h2 className="text-[14.5px] font-semibold text-[#0F172A] pb-2 border-b border-[#E2E8F0]">
              Splits & Baselines
            </h2>
            <label className="block space-y-1">
              <span className="text-[12px] text-[#526071]">Evaluation Split Strategy</span>
              <select
                value={hp.splitType}
                onChange={(e) => update('splitType', e.target.value as SplitType)}
                className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md text-[13px] bg-white"
              >
                <option value="lineage_held_out">Lineage-Held-Out (Clade / MLST)</option>
                <option value="temporal">Temporal (Future Years Test)</option>
                <option value="random">Random (Reference Only)</option>
              </select>
            </label>
            <label className="block space-y-1">
              <span className="text-[12px] text-[#526071]">Primary Random Seed</span>
              <input
                type="number"
                value={hp.randomSeed}
                onChange={(e) => update('randomSeed', Number(e.target.value) || 42)}
                className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md font-mono text-[13px]"
              />
            </label>
            <label className="block space-y-1">
              <span className="text-[12px] text-[#526071]">RF Estimators</span>
              <input
                type="number"
                min={50}
                max={2000}
                step={50}
                value={hp.rfEstimators}
                onChange={(e) => update('rfEstimators', Number(e.target.value))}
                className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md font-mono text-[13px]"
              />
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label className="block space-y-1">
                <span className="text-[12px] text-[#526071]">XGB Depth</span>
                <input
                  type="number"
                  min={2}
                  max={12}
                  value={hp.xgbMaxDepth}
                  onChange={(e) => update('xgbMaxDepth', Number(e.target.value))}
                  className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md font-mono text-[13px]"
                />
              </label>
              <label className="block space-y-1">
                <span className="text-[12px] text-[#526071]">XGB LR</span>
                <input
                  type="number"
                  min={0.005}
                  max={0.3}
                  step={0.005}
                  value={hp.xgbLearningRate}
                  onChange={(e) => update('xgbLearningRate', Number(e.target.value))}
                  className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md font-mono text-[13px]"
                />
              </label>
            </div>
          </section>

          {/* Transformer & GNN */}
          <section className="bg-white border border-[#D8E0E8] rounded-lg p-5 space-y-4">
            <h2 className="text-[14.5px] font-semibold text-[#0F172A] pb-2 border-b border-[#E2E8F0]">
              Transformer & PyG GNN
            </h2>
            <label className="block space-y-1">
              <span className="text-[12px] text-[#526071]">Graph Construction Mode</span>
              <select
                value={hp.graphMode}
                onChange={(e) =>
                  update('graphMode', e.target.value as ModelHyperparameters['graphMode'])
                }
                className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md text-[13px] bg-white"
              >
                <option value="merged">Merged (Curated + Train Co-occurrence)</option>
                <option value="curated">Curated Biological Knowledge Only</option>
                <option value="cooccurrence">Train-Split Co-occurrence Only</option>
              </select>
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label className="block space-y-1">
                <span className="text-[12px] text-[#526071]">Transformer Layers</span>
                <input
                  type="number"
                  min={1}
                  max={8}
                  value={hp.transformerLayers}
                  onChange={(e) => update('transformerLayers', Number(e.target.value))}
                  className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md font-mono text-[13px]"
                />
              </label>
              <label className="block space-y-1">
                <span className="text-[12px] text-[#526071]">Attention Heads</span>
                <input
                  type="number"
                  min={1}
                  max={8}
                  value={hp.transformerHeads}
                  onChange={(e) => update('transformerHeads', Number(e.target.value))}
                  className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md font-mono text-[13px]"
                />
              </label>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <label className="block space-y-1">
                <span className="text-[12px] text-[#526071]">GNN Architecture</span>
                <select
                  value={hp.gnnArch}
                  onChange={(e) =>
                    update('gnnArch', e.target.value as ModelHyperparameters['gnnArch'])
                  }
                  className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md text-[13px] bg-white"
                >
                  <option value="GAT">GAT</option>
                  <option value="GCN">GCN</option>
                  <option value="GraphSAGE">GraphSAGE</option>
                </select>
              </label>
              <label className="block space-y-1">
                <span className="text-[12px] text-[#526071]">GNN Layers</span>
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={hp.gnnLayers}
                  onChange={(e) => update('gnnLayers', Number(e.target.value))}
                  className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md font-mono text-[13px]"
                />
              </label>
            </div>
            <label className="block space-y-1">
              <span className="text-[12px] text-[#526071]">Fusion Strategy</span>
              <select
                value={hp.fusionMethod}
                onChange={(e) =>
                  update('fusionMethod', e.target.value as ModelHyperparameters['fusionMethod'])
                }
                className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md text-[13px] bg-white"
              >
                <option value="gated_cross_attention">Gated Cross-Modal Fusion</option>
                <option value="concat_mlp">Concatenation + MLP</option>
                <option value="bilinear">Bilinear Interaction</option>
              </select>
            </label>
          </section>

          {/* Optimization & Calibration */}
          <section className="bg-white border border-[#D8E0E8] rounded-lg p-5 space-y-4">
            <h2 className="text-[14.5px] font-semibold text-[#0F172A] pb-2 border-b border-[#E2E8F0]">
              Optimization & Calibration
            </h2>
            <div className="grid grid-cols-2 gap-3">
              <label className="block space-y-1">
                <span className="text-[12px] text-[#526071]">Epochs</span>
                <input
                  type="number"
                  min={10}
                  max={500}
                  value={hp.epochs}
                  onChange={(e) => update('epochs', Number(e.target.value))}
                  className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md font-mono text-[13px]"
                />
              </label>
              <label className="block space-y-1">
                <span className="text-[12px] text-[#526071]">Batch Size</span>
                <input
                  type="number"
                  min={8}
                  max={512}
                  step={8}
                  value={hp.batchSize}
                  onChange={(e) => update('batchSize', Number(e.target.value))}
                  className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md font-mono text-[13px]"
                />
              </label>
            </div>
            <label className="block space-y-1">
              <span className="text-[12px] text-[#526071]">Calibration Method</span>
              <select
                value={hp.calibrationMethod}
                onChange={(e) =>
                  update(
                    'calibrationMethod',
                    e.target.value as ModelHyperparameters['calibrationMethod']
                  )
                }
                className="w-full px-3 py-2 border border-[#D8E0E8] rounded-md text-[13px] bg-white"
              >
                <option value="temperature_scaling">Temperature Scaling (Val Split)</option>
                <option value="isotonic">Isotonic Regression</option>
                <option value="platt">Platt Scaling</option>
              </select>
            </label>
            <label className="block space-y-1">
              <span className="text-[12px] text-[#526071]">
                Abstain Threshold ({hp.abstainThreshold.toFixed(2)})
              </span>
              <input
                type="range"
                min={0.5}
                max={0.9}
                step={0.05}
                value={hp.abstainThreshold}
                onChange={(e) => update('abstainThreshold', Number(e.target.value))}
                className="w-full accent-[#0B5C6E]"
              />
            </label>
            <label className="inline-flex items-center gap-2 text-[13px] text-[#334155]">
              <input
                type="checkbox"
                checked={hp.classWeighting}
                onChange={(e) => update('classWeighting', e.target.checked)}
                className="accent-[#0B5C6E]"
              />
              Enable inverse-frequency class weighting
            </label>
          </section>
        </div>

        {/* Actions */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="submit"
              className="inline-flex items-center gap-2 px-4 py-2.5 text-[13px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] rounded-md"
            >
              <Save className="w-4 h-4" aria-hidden="true" />
              Save to Experiment Registry
            </button>
            <button
              type="button"
              onClick={handleExportJson}
              className="inline-flex items-center gap-2 px-4 py-2.5 text-[13px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md"
            >
              <Download className="w-4 h-4" aria-hidden="true" />
              Download Config JSON
            </button>
          </div>
          {savedNotice && <span className="text-[13px] font-medium text-[#067647]">{savedNotice}</span>}
        </div>
      </form>

      {/* CLI runner preview */}
      <section className="bg-white border border-[#D8E0E8] rounded-lg p-5 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-[14.5px] font-semibold text-[#0F172A]">Reproducible Training CLI</h2>
          <button
            type="button"
            onClick={handleCopyCli}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[12px] font-medium text-[#0F172A] border border-[#D8E0E8] rounded hover:bg-[#F8FAFC]"
          >
            <Copy className="w-3.5 h-3.5" aria-hidden="true" />
            {copied ? 'Copied' : 'Copy Command'}
          </button>
        </div>
        <pre className="p-3.5 rounded-md bg-[#0F172A] text-[#E2E8F0] font-mono text-[12px] overflow-x-auto">
          {cliCommand}
        </pre>
      </section>
    </div>
  );
}
