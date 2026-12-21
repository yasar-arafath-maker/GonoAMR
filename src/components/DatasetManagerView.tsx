import { useMemo, useRef, useState } from 'react';
import { Download, ExternalLink, Upload } from 'lucide-react';
import { PUBLIC_DATASET_SOURCES } from '../data/proposalData';
import type { IsolateMetadataRow, SplitType } from '../types/amr';
import { downloadTextFile } from '../utils/reports';
import { buildAndAuditSplit, parseMetadataCsv } from '../utils/splits';
import { METADATA_CSV_TEMPLATE } from '../utils/testFixtures';
import { ModuleHeader } from './ModuleHeader';

export function DatasetManagerView() {
  const fileRef = useRef<HTMLInputElement>(null);
  const [rows, setRows] = useState<IsolateMetadataRow[]>([]);
  const [sourceName, setSourceName] = useState<string>('');
  const [error, setError] = useState<string | null>(null);
  const [splitType, setSplitType] = useState<SplitType>('lineage_held_out');
  const [seed, setSeed] = useState<number>(42);

  const handleCsvText = (name: string, text: string) => {
    const parsed = parseMetadataCsv(text);
    if (parsed.error) {
      setError(parsed.error);
      return;
    }
    setError(null);
    setRows(parsed.rows);
    setSourceName(name);
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    handleCsvText(file.name, text);
    e.target.value = '';
  };

  const audit = useMemo(() => {
    if (rows.length < 4) return null;
    return buildAndAuditSplit(rows, splitType, seed, 0.25);
  }, [rows, splitType, seed]);

  const exportSplitCsv = () => {
    if (!audit) return;
    const lines = [
      'isolate_id,partition,lineage_mlst,year,split_type,seed',
      ...audit.assignments.map(
        (a) => `${a.isolateId},${a.partition},${a.lineageMlst},${a.year ?? ''},${audit.splitType},${seed}`
      ),
    ];
    downloadTextFile(`gonoamr_split_${audit.splitType}_seed${seed}.csv`, lines.join('\n'), 'text/csv');
  };

  return (
    <div className="space-y-8">
      <ModuleHeader
        title="05. Dataset Management & Leakage Auditor"
        description="Manage public Neisseria gonorrhoeae genomic cohorts with laboratory-confirmed AST labels. Upload your cohort metadata CSV to audit duplicate isolates, MLST/lineage overlap, and temporal cutoffs before modelling."
        capabilityTier="functional"
        capabilityDetail="Split auditor functional in browser · Genome download via Python backend"
      />

      {/* Public datasets catalog */}
      <section className="bg-white border border-[#D8E0E8] rounded-lg overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[#D8E0E8]">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">
            Public Genomic Datasets with Laboratory-Confirmed AST
          </h2>
          <p className="text-[12.5px] text-[#526071] mt-0.5">
            Direct repository references for assembling clean training/evaluation cohorts (no fake isolate counts embedded).
          </p>
        </div>
        <div className="divide-y divide-[#E2E8F0]">
          {PUBLIC_DATASET_SOURCES.map((ds) => (
            <div key={ds.id} className="p-5 flex flex-col md:flex-row md:items-start justify-between gap-4">
              <div className="space-y-1 max-w-3xl">
                <div className="text-[12px] text-[#526071]">
                  {ds.repository} · {ds.temporalRange}
                </div>
                <h3 className="text-[15px] font-semibold text-[#0F172A]">{ds.name}</h3>
                <p className="text-[13px] text-[#334155]">{ds.usageNote}</p>
                <div className="text-[12px] font-mono text-[#0B5C6E]">
                  AST: {ds.astAntibiotics} · Lineage: {ds.lineageField}
                </div>
              </div>
              <a
                href={ds.url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[12.5px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md whitespace-nowrap shrink-0 w-fit"
              >
                Open Repository
                <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
              </a>
            </div>
          ))}
        </div>
      </section>

      {/* Split & Leakage Auditor */}
      <section className="bg-white border border-[#D8E0E8] rounded-lg p-5 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-[#E2E8F0]">
          <div>
            <h2 className="text-[16px] font-semibold text-[#0F172A]">
              Clonal & Temporal Leakage Split Auditor
            </h2>
            <p className="text-[12.5px] text-[#526071] mt-0.5">
              Expected columns: <code className="font-mono text-[#0F172A]">isolate_id, year, lineage_mlst, accession, sequence_hash, ceftriaxone_ast, azithromycin_ast, ciprofloxacin_ast</code>
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <input
              ref={fileRef}
              type="file"
              accept=".csv,.tsv,.txt"
              onChange={handleFileUpload}
              className="sr-only"
              id="metadata-csv-input"
            />
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-[12.5px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] rounded-md whitespace-nowrap"
            >
              <Upload className="w-3.5 h-3.5" aria-hidden="true" />
              Upload Metadata CSV
            </button>
            <button
              type="button"
              onClick={() => handleCsvText('Schema format template (12 example rows)', METADATA_CSV_TEMPLATE)}
              className="px-3.5 py-2 text-[12.5px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md whitespace-nowrap"
            >
              Load Schema Template
            </button>
          </div>
        </div>

        {error && (
          <div role="alert" className="p-3.5 rounded-md border border-[#FECDCA] bg-[#FEF3F2] text-[13px] text-[#B42318]">
            {error}
          </div>
        )}

        {audit ? (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex flex-wrap items-center gap-3">
                <div className="flex flex-wrap items-center gap-1 p-1 bg-[#EEF2F6] rounded-md" role="group" aria-label="Select split strategy">
                  {(
                    [
                      { id: 'random', label: 'Random' },
                      { id: 'lineage_held_out', label: 'Lineage-Held-Out' },
                      { id: 'temporal', label: 'Temporal' },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setSplitType(opt.id)}
                      className={`px-3 py-1.5 text-[12px] font-medium rounded whitespace-nowrap transition-colors ${
                        splitType === opt.id
                          ? 'bg-white text-[#0F172A] shadow-sm'
                          : 'text-[#526071] hover:text-[#0F172A]'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
                <label className="inline-flex items-center gap-2 text-[12.5px] text-[#526071]">
                  Seed
                  <input
                    type="number"
                    value={seed}
                    onChange={(e) => setSeed(Number(e.target.value) || 42)}
                    className="w-20 px-2.5 py-1.5 border border-[#D8E0E8] rounded font-mono text-[12px] text-[#0F172A]"
                  />
                </label>
              </div>
              <button
                type="button"
                onClick={exportSplitCsv}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[12.5px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md"
              >
                <Download className="w-3.5 h-3.5" aria-hidden="true" />
                Export Split CSV
              </button>
            </div>

            <div className="text-[12.5px] text-[#526071]">
              Source: <strong className="text-[#0F172A]">{sourceName}</strong> · Raw rows: {rows.length} ·
              Duplicates removed before split: {audit.duplicateIsolateIds.length} ID / {audit.duplicateHashes.length} hash
            </div>

            <div className="grid grid-cols-2 lg:grid-cols-4 border border-[#D8E0E8] rounded-lg divide-y lg:divide-y-0 lg:divide-x divide-[#D8E0E8]">
              <div className="p-4">
                <div className="text-[11.5px] text-[#526071]">Leakage Audit Gate</div>
                <div className={`mt-1 text-[20px] font-mono font-semibold ${audit.leakagePass ? 'text-[#067647]' : 'text-[#B42318]'}`}>
                  {audit.leakagePass ? 'PASS' : 'LEAKAGE'}
                </div>
                <div className="text-[12px] text-[#526071] mt-0.5">
                  {audit.splitType.replace(/_/g, ' ')}
                </div>
              </div>
              <div className="p-4">
                <div className="text-[11.5px] text-[#526071]">Train / Val / Test</div>
                <div className="mt-1 text-[20px] font-mono font-semibold text-[#0F172A] tabular-nums">
                  {audit.trainCount} / {audit.valCount} / {audit.testCount}
                </div>
                <div className="text-[12px] text-[#526071] mt-0.5">Unique isolates</div>
              </div>
              <div className="p-4">
                <div className="text-[11.5px] text-[#526071]">Train–Test Lineage Overlap</div>
                <div
                  className={`mt-1 text-[20px] font-mono font-semibold tabular-nums ${
                    audit.lineageOverlapTrainTest === 0 ? 'text-[#067647]' : 'text-[#B54708]'
                  }`}
                >
                  {audit.lineageOverlapTrainTest}
                </div>
                <div className="text-[12px] text-[#526071] mt-0.5">
                  {splitType === 'random'
                    ? 'Expected under random split'
                    : 'Must be 0 for clade-held-out'}
                </div>
              </div>
              <div className="p-4">
                <div className="text-[11.5px] text-[#526071]">
                  {splitType === 'temporal' ? 'Temporal Violations' : 'Duplicate Hash Overlap'}
                </div>
                <div
                  className={`mt-1 text-[20px] font-mono font-semibold tabular-nums ${
                    (splitType === 'temporal' ? audit.temporalViolations : audit.duplicateOverlapTrainTest) === 0
                      ? 'text-[#067647]'
                      : 'text-[#B42318]'
                  }`}
                >
                  {splitType === 'temporal' ? audit.temporalViolations : audit.duplicateOverlapTrainTest}
                </div>
                <div className="text-[12px] text-[#526071] mt-0.5">
                  {splitType === 'temporal' && audit.temporalCutoffYear
                    ? `Cutoff year: ${audit.temporalCutoffYear}`
                    : 'Must always be 0'}
                </div>
              </div>
            </div>

            {/* Per-antibiotic balance */}
            <div className="overflow-x-auto scientific-scroll border border-[#D8E0E8] rounded-md">
              <table className="w-full text-left border-collapse text-[13px]">
                <thead>
                  <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                    <th className="py-2 px-4 font-medium">Antibiotic</th>
                    <th className="py-2 px-4 font-medium text-right">Train R</th>
                    <th className="py-2 px-4 font-medium text-right">Train S</th>
                    <th className="py-2 px-4 font-medium text-right">Test R</th>
                    <th className="py-2 px-4 font-medium text-right">Test S</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0]">
                  {(['ceftriaxone', 'azithromycin', 'ciprofloxacin'] as const).map((drug) => {
                    const b = audit.antibioticBalance[drug];
                    return (
                      <tr key={drug}>
                        <td className="py-2 px-4 capitalize font-medium text-[#0F172A]">{drug}</td>
                        <td className="py-2 px-4 text-right font-mono tabular-nums text-[#B42318]">{b.trainR}</td>
                        <td className="py-2 px-4 text-right font-mono tabular-nums text-[#067647]">{b.trainS}</td>
                        <td className="py-2 px-4 text-right font-mono tabular-nums text-[#B42318]">{b.testR}</td>
                        <td className="py-2 px-4 text-right font-mono tabular-nums text-[#067647]">{b.testS}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <div className="p-6 text-center text-[13.5px] text-[#526071] border border-[#E2E8F0] rounded-md bg-[#F8FAFC]">
            Upload your laboratory metadata CSV or load the structural 12-row schema template to test duplicate detection and lineage-held-out / temporal split auditing.
          </div>
        )}
      </section>
    </div>
  );
}
