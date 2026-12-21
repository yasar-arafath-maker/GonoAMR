import test from 'node:test';
import assert from 'node:assert/strict';
import { buildAndAuditSplit, parseMetadataCsv } from './splits';
import { METADATA_CSV_TEMPLATE } from './testFixtures';
import { buildAntibioticResultsFromScreening, generateResearchCsv } from './reports';
import { analyzeGenomeFasta } from './fasta';
import { SYNTHETIC_TEST_FASTA } from './testFixtures';

test('parseMetadataCsv rejects missing isolate_id header', () => {
  const res = parseMetadataCsv('year,lineage_mlst\n2020,ST-1');
  assert.ok(res.error);
});

test('lineage_held_out split deduplicates hashes and prevents lineage overlap', () => {
  const parsed = parseMetadataCsv(METADATA_CSV_TEMPLATE);
  assert.equal(parsed.error, undefined);
  const audit = buildAndAuditSplit(parsed.rows, 'lineage_held_out', 42, 0.25);
  assert.equal(audit.duplicateHashes.length, 1); // h0005a appears twice in template
  assert.equal(audit.duplicateOverlapTrainTest, 0);
  assert.equal(audit.lineageOverlapTrainTest, 0);
  assert.equal(audit.leakagePass, true);
});

test('temporal split enforces strict year boundary with zero violations', () => {
  const parsed = parseMetadataCsv(METADATA_CSV_TEMPLATE);
  const audit = buildAndAuditSplit(parsed.rows, 'temporal', 42, 0.25);
  assert.equal(audit.temporalViolations, 0);
  assert.equal(audit.duplicateOverlapTrainTest, 0);
  assert.equal(audit.leakagePass, true);
  assert.ok(audit.testCount > 0);
});

test('honest pending prediction builder never fabricates ML probabilities', () => {
  const { analysis } = analyzeGenomeFasta('fixture.fasta', SYNTHETIC_TEST_FASTA, { isSyntheticFixture: true });
  assert.ok(analysis);
  const results = buildAntibioticResultsFromScreening(analysis, 0.65);
  assert.equal(results.length, 3);
  for (const r of results) {
    assert.equal(r.calibratedProbability, null);
    assert.equal(r.call, 'Pending');
    assert.equal(r.lowConfidence, true);
    for (const m of r.modelComparison) {
      assert.equal(m.calibratedProbability, null);
      assert.equal(m.status, 'awaiting_backend');
    }
  }
  const csv = generateResearchCsv(analysis, results);
  assert.ok(csv.includes('NOT_COMPUTED'));
});
