import { RefreshCw, X } from 'lucide-react';
import type { BackendHealthStatus } from '../types/amr';

interface BackendModalProps {
  open: boolean;
  onClose: () => void;
  health: BackendHealthStatus | null;
  checking: boolean;
  onRefresh: () => void;
}

export function BackendModal({ open, onClose, health, checking, onRefresh }: BackendModalProps) {
  if (!open) return null;

  const modelLabels: Array<{ key: keyof BackendHealthStatus['trainedModels']; name: string }> = [
    { key: 'rf', name: 'Random Forest baseline' },
    { key: 'xgboost', name: 'XGBoost baseline' },
    { key: 'transformer', name: 'Transformer-only encoder' },
    { key: 'gnn', name: 'PyG GNN-only model' },
    { key: 'hybrid', name: 'Hybrid Transformer-Graph fusion' },
  ];

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#0F172A]/45"
      role="dialog"
      aria-modal="true"
      aria-labelledby="backend-dialog-title"
    >
      <div className="w-full max-w-2xl bg-white border border-[#D8E0E8] rounded-lg overflow-hidden max-h-[88vh] flex flex-col">
        <div className="flex items-center justify-between px-6 py-4 border-b border-[#D8E0E8]">
          <h2 id="backend-dialog-title" className="text-[18px] font-semibold text-[#0F172A]">
            Python ML Backend Status
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close backend modal"
            className="p-1.5 rounded text-[#526071] hover:bg-[#EEF2F6] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0B5C6E]"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-6 space-y-5 overflow-y-auto scientific-scroll text-[13.5px]">
          <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[#E2E8F0]">
            <div>
              <div className="font-medium text-[#0F172A]">
                Gateway check:{' '}
                <span className={health?.reachable ? 'text-[#067647]' : 'text-[#B54708]'}>
                  {health?.reachable ? 'Connected to FastAPI' : 'Not connected (Browser/Node screening mode)'}
                </span>
              </div>
              <p className="text-[12.5px] text-[#526071] mt-1">
                {health?.message || 'Press Check Status to probe PYTHON_BACKEND_URL/health.'}
              </p>
            </div>
            <button
              type="button"
              onClick={onRefresh}
              disabled={checking}
              className="inline-flex items-center gap-2 px-3.5 py-2 text-[12.5px] font-medium rounded-md border border-[#D8E0E8] bg-white hover:bg-[#F8FAFC] text-[#0F172A] disabled:opacity-60 whitespace-nowrap shrink-0"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${checking ? 'animate-spin' : ''}`} />
              {checking ? 'Checking...' : 'Check Status'}
            </button>
          </div>

          <div>
            <h3 className="text-[13px] font-semibold text-[#0F172A] mb-2.5">
              Trained Model Checkpoint Readiness
            </h3>
            <div className="border border-[#D8E0E8] rounded-md divide-y divide-[#E2E8F0]">
              {modelLabels.map(({ key, name }) => {
                const ready = Boolean(health?.trainedModels?.[key]);
                return (
                  <div key={key} className="flex items-center justify-between px-4 py-2.5 text-[13px]">
                    <span className="text-[#334155]">{name}</span>
                    <span className={`font-mono text-[12px] ${ready ? 'text-[#067647]' : 'text-[#B54708]'}`}>
                      {ready ? 'Checkpoint loaded' : 'Not trained'}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          <div>
            <h3 className="text-[13px] font-semibold text-[#0F172A] mb-2">
              Bioinformatics & ML Dependencies
            </h3>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-[12.5px]">
              {[
                { label: 'Biopython', ok: health?.biopythonAvailable },
                { label: 'AMRFinderPlus', ok: health?.amrfinderAvailable },
                { label: 'scikit-learn', ok: health?.sklearnAvailable },
                { label: 'XGBoost', ok: health?.xgboostAvailable },
                { label: 'PyTorch', ok: health?.pytorchAvailable },
                { label: 'PyG (Torch Geometric)', ok: health?.pygAvailable },
                { label: 'feature_schema.json', ok: health?.checkpointMetadataAvailable },
              ].map((dep) => (
                <div key={dep.label} className="p-3 rounded-md border border-[#E2E8F0] bg-[#F8FAFC]">
                  <div className="text-[#526071] truncate">{dep.label}</div>
                  <div className={`font-mono mt-1 ${dep.ok ? 'text-[#067647]' : 'text-[#B54708]'}`}>
                    {dep.ok ? 'Ready' : 'Offline'}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div>
            <h3 className="text-[13px] font-semibold text-[#0F172A] mb-2">
              Connect Local Python FastAPI Backend
            </h3>
            <p className="text-[12.5px] text-[#526071] mb-2">
              A full FastAPI + PyTorch + PyG + Biopython + AMRFinderPlus backend is scaffolded under{' '}
              <code className="font-mono text-[#0F172A]">/backend/</code>. Start it locally and configure{' '}
              <code className="font-mono text-[#0F172A]">PYTHON_BACKEND_URL</code> in <code className="font-mono">.env</code>:
            </p>
            <pre className="p-3.5 rounded-md bg-[#0F172A] text-[#E2E8F0] font-mono text-[12px] overflow-x-auto leading-relaxed">
{`# Option A — Docker Desktop (Windows D: drive persistent volumes)
docker compose up --build -d

# Option B — Local Python / Conda / WSL2
cd backend
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8001`}
            </pre>
          </div>
        </div>
      </div>
    </div>
  );
}
