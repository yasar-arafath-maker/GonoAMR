import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ArrowRight, Download, Play } from 'lucide-react';
import type { BackendHealthStatus, GenomeAnalysis, ModuleKey } from '../types/amr';
import type { BackendPreprocessResult } from '../utils/backendApi';
import { downloadTextFile } from '../utils/reports';
import { ModuleHeader } from './ModuleHeader';

interface PreprocessingViewProps {
  genome: GenomeAnalysis | null;
  backendHealth: BackendHealthStatus | null;
  backendPreprocess: BackendPreprocessResult | null;
  backendBusy: boolean;
  backendError: string | null;
  onRunBackendPreprocess: () => void;
  onLoadFixture: () => void;
  onNavigate: (module: ModuleKey) => void;
}

export function PreprocessingView({
  genome,
  backendHealth,
  backendPreprocess,
  backendBusy,
  backendError,
  onRunBackendPreprocess,
  onLoadFixture,
  onNavigate,
}: PreprocessingViewProps) {
  if (!genome) {
    return (
      <div className="space-y-6">
        <ModuleHeader
          title="02. Genomic Preprocessing & Feature Extraction"
          description="Extract tetranucleotide k-mer signatures, GC skew, and preview curated Neisseria gonorrhoeae resistance determinants prior to AMRFinderPlus allele calling."
          capabilityTier="hybrid"
          capabilityDetail="Browser preview · Full AMRFinderPlus in Python backend"
        />
        <div className="bg-white border border-[#D8E0E8] rounded-lg p-10 text-center">
          <h2 className="text-[17px] font-semibold text-[#0F172A]">No genome loaded yet</h2>
          <p className="mt-1.5 text-[13.5px] text-[#526071] max-w-md mx-auto">
            Upload a FASTA file in step 01 or load the compact synthetic test fixture to inspect sequence features and determinant screening.
          </p>
          <div className="mt-5 flex flex-wrap justify-center gap-3">
            <button
              type="button"
              onClick={() => onNavigate('upload')}
              className="px-4 py-2 text-[13px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] rounded-md"
            >
              Go to Upload & Validate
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

  const exportFeatureJson = () => {
    downloadTextFile(
      `gonoamr_features_${genome.sha256Prefix}.json`,
      JSON.stringify(
        {
          fileName: genome.fileName,
          fingerprint: genome.sha256Prefix,
          source: 'browser_preview_screen_not_amrfinderplus',
          isSyntheticFixture: genome.isSyntheticFixture,
          gcPercent: genome.gcPercent,
          gcSkew: genome.kmerSummary.gcSkew,
          features: genome.featureVectorPreview,
        },
        null,
        2
      ),
      'application/json'
    );
  };

  const exportFeatureCsv = () => {
    const rows = [
      'feature_name,gene,feature_type,value,source',
      ...genome.featureVectorPreview.map(
        (f) => `${f.featureName},${f.gene},${f.featureType},${f.value},${f.source}`
      ),
    ];
    downloadTextFile(`gonoamr_features_${genome.sha256Prefix}.csv`, rows.join('\n'), 'text/csv');
  };

  const kmerChartData = genome.kmerSummary.topKmers.map((k) => ({
    kmer: k.kmer,
    frequencyPct: Number((k.frequency * 100).toFixed(2)),
    count: k.count,
  }));

  return (
    <div className="space-y-8">
      <ModuleHeader
        title="02. Genomic Preprocessing & Feature Extraction"
        description={`Inspecting ${genome.fileName}. Browser screening checks curated resistance motif/annotation signatures only. Run NCBI AMRFinderPlus in the Python FastAPI backend for validated allele and point-mutation calling.`}
        capabilityTier="hybrid"
        capabilityDetail="Browser preview active · AMRFinderPlus requires Python backend"
      />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-[13px] text-[#526071] font-mono tabular-nums">
          GC skew: <strong className="text-[#0F172A]">{genome.kmerSummary.gcSkew.toFixed(4)}</strong>
          {' · '}
          Sampled {genome.kmerSummary.k}-mers:{' '}
          <strong className="text-[#0F172A]">{genome.kmerSummary.totalKmers.toLocaleString()}</strong>
          {' · '}
          Determinants flagged: <strong className="text-[#0F172A]">{genome.determinants.length}</strong>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={onRunBackendPreprocess}
            disabled={!(backendHealth?.reachable && backendHealth?.amrfinderAvailable) || backendBusy}
            title={
              backendHealth?.reachable && backendHealth?.amrfinderAvailable
                ? 'Run NCBI AMRFinderPlus via connected FastAPI backend'
                : 'Requires connected FastAPI backend with AMRFinderPlus installed'
            }
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[12.5px] font-medium text-white bg-[#0B5C6E] hover:bg-[#084756] disabled:opacity-50 disabled:cursor-not-allowed rounded-md whitespace-nowrap"
          >
            <Play className="w-3.5 h-3.5" aria-hidden="true" />
            {backendBusy ? 'Running...' : 'Run AMRFinderPlus (Backend)'}
          </button>
          <button
            type="button"
            onClick={exportFeatureCsv}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[12.5px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            Export CSV
          </button>
          <button
            type="button"
            onClick={exportFeatureJson}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-[12.5px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            Export JSON
          </button>
          <button
            type="button"
            onClick={() => onNavigate('inference')}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-[12.5px] font-medium text-[#0F172A] bg-white border border-[#D8E0E8] hover:bg-[#F8FAFC] rounded-md"
          >
            Model Inference
            <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>

      {!(backendHealth?.reachable && backendHealth?.amrfinderAvailable) && (
        <div className="text-[12.5px] text-[#526071]">
          AMRFinderPlus backend execution is disabled:{' '}
          {!backendHealth?.reachable
            ? 'Python FastAPI backend is offline.'
            : 'FastAPI is reachable, but the amrfinder CLI binary was not detected.'}
        </div>
      )}

      {backendError && (
        <div role="alert" className="p-3.5 rounded-md border border-[#FECDCA] bg-[#FEF3F2] text-[13px] text-[#B42318]">
          {backendError}
        </div>
      )}

      {backendPreprocess && (
        <section className="bg-white border border-[#ABEFC6] rounded-lg overflow-hidden">
          <div className="px-5 py-3.5 border-b border-[#ABEFC6] bg-[#ECFDF3] flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-[15px] font-semibold text-[#065F46]">
              AMRFinderPlus Determinants (Backend Output)
            </h2>
            <span className="text-[12px] font-mono text-[#065F46]">
              {backendPreprocess.amrfinderExecuted
                ? `Executed${backendPreprocess.amrfinderVersion ? ` · ${backendPreprocess.amrfinderVersion}` : ''}`
                : 'Not executed'}
            </span>
          </div>
          <div className="px-5 py-2.5 text-[12.5px] text-[#334155] border-b border-[#E2E8F0]">
            {backendPreprocess.message}
          </div>
          {backendPreprocess.determinants.length === 0 ? (
            <div className="p-5 text-[13px] text-[#526071]">
              AMRFinderPlus returned zero resistance determinants for this assembly.
            </div>
          ) : (
            <div className="overflow-x-auto scientific-scroll">
              <table className="w-full text-left border-collapse text-[13px]">
                <thead>
                  <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                    <th className="py-2.5 px-4 font-medium">Gene</th>
                    <th className="py-2.5 px-4 font-medium">Variant</th>
                    <th className="py-2.5 px-4 font-medium">Element Type</th>
                    <th className="py-2.5 px-4 font-medium">Antibiotics</th>
                    <th className="py-2.5 px-4 font-medium text-right">Coverage</th>
                    <th className="py-2.5 px-4 font-medium text-right">Identity</th>
                    <th className="py-2.5 px-4 font-medium">Contig · Pos</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0]">
                  {backendPreprocess.determinants.map((det, idx) => (
                    <tr key={`${det.gene}_${det.variant}_${idx}`} className="hover:bg-[#F8FAFC]">
                      <td className="py-2.5 px-4 font-mono font-semibold text-[#0F172A] whitespace-nowrap">{det.gene}</td>
                      <td className="py-2.5 px-4 text-[#0F172A] whitespace-nowrap">{det.variant}</td>
                      <td className="py-2.5 px-4 text-[#526071] whitespace-nowrap">
                        {det.elementType || '—'}
                        {det.elementSubtype ? ` · ${det.elementSubtype}` : ''}
                      </td>
                      <td className="py-2.5 px-4 text-[#334155] capitalize whitespace-nowrap">
                        {det.antibiotics.join(', ') || '—'}
                      </td>
                      <td className="py-2.5 px-4 font-mono text-[12px] text-right tabular-nums text-[#334155] whitespace-nowrap">
                        {typeof det.coverage === 'number' ? `${det.coverage.toFixed(1)}%` : '—'}
                      </td>
                      <td className="py-2.5 px-4 font-mono text-[12px] text-right tabular-nums text-[#334155] whitespace-nowrap">
                        {typeof det.identity === 'number' ? `${det.identity.toFixed(1)}%` : '—'}
                      </td>
                      <td className="py-2.5 px-4 font-mono text-[12px] text-[#526071] tabular-nums whitespace-nowrap">
                        {det.contig || '—'}
                        {typeof det.start === 'number' ? `:${det.start}` : ''}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {backendPreprocess.outOfVocabularyMarkers.length > 0 && (
            <div className="px-5 py-3 border-t border-[#E2E8F0] bg-[#FFFAEB] text-[12.5px] text-[#7A2E0E]">
              <strong className="font-semibold">Out-of-vocabulary markers (not in trained feature schema):</strong>{' '}
              <span className="font-mono">{backendPreprocess.outOfVocabularyMarkers.join(', ')}</span>
            </div>
          )}
        </section>
      )}

      {/* Screened determinants */}
      <section className="bg-white border border-[#D8E0E8] rounded-lg overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[#D8E0E8] flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">
            Detected Resistance Determinants (Browser Screening Preview)
          </h2>
          <span className="text-[12px] text-[#B54708] font-medium">
            Not AMRFinderPlus output · Verify in Python backend
          </span>
        </div>
        {genome.determinants.length === 0 ? (
          <div className="p-6 text-[13.5px] text-[#526071]">
            No preview motif or FASTA header annotations matched the curated loci (<span className="font-mono">penA, mtrR, 23S rRNA, gyrA, parC, porB, ponA</span>). Real clinical assemblies require running <code className="font-mono text-[#0F172A]">amrfinder --organism Neisseria_gonorrhoeae</code> via the Python FastAPI backend to call exact alleles and SNPs.
          </div>
        ) : (
          <div className="overflow-x-auto scientific-scroll">
            <table className="w-full text-left border-collapse text-[13px]">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                  <th className="py-2.5 px-4 font-medium">Gene / Locus</th>
                  <th className="py-2.5 px-4 font-medium">Variant / Marker</th>
                  <th className="py-2.5 px-4 font-medium">Antibiotics</th>
                  <th className="py-2.5 px-4 font-medium">Contig · Pos</th>
                  <th className="py-2.5 px-4 font-medium">Method</th>
                  <th className="py-2.5 px-4 font-medium">Citation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {genome.determinants.map((det) => (
                  <tr key={det.id} className="hover:bg-[#F8FAFC]">
                    <td className="py-2.5 px-4 font-mono font-semibold text-[#0F172A] whitespace-nowrap">{det.gene}</td>
                    <td className="py-2.5 px-4 text-[#0F172A] whitespace-nowrap">{det.variant}</td>
                    <td className="py-2.5 px-4 text-[#334155] capitalize whitespace-nowrap">
                      {det.antibiotics.join(', ')}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[12px] text-[#526071] tabular-nums whitespace-nowrap">
                      {det.contigId}
                      {det.position ? `:${det.position}` : ''}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[12px] text-[#0B5C6E] whitespace-nowrap">
                      {det.detectionMethod}
                    </td>
                    <td className="py-2.5 px-4 text-[12px] text-[#526071] whitespace-nowrap">{det.citation}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6 items-stretch">
        {/* K-mer frequency chart */}
        <section className="bg-white border border-[#D8E0E8] rounded-lg p-5 flex flex-col">
          <div className="mb-4">
            <h2 className="text-[15px] font-semibold text-[#0F172A]">Top 4-mer Nucleotide Frequencies</h2>
            <p className="text-[12.5px] text-[#526071] mt-0.5">
              Computed directly from the uploaded sequence (up to first 250 kb).
            </p>
          </div>
          <div className="h-[260px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={kmerChartData} margin={{ top: 8, right: 12, left: -12, bottom: 20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                <XAxis
                  dataKey="kmer"
                  tick={{ fontSize: 11, fill: '#334155', fontFamily: 'JetBrains Mono' }}
                  angle={-35}
                  textAnchor="end"
                  interval={0}
                />
                <YAxis
                  tick={{ fontSize: 11, fill: '#526071', fontFamily: 'JetBrains Mono' }}
                  unit="%"
                />
                <Tooltip
                  contentStyle={{
                    border: '1px solid #D8E0E8',
                    borderRadius: 6,
                    fontSize: 12,
                    fontFamily: 'JetBrains Mono',
                  }}
                />
                <Bar dataKey="frequencyPct" name="Frequency (%)" fill="#0B5C6E" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        {/* Feature matrix preview */}
        <section className="bg-white border border-[#D8E0E8] rounded-lg overflow-hidden flex flex-col">
          <div className="px-5 py-3.5 border-b border-[#D8E0E8]">
            <h2 className="text-[15px] font-semibold text-[#0F172A]">Model Input Feature Vector Preview</h2>
            <p className="text-[12.5px] text-[#526071] mt-0.5">
              Binary encoding schema fed into RF, XGBoost, Transformer, and GNN nodes.
            </p>
          </div>
          <div className="overflow-x-auto scientific-scroll flex-1">
            <table className="w-full text-left border-collapse text-[13px]">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#526071] text-[12px]">
                  <th className="py-2 px-4 font-medium">Feature</th>
                  <th className="py-2 px-4 font-medium">Type</th>
                  <th className="py-2 px-4 font-medium text-right">Value</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {genome.featureVectorPreview.map((feat) => (
                  <tr key={feat.featureName} className="hover:bg-[#F8FAFC]">
                    <td className="py-2 px-4 font-mono text-[12.5px] text-[#0F172A]">{feat.featureName}</td>
                    <td className="py-2 px-4 text-[12.5px] text-[#526071]">{feat.featureType}</td>
                    <td
                      className={`py-2 px-4 font-mono text-[12.5px] text-right tabular-nums font-semibold ${
                        feat.value === 1 ? 'text-[#B42318]' : 'text-[#526071]'
                      }`}
                    >
                      {feat.value}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* AMRFinderPlus command reference */}
      <section className="bg-white border border-[#D8E0E8] rounded-lg p-5">
        <h2 className="text-[14.5px] font-semibold text-[#0F172A]">
          Full Allele & Mutation Pipeline (Python Backend)
        </h2>
        <p className="text-[13px] text-[#526071] mt-1 mb-3">
          Run NCBI AMRFinderPlus against the uploaded assembly for publication-grade resistance determinant calling:
        </p>
        <pre className="p-3.5 rounded-md bg-[#0F172A] text-[#E2E8F0] font-mono text-[12px] overflow-x-auto">
          {`amrfinder --nucleotide "${genome.fileName}" --organism Neisseria_gonorrhoeae --plus --output amrfinder_out.tsv`}
        </pre>
      </section>
    </div>
  );
}
