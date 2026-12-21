import { useRef, useState } from 'react';
import { ArrowRight, FileUp, FlaskConical } from 'lucide-react';
import type { GenomeAnalysis, ModuleKey } from '../types/amr';
import { MODULE_CAPABILITIES } from '../data/proposalData';
import { ModuleHeader } from './ModuleHeader';

interface GenomeUploadViewProps {
  genome: GenomeAnalysis | null;
  uploadError: string | null;
  onLoadFasta: (fileName: string, content: string, isSyntheticFixture?: boolean) => void;
  onLoadFixture: () => void;
  onNavigate: (module: ModuleKey) => void;
}

export function GenomeUploadView({
  genome,
  uploadError,
  onLoadFasta,
  onLoadFixture,
  onNavigate,
}: GenomeUploadViewProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  const handleFiles = async (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    const text = await file.text();
    onLoadFasta(file.name, text, false);
  };

  const statusTone = (status: 'pass' | 'warn' | 'fail') => {
    if (status === 'pass') return { label: 'PASS', cls: 'text-[#067647]' };
    if (status === 'warn') return { label: 'WARN', cls: 'text-[#B54708]' };
    return { label: 'FAIL', cls: 'text-[#B42318]' };
  };

  return (
    <div className="space-y-8">
      <ModuleHeader
        title="01. Genome Upload & Quality Validation"
        description="Upload a Neisseria gonorrhoeae draft or complete assembly FASTA file (.fasta, .fa, .fna). Validation runs immediately in-browser against IUPAC alphabet, assembly length, GC%, fragmentation, and ambiguous base gates."
        capabilityTier="functional"
        capabilityDetail="N. gonorrhoeae · Ceftriaxone, Azithromycin, Ciprofloxacin"
      />

      {/* Upload zone */}
      <section aria-label="FASTA file input">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            handleFiles(e.dataTransfer.files);
          }}
          className={`border border-dashed rounded-lg p-8 md:p-10 text-center transition-colors ${
            dragging
              ? 'border-[#0B5C6E] bg-[#E6F2F5]/60'
              : 'border-[#B8C4D0] bg-white'
          }`}
        >
          <input
            ref={inputRef}
            id="fasta-file-input"
            type="file"
            accept=".fasta,.fa,.fna,.txt"
            onChange={(e) => {
              handleFiles(e.target.files);
              e.target.value = '';
            }}
            className="sr-only"
          />
          <FileUp className="w-7 h-7 mx-auto text-[#0B5C6E] mb-3" aria-hidden="true" />
          <h2 className="text-[17px] font-semibold text-[#0F172A]">
            Drop a bacterial genome FASTA file here
          </h2>
          <p className="mt-1.5 text-[13.5px] text-[#526071] max-w-xl mx-auto">
            Accepts nucleotide multi-contig assemblies (.fasta, .fa, .fna). Files are parsed locally in the browser and never transmitted unless you connect the Python FastAPI backend.
          </p>
          <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="px-5 py-2.5 text-[13.5px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] rounded-md transition-colors whitespace-nowrap shrink-0 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0B5C6E] focus-visible:ring-offset-2"
            >
              Choose FASTA File
            </button>
            <button
              type="button"
              onClick={onLoadFixture}
              className="inline-flex items-center gap-2 px-4 py-2.5 text-[13.5px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md transition-colors whitespace-nowrap shrink-0 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0B5C6E]"
            >
              <FlaskConical className="w-4 h-4 text-[#526071]" aria-hidden="true" />
              Load Synthetic Test Fixture
            </button>
          </div>
          <p className="mt-3 text-[12px] text-[#526071]">
            The synthetic test fixture is a compact non-clinical FASTA used solely to exercise validation, marker screening, graph highlighting, and report export.
          </p>
        </div>

        {uploadError && (
          <div
            role="alert"
            className="mt-4 p-4 rounded-md border border-[#FECDCA] bg-[#FEF3F2] text-[13.5px] text-[#B42318]"
          >
            <strong className="font-semibold">Validation error:</strong> {uploadError}
          </div>
        )}
      </section>

      {/* Active Genome QC Results */}
      {genome && (
        <section aria-label="Quality control results" className="space-y-6">
          <div className="flex flex-wrap items-baseline justify-between gap-4">
            <div>
              <div className="text-[12px] text-[#526071] font-mono">
                {genome.isSyntheticFixture ? 'Synthetic test fixture · Not a clinical isolate' : 'Uploaded FASTA'}
                {' · '}
                Fingerprint {genome.sha256Prefix}
              </div>
              <h2 className="text-[20px] font-semibold text-[#0F172A] mt-0.5 break-all">
                {genome.fileName}
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={() => onNavigate('preprocess')}
                className="inline-flex items-center gap-2 px-4 py-2 text-[13px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] rounded-md whitespace-nowrap shrink-0"
              >
                Proceed to Preprocessing
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => onNavigate('inference')}
                className="px-4 py-2 text-[13px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md whitespace-nowrap shrink-0"
              >
                View Inference & Report
              </button>
            </div>
          </div>

          {/* 4-column summary strip */}
          <div className="grid grid-cols-2 lg:grid-cols-4 border border-[#D8E0E8] rounded-lg bg-white divide-y lg:divide-y-0 lg:divide-x divide-[#D8E0E8]">
            <div className="p-4">
              <div className="text-[11.5px] font-medium text-[#526071]">Overall QC Gate</div>
              <div className={`mt-1 text-[22px] font-mono font-semibold tabular-nums ${statusTone(genome.overallStatus).cls}`}>
                {statusTone(genome.overallStatus).label}
              </div>
              <div className="mt-0.5 text-[12px] text-[#526071]">
                {genome.checks.filter((c) => c.status === 'pass').length} of {genome.checks.length} checks passed
              </div>
            </div>
            <div className="p-4">
              <div className="text-[11.5px] font-medium text-[#526071]">Total Assembly Size</div>
              <div className="mt-1 text-[22px] font-mono font-semibold text-[#0F172A] tabular-nums">
                {genome.totalLengthBp.toLocaleString()}
                <span className="text-[12px] font-normal text-[#526071] ml-1">bp</span>
              </div>
              <div className="mt-0.5 text-[12px] text-[#526071] tabular-nums">
                Ref. ~2.15 Mb for N. gonorrhoeae
              </div>
            </div>
            <div className="p-4">
              <div className="text-[11.5px] font-medium text-[#526071]">GC Content</div>
              <div className="mt-1 text-[22px] font-mono font-semibold text-[#0F172A] tabular-nums">
                {genome.gcPercent.toFixed(2)}
                <span className="text-[12px] font-normal text-[#526071] ml-0.5">%</span>
              </div>
              <div className="mt-0.5 text-[12px] text-[#526071] tabular-nums">
                Ref. 50.0–55.0%
              </div>
            </div>
            <div className="p-4">
              <div className="text-[11.5px] font-medium text-[#526071]">Contigs · N50</div>
              <div className="mt-1 text-[22px] font-mono font-semibold text-[#0F172A] tabular-nums">
                {genome.contigCount}
                <span className="text-[13px] font-normal text-[#526071] ml-1.5">
                  · {genome.n50.toLocaleString()} bp
                </span>
              </div>
              <div className="mt-0.5 text-[12px] text-[#526071] tabular-nums">
                L50 = {genome.l50} · {genome.determinants.length} motif match(es)
              </div>
            </div>
          </div>

          <div className="p-4 rounded-md border border-[#D8E0E8] bg-[#F8FAFC] text-[13px] text-[#334155]">
            <strong className="font-semibold text-[#0F172A]">Species confirmation note:</strong>{' '}
            {genome.speciesCheckNote}
          </div>

          {/* Quality gate table */}
          <div className="bg-white border border-[#D8E0E8] rounded-lg overflow-hidden">
            <div className="px-5 py-3.5 border-b border-[#D8E0E8] flex items-center justify-between">
              <h3 className="text-[14.5px] font-semibold text-[#0F172A]">Quality Gate Breakdown</h3>
              <span className="text-[12px] text-[#526071] font-mono">{genome.checks.length} checks</span>
            </div>
            <div className="overflow-x-auto scientific-scroll">
              <table className="w-full text-left border-collapse text-[13px]">
                <thead>
                  <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                    <th className="py-2.5 px-4 font-medium">Check</th>
                    <th className="py-2.5 px-4 font-medium">Observed</th>
                    <th className="py-2.5 px-4 font-medium">Expected Range</th>
                    <th className="py-2.5 px-4 font-medium">Status</th>
                    <th className="py-2.5 px-4 font-medium">Interpretation</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0]">
                  {genome.checks.map((chk) => {
                    const tone = statusTone(chk.status);
                    return (
                      <tr key={chk.id} className="hover:bg-[#F8FAFC]">
                        <td className="py-2.5 px-4 font-medium text-[#0F172A] whitespace-nowrap">{chk.label}</td>
                        <td className="py-2.5 px-4 font-mono text-[12.5px] text-[#0F172A] tabular-nums whitespace-nowrap">
                          {chk.value}
                        </td>
                        <td className="py-2.5 px-4 font-mono text-[12px] text-[#526071] whitespace-nowrap">
                          {chk.expected}
                        </td>
                        <td className={`py-2.5 px-4 font-mono text-[12px] font-semibold whitespace-nowrap ${tone.cls}`}>
                          {tone.label}
                        </td>
                        <td className="py-2.5 px-4 text-[#334155] min-w-[240px]">{chk.detail}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Contig table */}
          <div className="bg-white border border-[#D8E0E8] rounded-lg overflow-hidden">
            <div className="px-5 py-3.5 border-b border-[#D8E0E8] flex items-center justify-between">
              <h3 className="text-[14.5px] font-semibold text-[#0F172A]">Parsed Contigs</h3>
              <span className="text-[12px] text-[#526071] font-mono">
                Showing {genome.contigs.length} of {genome.contigCount}
              </span>
            </div>
            <div className="overflow-x-auto scientific-scroll">
              <table className="w-full text-left border-collapse text-[13px]">
                <thead>
                  <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                    <th className="py-2.5 px-4 font-medium">Contig ID</th>
                    <th className="py-2.5 px-4 font-medium text-right">Length (bp)</th>
                    <th className="py-2.5 px-4 font-medium text-right">GC %</th>
                    <th className="py-2.5 px-4 font-medium text-right">Ambiguous</th>
                    <th className="py-2.5 px-4 font-medium text-right">Invalid</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0]">
                  {genome.contigs.map((c) => (
                    <tr key={c.id} className="hover:bg-[#F8FAFC]">
                      <td className="py-2 px-4 font-mono text-[12.5px] text-[#0F172A] max-w-[340px] truncate" title={c.header}>
                        {c.id}
                      </td>
                      <td className="py-2 px-4 font-mono text-[12.5px] text-right tabular-nums text-[#0F172A]">
                        {c.length.toLocaleString()}
                      </td>
                      <td className="py-2 px-4 font-mono text-[12.5px] text-right tabular-nums text-[#334155]">
                        {c.gcPercent.toFixed(2)}
                      </td>
                      <td className="py-2 px-4 font-mono text-[12.5px] text-right tabular-nums text-[#334155]">
                        {c.ambiguousCount}
                      </td>
                      <td className={`py-2 px-4 font-mono text-[12.5px] text-right tabular-nums ${c.invalidChars > 0 ? 'text-[#B42318] font-semibold' : 'text-[#526071]'}`}>
                        {c.invalidChars}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}

      {/* Platform Architecture & Honesty Matrix */}
      <section aria-label="Platform module capabilities" className="bg-white border border-[#D8E0E8] rounded-lg overflow-hidden">
        <div className="px-5 py-4 border-b border-[#D8E0E8]">
          <h2 className="text-[16px] font-semibold text-[#0F172A]">
            Platform Architecture: Functional Now vs Python ML Backend
          </h2>
          <p className="text-[13px] text-[#526071] mt-1">
            No Transformer, GNN, Random Forest, or XGBoost model is fabricated or simulated here. Every module reports its real runtime status honestly.
          </p>
        </div>
        <div className="overflow-x-auto scientific-scroll">
          <table className="w-full text-left border-collapse text-[13px]">
            <thead>
              <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                <th className="py-2.5 px-4 font-medium">Module</th>
                <th className="py-2.5 px-4 font-medium">Current Mode</th>
                <th className="py-2.5 px-4 font-medium">Browser / Node Now</th>
                <th className="py-2.5 px-4 font-medium">Requires Python FastAPI Backend</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {MODULE_CAPABILITIES.map((cap) => (
                <tr key={cap.moduleKey} className="hover:bg-[#F8FAFC]">
                  <td className="py-2.5 px-4 whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => onNavigate(cap.moduleKey)}
                      className="font-medium text-[#0B5C6E] hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0B5C6E] rounded"
                    >
                      {cap.label}
                    </button>
                  </td>
                  <td className="py-2.5 px-4 whitespace-nowrap font-mono text-[11.5px]">
                    {cap.tier === 'functional' && <span className="text-[#067647]">Functional</span>}
                    {cap.tier === 'hybrid' && <span className="text-[#0B5C6E]">Hybrid</span>}
                    {cap.tier === 'backend_required' && <span className="text-[#B54708]">Backend req.</span>}
                  </td>
                  <td className="py-2.5 px-4 text-[#334155] min-w-[240px]">{cap.browserNow}</td>
                  <td className="py-2.5 px-4 text-[#526071] min-w-[240px]">{cap.pythonBackend}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
