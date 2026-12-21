import { jsPDF } from 'jspdf';
import type { AntibioticResult, GenomeAnalysis } from '../types/amr';
import { ANTIBIOTIC_INFO } from '../data/knowledgeGraph';

export function buildAntibioticResultsFromScreening(
  genome: GenomeAnalysis | null,
  abstainThreshold = 0.65
): AntibioticResult[] {
  const models = [
    { id: 'rf' as const, name: 'Random Forest' },
    { id: 'xgboost' as const, name: 'XGBoost' },
    { id: 'transformer' as const, name: 'Transformer' },
    { id: 'gnn' as const, name: 'GNN (PyG)' },
    { id: 'hybrid' as const, name: 'Hybrid Fusion' },
  ];

  return ANTIBIOTIC_INFO.map((drug) => {
    const matched = genome ? genome.determinants.filter((d) => d.antibiotics.includes(drug.id)) : [];
    return {
      antibiotic: drug.id,
      label: drug.label,
      classLabel: drug.classLabel,
      code: drug.code,
      breakpointNote: drug.breakpointNote,
      hybridStatus: 'awaiting_backend',
      call: 'Pending',
      calibratedProbability: null,
      lowConfidence: true,
      lowConfidenceMessage:
        'No trained ML checkpoint connected. Screened markers are provided for inspection only — confirm susceptibility by laboratory AST.',
      matchedDeterminants: matched,
      modelComparison: models.map((m) => ({
        modelId: m.id,
        modelName: m.name,
        status: 'awaiting_backend',
        call: 'Pending',
        calibratedProbability: null,
        rawScore: null,
        abstainThreshold,
        lowConfidence: true,
        note: 'Requires Python FastAPI backend with trained checkpoint.',
      })),
    };
  });
}

function escapeCsvCell(value: string | number | null | undefined): string {
  const s = value === null || value === undefined ? '' : String(value);
  if (s.includes(',') || s.includes('"') || s.includes('\n')) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

export function generateResearchCsv(genome: GenomeAnalysis, results: AntibioticResult[]): string {
  const lines: string[] = [
    'section,key_or_antibiotic,model_or_gene,status_or_variant,value_or_call,calibrated_probability,note',
  ];
  lines.push(
    ['QC', 'file_name', '', genome.overallStatus, genome.fileName, '', genome.isSyntheticFixture ? 'Synthetic fixture' : 'Uploaded FASTA']
      .map(escapeCsvCell)
      .join(',')
  );
  lines.push(
    ['QC', 'total_length_bp', '', '', genome.totalLengthBp, '', `Contigs: ${genome.contigCount}`]
      .map(escapeCsvCell)
      .join(',')
  );
  lines.push(
    ['QC', 'gc_percent', '', '', genome.gcPercent.toFixed(2), '', `N50: ${genome.n50} bp`]
      .map(escapeCsvCell)
      .join(',')
  );
  lines.push(
    ['QC', 'ambiguous_percent', '', '', genome.ambiguousPercent.toFixed(2), '', `Invalid chars: ${genome.invalidCharCount}`]
      .map(escapeCsvCell)
      .join(',')
  );

  for (const d of genome.determinants) {
    lines.push(
      ['Determinant', d.antibiotics.join(';'), d.gene, d.variant, d.detectionMethod, '', d.citation]
        .map(escapeCsvCell)
        .join(',')
    );
  }

  for (const r of results) {
    for (const m of r.modelComparison) {
      lines.push(
        [
          'Prediction',
          r.label,
          m.modelName,
          m.status,
          m.call,
          m.calibratedProbability !== null ? m.calibratedProbability.toFixed(4) : 'NOT_COMPUTED',
          m.note,
        ]
          .map(escapeCsvCell)
          .join(',')
      );
    }
  }

  return lines.join('\n');
}

export function downloadTextFile(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}

export function downloadResearchPdf(genome: GenomeAnalysis, results: AntibioticResult[]) {
  const doc = new jsPDF({ orientation: 'portrait', unit: 'pt', format: 'a4' });
  const margin = 48;
  let y = 52;

  doc.setFont('helvetica', 'bold');
  doc.setFontSize(16);
  doc.setTextColor(15, 23, 42);
  doc.text('GonoAMR Hybrid — Genomic AMR Research Report', margin, y);
  y += 18;

  doc.setFont('helvetica', 'normal');
  doc.setFontSize(9.5);
  doc.setTextColor(82, 96, 113);
  doc.text(
    `Species: Neisseria gonorrhoeae  |  Generated: ${new Date().toISOString().slice(0, 19).replace('T', ' ')} UTC`,
    margin,
    y
  );
  y += 22;

  doc.setDrawColor(216, 224, 232);
  doc.line(margin, y, 547, y);
  y += 18;

  // Research Disclaimer
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(9.5);
  doc.setTextColor(181, 71, 8);
  doc.text('RESEARCH PROTOTYPE NOTICE', margin, y);
  y += 13;
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(8.8);
  doc.setTextColor(51, 65, 85);
  const disclaimer =
    'This report is generated for computational AMR research only and does not replace laboratory antimicrobial susceptibility testing (AST) or clinical decision-making. Any ML slot marked "Pending / Awaiting Backend" has NOT been predicted by a trained model.';
  const disclaimerLines = doc.splitTextToSize(disclaimer, 499);
  doc.text(disclaimerLines, margin, y);
  y += disclaimerLines.length * 12 + 12;

  // Genome QC Summary
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(12);
  doc.setTextColor(15, 23, 42);
  doc.text('1. Genome Quality Control', margin, y);
  y += 16;

  doc.setFont('helvetica', 'normal');
  doc.setFontSize(9.5);
  doc.setTextColor(30, 41, 59);
  const qcLines = [
    `File: ${genome.fileName}${genome.isSyntheticFixture ? ' (SYNTHETIC TEST FIXTURE)' : ''}`,
    `Overall QC Status: ${genome.overallStatus.toUpperCase()}  |  Contigs: ${genome.contigCount}  |  Total Length: ${genome.totalLengthBp.toLocaleString()} bp`,
    `GC Content: ${genome.gcPercent.toFixed(2)}%  |  N50: ${genome.n50.toLocaleString()} bp  |  L50: ${genome.l50}  |  Ambiguous: ${genome.ambiguousPercent.toFixed(2)}%`,
    `Fingerprint (FNV-1a): ${genome.sha256Prefix}`,
  ];
  for (const line of qcLines) {
    doc.text(line, margin, y);
    y += 14;
  }
  y += 10;

  // Screened Determinants
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(12);
  doc.setTextColor(15, 23, 42);
  doc.text('2. Screened Resistance Determinants (Preview)', margin, y);
  y += 16;

  doc.setFont('helvetica', 'normal');
  doc.setFontSize(9);
  if (genome.determinants.length === 0) {
    doc.setTextColor(82, 96, 113);
    doc.text('No curated marker motifs matched in browser preview. Run AMRFinderPlus in Python backend for allele calling.', margin, y);
    y += 18;
  } else {
    for (const det of genome.determinants) {
      if (y > 740) {
        doc.addPage();
        y = 52;
      }
      doc.setTextColor(15, 23, 42);
      doc.setFont('helvetica', 'bold');
      doc.text(`${det.gene} — ${det.variant} (${det.antibiotics.join(', ')})`, margin, y);
      y += 12;
      doc.setFont('helvetica', 'normal');
      doc.setTextColor(71, 85, 105);
      const detLines = doc.splitTextToSize(`${det.detectionMethod} · ${det.mechanism} [${det.citation}]`, 499);
      doc.text(detLines, margin + 8, y);
      y += detLines.length * 11 + 6;
    }
  }
  y += 10;

  // Antibiotic Predictions & Model Comparison
  if (y > 680) {
    doc.addPage();
    y = 52;
  }
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(12);
  doc.setTextColor(15, 23, 42);
  doc.text('3. Multi-Antibiotic Prediction & Model Comparison', margin, y);
  y += 18;

  for (const res of results) {
    if (y > 660) {
      doc.addPage();
      y = 52;
    }
    doc.setFont('helvetica', 'bold');
    doc.setFontSize(10.5);
    doc.setTextColor(11, 92, 110);
    doc.text(
      `${res.label} (${res.code}) — Hybrid Call: ${res.call}  |  Prob: ${res.calibratedProbability !== null ? `${(res.calibratedProbability * 100).toFixed(1)}%` : 'Not computed'}`,
      margin,
      y
    );
    y += 14;
    doc.setFont('helvetica', 'normal');
    doc.setFontSize(8.8);
    doc.setTextColor(51, 65, 85);
    for (const m of res.modelComparison) {
      const probText = m.calibratedProbability !== null ? `${(m.calibratedProbability * 100).toFixed(1)}%` : '—';
      doc.text(`• ${m.modelName}: ${m.call} | Cal. Prob: ${probText} | Status: ${m.status}`, margin + 8, y);
      y += 12;
    }
    if (res.lowConfidenceMessage) {
      const msg = doc.splitTextToSize(`Note: ${res.lowConfidenceMessage}`, 490);
      doc.setTextColor(181, 71, 8);
      doc.text(msg, margin + 8, y);
      y += msg.length * 11 + 6;
    }
    y += 8;
  }

  doc.save(`gonoamr_report_${genome.sha256Prefix}.pdf`);
}
