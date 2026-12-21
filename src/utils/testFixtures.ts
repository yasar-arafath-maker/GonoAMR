import type { ImportedEvaluationBundle, ModelHyperparameters } from '../types/amr';

/**
 * Compact synthetic FASTA file strictly for testing the parser, QC engine,
 * preprocessing preview, screening highlight, evidence graph, and CSV/PDF export.
 * Explicitly labeled as NOT a clinical isolate.
 */
export const SYNTHETIC_TEST_FASTA = `>SYNTHETIC_PARSER_FIXTURE_contig_1 N.gonorrhoeae_test_only_not_clinical
ATGGCGTACGCATGGCGTCCGTTACGCGCGCGTACGCGGTACCGTTTCCACCATGAAACCCGATTTA
GCGCGCTAGCGCTAGCGCCCGGCGTTACGCCGCGCGCAAAAAGTTTTTTTTCTTATACGTTTACAAT
CGCGCGCGTACGCATGGCGCGGCGTACGCATGGCGTCCGTTACGCGCGTACGGCGACACGGCAGTTTACGACACCATC
GCGCGGCGTACGCATGGCGTCCGTTACGCGCGACAGCGCGTACGAGCGTTTCATCAACGTGGCGTA
>SYNTHETIC_PARSER_FIXTURE_contig_2 23S_rRNA_test_region_not_clinical
GCGCGCGCATGGCGTACGCATGGCGAAGGACGGAAAGACCCCGTGCACCTTTACTAGCGCGCGTTA
AAGACGGAAAGACCCCGTGCACCTTTACTACGCGCGCGGCGTACGCATGGCGTCCGTTACGCGCGT
TTGAAATCCGGCAAAGACAGCGGCTTCTACGCGCGGCGTACGCATGGCGTCCGTTACGCGCGCGCG
`;

/**
 * Example metadata CSV template illustrating the exact column contract expected
 * by the Dataset Management & Leakage Auditor. Rows are structural schema examples.
 */
export const METADATA_CSV_TEMPLATE = `isolate_id,year,lineage_mlst,accession,sequence_hash,ceftriaxone_ast,azithromycin_ast,ciprofloxacin_ast
SCHEMA_EX_001,2018,ST-1901,EXAMPLE_ONLY_1,h0001a,S,S,R
SCHEMA_EX_002,2018,ST-1901,EXAMPLE_ONLY_2,h0001b,R,S,R
SCHEMA_EX_003,2019,ST-7363,EXAMPLE_ONLY_3,h0002a,S,S,R
SCHEMA_EX_004,2019,ST-9363,EXAMPLE_ONLY_4,h0003a,S,R,S
SCHEMA_EX_005,2020,ST-7363,EXAMPLE_ONLY_5,h0002b,R,S,R
SCHEMA_EX_006,2020,ST-11428,EXAMPLE_ONLY_6,h0004a,S,R,S
SCHEMA_EX_007,2021,ST-1580,EXAMPLE_ONLY_7,h0005a,S,R,R
SCHEMA_EX_008,2021,ST-1580,EXAMPLE_ONLY_8,h0005a,S,R,R
SCHEMA_EX_009,2022,ST-8156,EXAMPLE_ONLY_9,h0006a,S,S,S
SCHEMA_EX_010,2022,ST-13871,EXAMPLE_ONLY_10,h0007a,R,R,R
SCHEMA_EX_011,2023,ST-13871,EXAMPLE_ONLY_11,h0007b,R,S,R
SCHEMA_EX_012,2023,ST-7827,EXAMPLE_ONLY_12,h0008a,S,S,S`;

export const DEFAULT_HYPERPARAMETERS: ModelHyperparameters = {
  randomSeed: 42,
  multiSeeds: [42, 1337, 2025, 77, 999],
  splitType: 'lineage_held_out',
  graphMode: 'merged',
  rfEstimators: 500,
  xgbMaxDepth: 6,
  xgbLearningRate: 0.05,
  transformerLayers: 3,
  transformerHeads: 4,
  transformerDim: 128,
  gnnArch: 'GAT',
  gnnLayers: 2,
  gnnHiddenDim: 128,
  fusionMethod: 'gated_cross_attention',
  dropout: 0.2,
  epochs: 80,
  batchSize: 64,
  learningRate: 0.0005,
  calibrationMethod: 'temperature_scaling',
  abstainThreshold: 0.65,
  classWeighting: true,
};

/**
 * Blank evaluation JSON schema emitted by `/backend/app/train.py`.
 * Contains strictly `null` metrics — zero fabricated results.
 */
export const EMPTY_EVALUATION_SCHEMA: ImportedEvaluationBundle = {
  schemaVersion: '1.0',
  datasetName: '<replace with public BioProject/Pathogenwatch cohort name>',
  evaluatedAt: '<ISO-8601 timestamp>',
  backendRunId: '<run_id>',
  metrics: [
    {
      modelId: 'hybrid',
      splitType: 'lineage_held_out',
      antibiotic: 'ceftriaxone',
      rocAuc: null,
      prAuc: null,
      f1Score: null,
      precision: null,
      recall: null,
      accuracy: null,
      ece: null,
      brierScore: null,
      ciLower95: null,
      ciUpper95: null,
      seeds: 5,
      nTest: 0,
    },
  ],
  rocCurves: [],
  calibrationCurves: [],
  confusionMatrices: [],
  notes: 'Populate by running backend/app/train.py on real laboratory-confirmed N. gonorrhoeae AST datasets.',
};
