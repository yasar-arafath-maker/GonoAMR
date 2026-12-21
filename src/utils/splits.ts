import type {
  AntibioticId,
  IsolateMetadataRow,
  SplitPartitionSummary,
  SplitType,
} from '../types/amr';

function normalizeAst(raw: string): 'R' | 'S' | 'NA' {
  const val = raw.trim().toUpperCase();
  if (val === 'R' || val === 'RESISTANT' || val === '1' || val === 'NON-SUSCEPTIBLE') return 'R';
  if (val === 'S' || val === 'SUSCEPTIBLE' || val === '0') return 'S';
  return 'NA';
}

export function parseMetadataCsv(text: string): { rows: IsolateMetadataRow[]; error?: string } {
  const lines = text
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);
  if (lines.length < 2) {
    return { rows: [], error: 'CSV must contain a header row and at least one isolate row.' };
  }

  const delimiter = lines[0].includes('\t') ? '\t' : ',';
  const headers = lines[0].split(delimiter).map((h) => h.trim().toLowerCase());

  const findIdx = (candidates: string[]) =>
    headers.findIndex((h) => candidates.some((c) => h === c || h.includes(c)));

  const idIdx = findIdx(['isolate_id', 'sample_id', 'isolate', 'id']);
  const yearIdx = findIdx(['year', 'collection_year', 'date']);
  const lineageIdx = findIdx(['lineage_mlst', 'mlst', 'lineage', 'clade', 'ng_mast', 'st']);
  const accIdx = findIdx(['accession', 'biosample', 'run']);
  const hashIdx = findIdx(['sequence_hash', 'sha256', 'hash', 'mash_cluster']);
  const croIdx = findIdx(['ceftriaxone', 'cro']);
  const azmIdx = findIdx(['azithromycin', 'azm']);
  const cipIdx = findIdx(['ciprofloxacin', 'cip']);

  if (idIdx === -1) {
    return {
      rows: [],
      error: 'Missing required column: isolate_id (or sample_id).',
    };
  }

  const rows: IsolateMetadataRow[] = [];
  for (let i = 1; i < lines.length; i++) {
    const cols = lines[i].split(delimiter).map((c) => c.trim());
    const isolateId = cols[idIdx] || '';
    if (!isolateId) continue;
    const rawYear = yearIdx !== -1 ? Number.parseInt(cols[yearIdx], 10) : Number.NaN;
    rows.push({
      isolateId,
      year: Number.isFinite(rawYear) ? rawYear : null,
      lineageMlst: lineageIdx !== -1 && cols[lineageIdx] ? cols[lineageIdx] : 'Unknown',
      accession: accIdx !== -1 ? cols[accIdx] || '' : '',
      sequenceHash: hashIdx !== -1 ? cols[hashIdx] || '' : '',
      ceftriaxoneAst: croIdx !== -1 ? normalizeAst(cols[croIdx] || '') : 'NA',
      azithromycinAst: azmIdx !== -1 ? normalizeAst(cols[azmIdx] || '') : 'NA',
      ciprofloxacinAst: cipIdx !== -1 ? normalizeAst(cols[cipIdx] || '') : 'NA',
    });
  }

  if (rows.length < 4) {
    return { rows: [], error: 'Need at least 4 valid isolate rows to build and audit splits.' };
  }

  return { rows };
}

function seededRand(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (Math.imul(1664525, s) + 1013904223) >>> 0;
    return s / 0x100000000;
  };
}

function shuffleWithSeed<T>(items: T[], seed: number): T[] {
  const arr = [...items];
  const rand = seededRand(seed);
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

export function buildAndAuditSplit(
  rows: IsolateMetadataRow[],
  splitType: SplitType,
  seed = 42,
  testRatio = 0.25
): SplitPartitionSummary {
  // Identify duplicates across the full dataset before splitting
  const idCounts = new Map<string, number>();
  const hashCounts = new Map<string, number>();
  for (const r of rows) {
    idCounts.set(r.isolateId, (idCounts.get(r.isolateId) || 0) + 1);
    if (r.sequenceHash) {
      hashCounts.set(r.sequenceHash, (hashCounts.get(r.sequenceHash) || 0) + 1);
    }
  }
  const duplicateIsolateIds = [...idCounts.entries()].filter(([, c]) => c > 1).map(([id]) => id);
  const duplicateHashes = [...hashCounts.entries()].filter(([, c]) => c > 1).map(([h]) => h);

  // Deduplicate by isolateId + sequenceHash when computing leakage-safe partitions
  const seenKeys = new Set<string>();
  const uniqueRows: IsolateMetadataRow[] = [];
  for (const r of rows) {
    const key = r.sequenceHash ? `h:${r.sequenceHash}` : `id:${r.isolateId}`;
    if (seenKeys.has(key)) continue;
    seenKeys.add(key);
    uniqueRows.push(r);
  }

  const assignmentMap = new Map<string, 'train' | 'val' | 'test'>();
  let temporalCutoffYear: number | null = null;

  if (splitType === 'random') {
    const shuffled = shuffleWithSeed(uniqueRows, seed);
    const testN = Math.max(1, Math.round(shuffled.length * testRatio));
    const valN = Math.max(1, Math.round(shuffled.length * 0.15));
    shuffled.forEach((row, idx) => {
      if (idx < testN) assignmentMap.set(row.isolateId, 'test');
      else if (idx < testN + valN && idx < shuffled.length - 1) assignmentMap.set(row.isolateId, 'val');
      else assignmentMap.set(row.isolateId, 'train');
    });
  } else if (splitType === 'lineage_held_out') {
    const lineages = shuffleWithSeed([...new Set(uniqueRows.map((r) => r.lineageMlst))], seed);
    const testLineageCount = Math.max(1, Math.round(lineages.length * testRatio));
    const valLineageCount = lineages.length >= 4 ? Math.max(1, Math.round(lineages.length * 0.15)) : 0;
    const testSet = new Set(lineages.slice(0, testLineageCount));
    const valSet = new Set(lineages.slice(testLineageCount, testLineageCount + valLineageCount));
    for (const row of uniqueRows) {
      if (testSet.has(row.lineageMlst)) assignmentMap.set(row.isolateId, 'test');
      else if (valSet.has(row.lineageMlst)) assignmentMap.set(row.isolateId, 'val');
      else assignmentMap.set(row.isolateId, 'train');
    }
  } else {
    const years = uniqueRows
      .map((r) => r.year)
      .filter((y): y is number => y !== null)
      .sort((a, b) => a - b);
    const cutoffIdx = Math.max(0, Math.floor(years.length * (1 - testRatio)) - 1);
    temporalCutoffYear = years.length > 0 ? years[cutoffIdx] : null;
    for (const row of uniqueRows) {
      if (row.year !== null && temporalCutoffYear !== null && row.year > temporalCutoffYear) {
        assignmentMap.set(row.isolateId, 'test');
      } else if (row.year !== null && temporalCutoffYear !== null && row.year === temporalCutoffYear) {
        assignmentMap.set(row.isolateId, 'val');
      } else {
        assignmentMap.set(row.isolateId, 'train');
      }
    }
    // Ensure non-empty test partition if all years equal cutoff
    const hasTest = [...assignmentMap.values()].some((p) => p === 'test');
    if (!hasTest && years.length > 0) {
      const maxYear = years[years.length - 1];
      temporalCutoffYear = maxYear - 1;
      for (const row of uniqueRows) {
        if (row.year === maxYear) assignmentMap.set(row.isolateId, 'test');
      }
    }
  }

  const assignments = uniqueRows.map((row) => ({
    isolateId: row.isolateId,
    partition: assignmentMap.get(row.isolateId) || 'train',
    lineageMlst: row.lineageMlst,
    year: row.year,
  }));

  const trainRows = uniqueRows.filter((r) => assignmentMap.get(r.isolateId) === 'train');
  const valRows = uniqueRows.filter((r) => assignmentMap.get(r.isolateId) === 'val');
  const testRows = uniqueRows.filter((r) => assignmentMap.get(r.isolateId) === 'test');

  const trainLineages = new Set(trainRows.map((r) => r.lineageMlst));
  const testLineagesSet = new Set(testRows.map((r) => r.lineageMlst));
  let lineageOverlapTrainTest = 0;
  for (const lin of testLineagesSet) {
    if (trainLineages.has(lin)) lineageOverlapTrainTest++;
  }

  const trainHashes = new Set(trainRows.map((r) => r.sequenceHash).filter(Boolean));
  let duplicateOverlapTrainTest = 0;
  for (const r of testRows) {
    if (r.sequenceHash && trainHashes.has(r.sequenceHash)) {
      duplicateOverlapTrainTest++;
    }
  }

  let temporalViolations = 0;
  if (splitType === 'temporal' && temporalCutoffYear !== null) {
    for (const r of trainRows) {
      if (r.year !== null && r.year > temporalCutoffYear) temporalViolations++;
    }
    for (const r of testRows) {
      if (r.year !== null && r.year <= temporalCutoffYear) temporalViolations++;
    }
  }

  const antibioticBalance: Record<
    AntibioticId,
    { trainR: number; trainS: number; testR: number; testS: number }
  > = {
    ceftriaxone: { trainR: 0, trainS: 0, testR: 0, testS: 0 },
    azithromycin: { trainR: 0, trainS: 0, testR: 0, testS: 0 },
    ciprofloxacin: { trainR: 0, trainS: 0, testR: 0, testS: 0 },
  };

  const countBalance = (subset: IsolateMetadataRow[], side: 'train' | 'test') => {
    for (const r of subset) {
      if (r.ceftriaxoneAst === 'R') antibioticBalance.ceftriaxone[side === 'train' ? 'trainR' : 'testR']++;
      if (r.ceftriaxoneAst === 'S') antibioticBalance.ceftriaxone[side === 'train' ? 'trainS' : 'testS']++;
      if (r.azithromycinAst === 'R') antibioticBalance.azithromycin[side === 'train' ? 'trainR' : 'testR']++;
      if (r.azithromycinAst === 'S') antibioticBalance.azithromycin[side === 'train' ? 'trainS' : 'testS']++;
      if (r.ciprofloxacinAst === 'R') antibioticBalance.ciprofloxacin[side === 'train' ? 'trainR' : 'testR']++;
      if (r.ciprofloxacinAst === 'S') antibioticBalance.ciprofloxacin[side === 'train' ? 'trainS' : 'testS']++;
    }
  };
  countBalance(trainRows, 'train');
  countBalance(testRows, 'test');

  const leakagePass =
    duplicateOverlapTrainTest === 0 &&
    (splitType !== 'lineage_held_out' || lineageOverlapTrainTest === 0) &&
    (splitType !== 'temporal' || temporalViolations === 0);

  return {
    splitType,
    trainCount: trainRows.length,
    valCount: valRows.length,
    testCount: testRows.length,
    duplicateIsolateIds,
    duplicateHashes,
    lineageOverlapTrainTest,
    duplicateOverlapTrainTest,
    temporalViolations,
    temporalCutoffYear,
    testLineages: [...testLineagesSet],
    antibioticBalance,
    assignments,
    leakagePass,
  };
}
