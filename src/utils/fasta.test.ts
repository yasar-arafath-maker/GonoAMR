import test from 'node:test';
import assert from 'node:assert/strict';
import { analyzeGenomeFasta, computeN50AndL50, parseFastaText } from './fasta';
import { SYNTHETIC_TEST_FASTA } from './testFixtures';

test('parseFastaText rejects empty and non-FASTA input', () => {
  assert.ok(parseFastaText('').error);
  assert.ok(parseFastaText('ACGTACGT').error);
});

test('computeN50AndL50 calculates standard assembly metrics', () => {
  const { n50, l50 } = computeN50AndL50([100, 300, 200, 400]);
  assert.equal(n50, 300);
  assert.equal(l50, 2);
});

test('analyzeGenomeFasta parses synthetic fixture and flags expected marker motifs honestly', () => {
  const res = analyzeGenomeFasta('fixture.fasta', SYNTHETIC_TEST_FASTA, { isSyntheticFixture: true });
  assert.equal(res.error, undefined);
  assert.ok(res.analysis);
  assert.equal(res.analysis.isSyntheticFixture, true);
  assert.equal(res.analysis.contigCount, 2);
  assert.ok(res.analysis.totalLengthBp > 300);
  assert.ok(res.analysis.gcPercent > 40 && res.analysis.gcPercent < 70);
  // Fixture intentionally smaller than ~2.15 Mb N. gonorrhoeae genome -> QC gate must fail length check
  assert.equal(res.analysis.overallStatus, 'fail');
  const genes = new Set(res.analysis.determinants.map((d) => d.gene));
  assert.ok(genes.has('penA'));
  assert.ok(genes.has('mtrR'));
  assert.ok(genes.has('gyrA'));
  assert.ok(genes.has('parC'));
  assert.ok(genes.has('23S rRNA'));
  assert.ok(genes.has('porB'));
});

test('analyzeGenomeFasta detects non-IUPAC invalid characters', () => {
  const bad = '>contig1\nACGT1234ZZZZZZZZZZZZZZZZZZZZZ';
  const res = analyzeGenomeFasta('bad.fasta', bad);
  assert.ok(res.analysis);
  assert.ok(res.analysis.invalidCharCount > 20);
  const alphabetCheck = res.analysis.checks.find((c) => c.id === 'alphabet');
  assert.equal(alphabetCheck?.status, 'fail');
});
