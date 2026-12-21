import {
  Activity,
  BarChart3,
  Cpu,
  Database,
  Dna,
  FileUp,
  FlaskConical,
  Network,
  Server,
  X,
} from 'lucide-react';
import type { BackendHealthStatus, ModuleKey } from '../types/amr';

interface SidebarProps {
  activeModule: ModuleKey;
  onSelect: (key: ModuleKey) => void;
  hasGenome: boolean;
  backendHealth: BackendHealthStatus | null;
  onOpenBackendModal: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

const PIPELINE_ITEMS: Array<{ key: ModuleKey; label: string; icon: typeof FileUp }> = [
  { key: 'upload', label: 'Upload & Validate', icon: FileUp },
  { key: 'preprocess', label: 'Preprocessing', icon: Dna },
  { key: 'inference', label: 'Model Inference', icon: Activity },
  { key: 'xai', label: 'Explainable AI', icon: Network },
];

const RESEARCH_ITEMS: Array<{ key: ModuleKey; label: string; icon: typeof Database }> = [
  { key: 'datasets', label: 'Dataset Manager', icon: Database },
  { key: 'training', label: 'Model Training', icon: Cpu },
  { key: 'dashboard', label: 'Research Dashboard', icon: BarChart3 },
  { key: 'experiments', label: 'Experiments', icon: FlaskConical },
];

export function Sidebar({
  activeModule,
  onSelect,
  hasGenome,
  backendHealth,
  onOpenBackendModal,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const handleSelect = (key: ModuleKey) => {
    onSelect(key);
    onCloseMobile();
  };

  const navContent = (
    <div className="flex h-full flex-col bg-white border-r border-[#D8E0E8]">
      <div className="flex h-14 items-center justify-between px-5 border-b border-[#D8E0E8]">
        <button
          type="button"
          onClick={() => handleSelect('upload')}
          className="text-left font-display text-[17px] font-bold tracking-tight text-[#0F172A] whitespace-nowrap shrink-0 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0B5C6E] rounded"
        >
          GonoAMR Hybrid
        </button>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Close navigation"
          className="lg:hidden p-1.5 rounded text-[#526071] hover:bg-[#EEF2F6] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0B5C6E]"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto px-3 py-5 space-y-6">
        <nav aria-label="Analysis Pipeline" className="space-y-1">
          <div className="px-2.5 pb-1.5 text-[11px] font-semibold tracking-wider text-[#526071]">
            Analysis Pipeline
          </div>
          {PIPELINE_ITEMS.map(({ key, label, icon: Icon }) => {
            const active = activeModule === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => handleSelect(key)}
                aria-current={active ? 'page' : undefined}
                className={`w-full flex items-center gap-2.5 px-2.5 py-2 rounded-md text-[13.5px] font-medium transition-colors whitespace-nowrap focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0B5C6E] ${
                  active
                    ? 'bg-[#E6F2F5] text-[#0B5C6E]'
                    : 'text-[#334155] hover:bg-[#F1F5F9] hover:text-[#0F172A]'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{label}</span>
                {key === 'upload' && hasGenome && (
                  <span className="ml-auto font-mono text-[10px] text-[#067647]">QC</span>
                )}
              </button>
            );
          })}
        </nav>

        <nav aria-label="Research Suite" className="space-y-1">
          <div className="px-2.5 pb-1.5 text-[11px] font-semibold tracking-wider text-[#526071]">
            Research Suite
          </div>
          {RESEARCH_ITEMS.map(({ key, label, icon: Icon }) => {
            const active = activeModule === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => handleSelect(key)}
                aria-current={active ? 'page' : undefined}
                className={`w-full flex items-center gap-2.5 px-2.5 py-2 rounded-md text-[13.5px] font-medium transition-colors whitespace-nowrap focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0B5C6E] ${
                  active
                    ? 'bg-[#E6F2F5] text-[#0B5C6E]'
                    : 'text-[#334155] hover:bg-[#F1F5F9] hover:text-[#0F172A]'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      <div className="p-4 border-t border-[#D8E0E8] space-y-2.5">
        <button
          type="button"
          onClick={onOpenBackendModal}
          className="w-full flex items-center justify-between gap-2 px-3 py-2.5 rounded-md border border-[#D8E0E8] bg-[#F8FAFC] hover:bg-[#EEF2F6] transition-colors text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0B5C6E]"
        >
          <span className="flex items-center gap-2 text-[12.5px] font-medium text-[#0F172A] truncate">
            <Server className="w-3.5 h-3.5 shrink-0 text-[#526071]" aria-hidden="true" />
            ML Backend
          </span>
          <span
            className={`font-mono text-[11px] shrink-0 ${
              backendHealth?.reachable ? 'text-[#067647]' : 'text-[#B54708]'
            }`}
          >
            {backendHealth?.reachable ? 'Connected' : 'Offline'}
          </span>
        </button>
        <p className="text-[11px] leading-snug text-[#526071] px-1">
          N. gonorrhoeae · Research prototype only
        </p>
      </div>
    </div>
  );

  return (
    <>
      <aside className="hidden lg:block w-60 shrink-0 h-screen sticky top-0">{navContent}</aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <button
            type="button"
            aria-label="Dismiss menu backdrop"
            onClick={onCloseMobile}
            className="fixed inset-0 bg-[#0F172A]/35"
          />
          <div className="relative w-64 max-w-[82vw] h-full z-10">{navContent}</div>
        </div>
      )}
    </>
  );
}
