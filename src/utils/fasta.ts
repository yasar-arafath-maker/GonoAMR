import type {
  ContigRecord,
  GenomeAnalysis,
  KmerSummary,
  QualityCheckItem,
  QualityStatus,
  ScreenedDeterminant,
} from '../types/amr';

const IUPAC_DNA = new Set(['A', 'C', 'G', 'T', 'N', 'R', 'Y', 'S', 'W', 'K', 'M', 'B', 'D', 'H', 'V']);
const CANONICAL_DNA = new Set(['A', 'C', 'G', 'T']);

// Known motif signatures for transparent browser-side screening preview ONLY.
// These do NOT replace NCBI AMRFinderPlus allele calling in the Python backend.
const MARKER_SIGNATURES: Array<{
  id: string;
  gene: string;
  variant: string;
  motif: string;
  headerPattern: RegExp;
  antibiotics: Array<'ceftriaxone' | 'azithromycin' | 'ciprofloxacin'>;
  mechanism: string;
  citation: string;
  evidenceNote: string;
}> = [
  {
    id: 'pena_mosaic',
    gene: 'penA',
    variant: 'Mosaic-like motif (screen)',
    motif: 'GGTACCGTTTCCACCATGAAACCCGATTTA',
    headerPattern: /penA[_-]?(?:mosaic|XXXIV|FC428|A501|G545)/i,
    antibiotics: ['ceftriaxone'],
    mechanism: 'Altered PBP2 transpeptidase domain lowering cephalosporin affinity.',
    citation: 'Yahara et al., 2021',
    evidenceNote: 'Requires AMRFinderPlus / NG-STAR allele confirmation for mosaic classification.',
  },
  {
    id: 'mtrr_promoter',
    gene: 'mtrR',
    variant: 'Promoter -35A del marker (screen)',
    motif: 'AAAAAGTTTTTTTTCTTATACGTTTACAAT',
    headerPattern: /mtrR[_-]?(?:-35|35del|G45D|H105Y|mosaic)/i,
    antibiotics: ['ceftriaxone', 'azithromycin'],
    mechanism: 'Derepression of MtrCDE efflux pump increasing macrolide and cephalosporin MIC.',
    citation: 'Mendes, de Souza & Bahia, 2025',
    evidenceNote: 'Preview screen checks annotated locus or fixture motif; confirm via AMRFinderPlus.',
  },
  {
    id: '23s_a2059g',
    gene: '23S rRNA',
    variant: 'A2059G marker (screen)',
    motif: 'AAGACGGAAAGACCCCGTGCACCTTTACTA',
    headerPattern: /23S[_-]?(?:A2059G|C2611T)/i,
    antibiotics: ['azithromycin'],
    mechanism: '50S ribosomal subunit target modification conferring azithromycin resistance.',
    citation: 'Mlynarczyk-Bonikowska et al., 2022',
    evidenceNote: 'Copy-number resolution (1–4 alleles) requires full-read/Python AMRFinderPlus pipeline.',
  },
  {
    id: 'gyra_s91f',
    gene: 'gyrA',
    variant: 'S91F QRDR marker (screen)',
    motif: 'TACGGCGACACGGCAGTTTACGACACCATC',
    headerPattern: /gyrA[_-]?(?:S91F|D95[AGN])/i,
    antibiotics: ['ciprofloxacin'],
    mechanism: 'DNA gyrase QRDR substitution disrupting fluoroquinolone binding.',
    citation: 'Mendes, de Souza & Bahia, 2025',
    evidenceNote: 'Confirm exact codon substitution against FA1090 reference via AMRFinderPlus.',
  },
  {
    id: 'parc_s87r',
    gene: 'parC',
    variant: 'S87R / D86N QRDR marker (screen)',
    motif: 'GACAGCGCGTACGAGCGTTTCATCAACGTG',
    headerPattern: /parC[_-]?(?:D86N|S87[RI]|S88P|E91[KG])/i,
    antibiotics: ['ciprofloxacin'],
    mechanism: 'Secondary topoisomerase IV QRDR substitution elevating ciprofloxacin MIC.',
    citation: 'Mendes, de Souza & Bahia, 2025',
    evidenceNote: 'Frequently co-occurs with gyrA S91F in fluoroquinolone-resistant lineages.',
  },
  {
    id: 'porb_g120k',
    gene: 'porB',
    variant: 'G120/A121 loop-3 marker (screen)',
    motif: 'TTGAAATCCGGCAAAGACAGCGGCTTCTAC',
    headerPattern: /porB[_-]?(?:G120|A121|penB)/i,
    antibiotics: ['ceftriaxone', 'azithromycin'],
    mechanism: 'PorB1b outer membrane porin modification restricting antibiotic entry.',
    citation: 'Mlynarczyk-Bonikowska et al., 2022',
    evidenceNote: 'Epistatic modifier; clinical effect depends on co-present mtrR and penA alleles.',
  },
  {
    id: 'pona_l421p',
    gene: 'ponA',
    variant: 'L421P marker (screen)',
    motif: 'GTTTCCGCCGATCCGTACAAACGCCTGCTG',
    headerPattern: /ponA[_-]?L421P/i,
    antibiotics: ['ceftriaxone'],
    mechanism: 'PBP1 substitution reducing beta-lactam acylation kinetics.',
    citation: 'Mlynarczyk-Bonikowska et al., 2022',
    evidenceNote: 'Accessory beta-lactam resistance determinant.',
  },
];

export interface ParsedContigRaw {
  id: string;
  header: string;
  sequence: string;
}

export function parseFastaText(content: string): { contigs: ParsedContigRaw[]; error?: string } {
  const trimmed = content.trim();
  if (!trimmed) {
    return { contigs: [], error: 'FASTA file is empty.' };
  }
  if (!trimmed.startsWith('>')) {
    return {
      contigs: [],
      error: 'Invalid FASTA format: file must begin with a ">" header line.',
    };
  }

  const lines = trimmed.split(/\r?\n/);
  const contigs: ParsedContigRaw[] = [];
  let currentHeader = '';
  let seqChunks: string[] = [];

  const flush = () => {
    if (!currentHeader) return;
    const rawId = currentHeader.split(/\s+/)[0] || `contig_${contigs.length + 1}`;
    const sequence = seqChunks.join('').toUpperCase().replace(/\s+/g, '');
    contigs.push({ id: rawId, header: currentHeader, sequence });
  };

  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line || line.startsWith(';')) continue;
    if (line.startsWith('>')) {
      flush();
      currentHeader = line.slice(1).trim() || `contig_${contigs.length + 1}`;
      seqChunks = [];
    } else {
      seqChunks.push(line);
    }
  }
  flush();

  if (contigs.length === 0) {
    return { contigs: [], error: 'No FASTA contig records could be parsed.' };
  }
  if (contigs.every((c) => c.sequence.length === 0)) {
    return { contigs: [], error: 'FASTA headers were found, but all sequences are empty.' };
  }

  return { contigs };
}

export function computeN50AndL50(lengths: number[]): { n50: number; l50: number } {
  const sorted = [...lengths].filter((l) => l > 0).sort((a, b) => b - a);
  if (sorted.length === 0) return { n50: 0, l50: 0 };
  const total = sorted.reduce((acc, l) => acc + l, 0);
  const half = total / 2;
  let running = 0;
  for (let i = 0; i < sorted.length; i++) {
    running += sorted[i];
    if (running >= half) {
      return { n50: sorted[i], l50: i + 1 };
    }
  }
  return { n50: sorted[sorted.length - 1], l50: sorted.length };
}

export function computeKmerSummary(sequences: string[], k = 4): KmerSummary {
  const counts = new Map<string, number>();
  let totalKmers = 0;
  let gCount = 0;
  let cCount = 0;
  const maxSampleBases = 250000;
  let sampled = 0;

  for (const seq of sequences) {
    if (sampled >= maxSampleBases) break;
    const slice = seq.slice(0, maxSampleBases - sampled);
    sampled += slice.length;
    for (let i = 0; i < slice.length; i++) {
      const ch = slice[i];
      if (ch === 'G') gCount++;
      else if (ch === 'C') cCount++;
      if (i <= slice.length - k) {
        const kmer = slice.slice(i, i + k);
        let valid = true;
        for (let j = 0; j < k; j++) {
          if (!CANONICAL_DNA.has(kmer[j])) {
            valid = false;
            break;
          }
        }
        if (valid) {
          counts.set(kmer, (counts.get(kmer) || 0) + 1);
          totalKmers++;
        }
      }
    }
  }

  const topKmers = [...counts.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, 12)
    .map(([kmer, count]) => ({
      kmer,
      count,
      frequency: totalKmers > 0 ? count / totalKmers : 0,
    }));

  const gcSum = gCount + cCount;
  const gcSkew = gcSum > 0 ? (gCount - cCount) / gcSum : 0;

  return { k, totalKmers, topKmers, gcSkew };
}

function fastDeterministicHash(input: string): string {
  // Pure JS 64-bit-like hex fingerprint (FNV-1a double pass) for browser & Node unit test parity
  let h1 = 0x811c9dc5;
  let h2 = 0x9e3779b9;
  for (let i = 0; i < input.length; i++) {
    const ch = input.charCodeAt(i);
    h1 ^= ch;
    h1 = Math.imul(h1, 0x01000193);
    h2 ^= ch + ((h1 >>> 16) & 0xff);
    h2 = Math.imul(h2, 0x85ebca6b);
  }
  return (h1 >>> 0).toString(16).padStart(8, '0') + (h2 >>> 0).toString(16).padStart(8, '0');
}

export function analyzeGenomeFasta(
  fileName: string,
  fileContent: string,
  options?: { isSyntheticFixture?: boolean }
): { analysis?: GenomeAnalysis; error?: string } {
  const { contigs: rawContigs, error } = parseFastaText(fileContent);
  if (error) {
    return { error };
  }

  const contigs: ContigRecord[] = [];
  let totalLengthBp = 0;
  let totalGC = 0;
  let totalCanonical = 0;
  let totalAmbiguous = 0;
  let totalInvalid = 0;

  for (const rc of rawContigs) {
    let gc = 0;
    let canonical = 0;
    let amb = 0;
    let inv = 0;
    const seq = rc.sequence;
    for (let i = 0; i < seq.length; i++) {
      const ch = seq[i];
      if (ch === 'G' || ch === 'C') {
        gc++;
        canonical++;
      } else if (ch === 'A' || ch === 'T') {
        canonical++;
      } else if (IUPAC_DNA.has(ch)) {
        amb++;
      } else {
        inv++;
      }
    }
    totalLengthBp += seq.length;
    totalGC += gc;
    totalCanonical += canonical;
    totalAmbiguous += amb;
    totalInvalid += inv;
    contigs.push({
      id: rc.id,
      header: rc.header,
      length: seq.length,
      gcPercent: seq.length > 0 ? (gc / seq.length) * 100 : 0,
      ambiguousCount: amb,
      invalidChars: inv,
    });
  }

  const lengths = contigs.map((c) => c.length);
  const { n50, l50 } = computeN50AndL50(lengths);
  const longestContig = Math.max(...lengths);
  const shortestContig = Math.min(...lengths);
  const meanContigLength = totalLengthBp / contigs.length;
  const gcPercent = totalLengthBp > 0 ? (totalGC / totalLengthBp) * 100 : 0;
  const ambiguousPercent = totalLengthBp > 0 ? (totalAmbiguous / totalLengthBp) * 100 : 0;
  const canonicalDnaPercent = totalLengthBp > 0 ? (totalCanonical / totalLengthBp) * 100 : 0;

  const isSyntheticFixture =
    Boolean(options?.isSyntheticFixture) ||
    rawContigs.some((c) => /synthetic|test_fixture|parser_fixture/i.test(c.header));

  // Quality checks calibrated to Neisseria gonorrhoeae (~2.15–2.25 Mb, ~52.4–52.7% GC)
  const checks: QualityCheckItem[] = [];
  const warnings: string[] = [];

  const formatStatus: QualityStatus = totalInvalid === 0 ? 'pass' : totalInvalid <= 20 ? 'warn' : 'fail';
  checks.push({
    id: 'alphabet',
    label: 'Nucleotide Alphabet Integrity',
    value: `${canonicalDnaPercent.toFixed(2)}% canonical`,
    expected: '100% IUPAC DNA (0 invalid)',
    status: formatStatus,
    detail:
      totalInvalid === 0
        ? 'All characters conform to IUPAC nucleotide encoding.'
        : `${totalInvalid} non-IUPAC character(s) detected; verify this is nucleotide FASTA (not amino acid FAA).`,
  });
  if (formatStatus !== 'pass') {
    warnings.push(`Detected ${totalInvalid} non-IUPAC nucleotide character(s).`);
  }

  const lenStatus: QualityStatus =
    totalLengthBp >= 1_900_000 && totalLengthBp <= 2_500_000
      ? 'pass'
      : totalLengthBp >= 1_000_000
        ? 'warn'
        : 'fail';
  checks.push({
    id: 'genome_size',
    label: 'Assembly Length (N. gonorrhoeae check)',
    value: `${(totalLengthBp / 1_000_000).toFixed(4)} Mb (${totalLengthBp.toLocaleString()} bp)`,
    expected: '1.90–2.50 Mb (ref. ~2.15 Mb)',
    status: lenStatus,
    detail:
      lenStatus === 'pass'
        ? 'Assembly length falls inside the expected N. gonorrhoeae range.'
        : isSyntheticFixture
          ? 'Truncated synthetic parser fixture detected; full assemblies should be ~2.15 Mb.'
          : 'Assembly size deviates from typical N. gonorrhoeae genome (~2.15 Mb); check completeness or contamination.',
  });
  if (lenStatus !== 'pass') {
    warnings.push(
      isSyntheticFixture
        ? 'Synthetic test fixture is intentionally compact for browser validation testing.'
        : `Genome length (${totalLengthBp.toLocaleString()} bp) is outside 1.90–2.50 Mb reference range.`
    );
  }

  const gcStatus: QualityStatus =
    gcPercent >= 50.0 && gcPercent <= 55.0 ? 'pass' : gcPercent >= 46.0 && gcPercent <= 58.0 ? 'warn' : 'fail';
  checks.push({
    id: 'gc_content',
    label: 'GC Content',
    value: `${gcPercent.toFixed(2)}%`,
    expected: '50.0–55.0% (ref. ~52.5%)',
    status: gcStatus,
    detail:
      gcStatus === 'pass'
        ? 'GC content is consistent with N. gonorrhoeae.'
        : 'GC content falls outside typical N. gonorrhoeae bounds; confirm species with Mash/Kraken2 in Python backend.',
  });
  if (gcStatus !== 'pass') {
    warnings.push(`GC content (${gcPercent.toFixed(2)}%) differs from expected ~52.5% for N. gonorrhoeae.`);
  }

  const ambStatus: QualityStatus = ambiguousPercent <= 1.0 ? 'pass' : ambiguousPercent <= 5.0 ? 'warn' : 'fail';
  checks.push({
    id: 'ambiguous',
    label: 'Ambiguous Bases (N / IUPAC)',
    value: `${ambiguousPercent.toFixed(2)}% (${totalAmbiguous.toLocaleString()} bp)`,
    expected: '≤ 1.0%',
    status: ambStatus,
    detail:
      ambStatus === 'pass'
        ? 'Low rate of ambiguous nucleotide calls.'
        : 'Elevated ambiguous bases can interfere with resistance allele calling.',
  });

  const contigStatus: QualityStatus = contigs.length <= 200 ? 'pass' : contigs.length <= 500 ? 'warn' : 'fail';
  checks.push({
    id: 'fragmentation',
    label: 'Contig Fragmentation',
    value: `${contigs.length} contigs · N50 ${n50.toLocaleString()} bp`,
    expected: '≤ 200 contigs',
    status: contigStatus,
    detail:
      contigStatus === 'pass'
        ? `Assembly contiguity within standard draft range (L50 = ${l50}).`
        : `High contig count (${contigs.length}); fragmented genes may break AMRFinderPlus mutation calling.`,
  });

  const overallStatus: QualityStatus = checks.some((c) => c.status === 'fail')
    ? 'fail'
    : checks.some((c) => c.status === 'warn')
      ? 'warn'
      : 'pass';

  // Transparent deterministic marker screening preview
  const determinants: ScreenedDeterminant[] = [];
  for (const sig of MARKER_SIGNATURES) {
    let matchedContig: ContigRecord | undefined;
    let position: number | undefined;
    let detectionMethod: 'motif_screen' | 'header_annotation' | null = null;

    for (const rc of rawContigs) {
      const idx = rc.sequence.indexOf(sig.motif);
      if (idx !== -1) {
        matchedContig = contigs.find((c) => c.id === rc.id);
        position = idx + 1;
        detectionMethod = 'motif_screen';
        break;
      }
      if (sig.headerPattern.test(rc.header)) {
        matchedContig = contigs.find((c) => c.id === rc.id);
        detectionMethod = 'header_annotation';
        break;
      }
    }

    if (matchedContig && detectionMethod) {
      determinants.push({
        id: sig.id,
        gene: sig.gene,
        variant: sig.variant,
        antibiotics: sig.antibiotics,
        mechanism: sig.mechanism,
        detectionMethod,
        confidenceLabel:
          detectionMethod === 'motif_screen'
            ? 'Preview motif match (confirm w/ AMRFinderPlus)'
            : 'FASTA header annotation (confirm w/ AMRFinderPlus)',
        knownMarker: true,
        evidenceNote: sig.evidenceNote,
        contigId: matchedContig.id,
        position,
        citation: sig.citation,
      });
    }
  }

  const featureVectorPreview = MARKER_SIGNATURES.map((sig) => {
    const found = determinants.some((d) => d.id === sig.id);
    return {
      featureName: `${sig.gene}:${sig.variant.split(' ')[0]}`,
      gene: sig.gene,
      featureType: (sig.gene === '23S rRNA' || sig.gene === 'gyrA' || sig.gene === 'parC'
        ? 'mutation'
        : sig.gene === 'penA'
          ? 'allele'
          : 'presence_absence') as 'allele' | 'mutation' | 'presence_absence',
      value: found ? 1 : 0,
      source: 'browser_preview_screen',
    };
  });

  const kmerSummary = computeKmerSummary(
    rawContigs.map((c) => c.sequence),
    4
  );

  const speciesCheckNote = isSyntheticFixture
    ? 'Synthetic test fixture loaded — species confirmation requires a full WGS assembly and Python Mash/AMRFinderPlus verification.'
    : lenStatus === 'pass' && gcStatus === 'pass'
      ? 'Assembly length and GC% are consistent with N. gonorrhoeae; taxonomic confirmation requires Mash/Kraken2 via the Python FastAPI backend.'
      : 'Assembly length or GC% deviates from N. gonorrhoeae reference bounds — confirm species before interpreting AMR markers.';

  return {
    analysis: {
      id: `genome_${fastDeterministicHash(`${fileName}_${totalLengthBp}_${contigs.length}`)}`,
      fileName,
      fileSizeBytes: fileContent.length,
      uploadedAt: new Date().toISOString(),
      isSyntheticFixture,
      contigCount: contigs.length,
      totalLengthBp,
      gcPercent,
      n50,
      l50,
      longestContig,
      shortestContig,
      meanContigLength,
      ambiguousBaseCount: totalAmbiguous,
      ambiguousPercent,
      invalidCharCount: totalInvalid,
      canonicalDnaPercent,
      overallStatus,
      speciesCheckNote,
      checks,
      contigs: contigs.slice(0, 100),
      determinants,
      kmerSummary,
      featureVectorPreview,
      sha256Prefix: fastDeterministicHash(fileContent),
      warnings,
    },
  };
}
