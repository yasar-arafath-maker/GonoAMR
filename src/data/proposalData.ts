import type { CapabilityTier, ModuleKey } from '../types/amr';

export interface CapabilityItem {
  moduleKey: ModuleKey;
  label: string;
  tier: CapabilityTier;
  browserNow: string;
  pythonBackend: string;
}

export const MODULE_CAPABILITIES: CapabilityItem[] = [
  {
    moduleKey: 'upload',
    label: 'Genome Upload & Validation',
    tier: 'functional',
    browserNow: 'Full FASTA parsing, multi-contig stats, N50/L50, GC%, IUPAC & length QC gates.',
    pythonBackend: 'Biopython assembly validation + Mash/Kraken2 exact species confirmation.',
  },
  {
    moduleKey: 'preprocess',
    label: 'Genomic Preprocessing',
    tier: 'hybrid',
    browserNow: 'k-mer preview, GC skew, curated motif/annotation determinant screening & CSV/JSON export.',
    pythonBackend: 'NCBI AMRFinderPlus allele calling, Prodigal ORF prediction & full feature matrix.',
  },
  {
    moduleKey: 'datasets',
    label: 'Dataset Management',
    tier: 'functional',
    browserNow: 'Metadata CSV importer, duplicate audit, Random / Clade-held-out / Temporal split verification.',
    pythonBackend: 'Automated ENA/NCBI/Pathogenwatch download, Mash clone clustering & AST harmonization.',
  },
  {
    moduleKey: 'training',
    label: 'Model Training',
    tier: 'backend_required',
    browserNow: 'Hyperparameter studio, ablation matrix & downloadable CLI training config JSON.',
    pythonBackend: 'PyTorch Transformer, PyG GNN, Hybrid fusion, RF, XGBoost & temperature calibration.',
  },
  {
    moduleKey: 'inference',
    label: 'Model Inference & Reports',
    tier: 'hybrid',
    browserNow: 'Screening summary, honest 5-model schema, low-confidence flag & PDF/CSV report export.',
    pythonBackend: 'Calibrated multi-antibiotic inference from trained checkpoints via FastAPI `/infer`.',
  },
  {
    moduleKey: 'xai',
    label: 'Explainable AI',
    tier: 'hybrid',
    browserNow: 'Interactive curated gene-mutation graph, literature citations & screened-node highlights.',
    pythonBackend: 'Trained Transformer attention rollout, GNNExplainer edge masks & SHAP values.',
  },
  {
    moduleKey: 'dashboard',
    label: 'Research Dashboard',
    tier: 'hybrid',
    browserNow: 'Proposal literature review, 15-week flow & real JSON evaluation importer (ROC/ECE/CM).',
    pythonBackend: 'Live streaming of multi-seed evaluation bundles & paired significance tests.',
  },
  {
    moduleKey: 'experiments',
    label: 'Experiment Management',
    tier: 'functional',
    browserNow: 'Persistent experiment registry, config diffs, status tracking & JSON export.',
    pythonBackend: 'MLflow / checkpoint artifact tracking linked to real training run IDs.',
  },
];

export interface LiteratureRow {
  no: number;
  title: string;
  year: number;
  author: string;
  relevance: string;
}

export const LITERATURE_REVIEW: LiteratureRow[] = [
  {
    no: 1,
    title: 'Emergence and evolution of antimicrobial resistance genes and mutations in N. gonorrhoeae',
    year: 2021,
    author: 'Yahara et al.',
    relevance: 'Genomic variants and markers as predictive features',
  },
  {
    no: 2,
    title: 'Molecular mechanisms of drug resistance and epidemiology of multidrug-resistant N. gonorrhoeae',
    year: 2022,
    author: 'Mlynarczyk-Bonikowska et al.',
    relevance: 'Selecting and interpreting resistance genes',
  },
  {
    no: 3,
    title: 'Frequency of mutations in penA, mtrR, gyrA and parC genes of N. gonorrhoeae',
    year: 2025,
    author: 'Mendes, de Souza, Bahia',
    relevance: 'Gene-level features for ceftriaxone, azithromycin, ciprofloxacin',
  },
  {
    no: 4,
    title: 'Machine learning models in predicting AMR in gonorrhea: systematic review and meta-analysis',
    year: 2026,
    author: 'Innocent et al.',
    relevance: 'Supports ML; needs broader validation and standard pipelines',
  },
  {
    no: 5,
    title: 'Deep learning-enabled discovery of antibiotics effective against N. gonorrhoeae',
    year: 2026,
    author: 'PubMed/PMC record',
    relevance: 'GNN feasibility; drug discovery, not genome-based AMR',
  },
  {
    no: 6,
    title: 'Semi-Supervised Classification with Graph Convolutional Networks',
    year: 2017,
    author: 'Kipf, Welling',
    relevance: 'Basis of the GNN component',
  },
];

export interface MethodologyStage {
  week: string;
  stage: string;
  activities: string;
}

export const METHODOLOGY_TIMELINE: MethodologyStage[] = [
  {
    week: 'Wk 1',
    stage: 'Scope',
    activities: 'Fix N. gonorrhoeae and three drugs; state research question and hypotheses.',
  },
  {
    week: 'Wk 2–3',
    stage: 'Data',
    activities: 'Collect genomes, labels and metadata; call mutations and alleles (AMRFinderPlus); build feature matrix.',
  },
  {
    week: 'Wk 3',
    stage: 'Splits',
    activities: 'Create random, clade-held-out and temporal splits before modelling; keep test sets untouched.',
  },
  {
    week: 'Wk 4',
    stage: 'Baselines',
    activities: 'Train Random Forest and XGBoost on all splits.',
  },
  {
    week: 'Wk 5–6',
    stage: 'Graph',
    activities: 'Build curated-knowledge and co-occurrence graphs; compare.',
  },
  {
    week: 'Wk 6–8',
    stage: 'Deep models',
    activities: 'Transformer, GNN, then fusion model with multi-drug outputs.',
  },
  {
    week: 'Wk 9',
    stage: 'Uncertainty',
    activities: 'Calibration and abstain threshold.',
  },
  {
    week: 'Wk 10',
    stage: 'Ablations',
    activities: 'Five-model comparison with multiple seeds, confidence intervals and significance tests.',
  },
  {
    week: 'Wk 11–12',
    stage: 'Interpretation',
    activities: 'Validate against known markers; treat new interactions as hypotheses.',
  },
  {
    week: 'Wk 12–13',
    stage: 'Web platform',
    activities: 'FASTA upload, predictions, evidence graph, dashboard.',
  },
  {
    week: 'Wk 13–15',
    stage: 'Paper',
    activities: 'Write to venue template; release code and demo.',
  },
];

export interface PublicDatasetSource {
  id: string;
  name: string;
  repository: string;
  url: string;
  astAntibiotics: string;
  lineageField: string;
  temporalRange: string;
  usageNote: string;
}

export const PUBLIC_DATASET_SOURCES: PublicDatasetSource[] = [
  {
    id: 'pathogenwatch',
    name: 'Pathogenwatch N. gonorrhoeae Global Collection',
    repository: 'Centre for Genomic Pathogen Surveillance',
    url: 'https://pathogen.watch/genomes/all?genusId=482&speciesId=485',
    astAntibiotics: 'CRO, AZM, CIP (MIC & SIR harmonized where deposited)',
    lineageField: 'MLST ST / NG-MAST / NG-STAR',
    temporalRange: 'Multi-year global surveillance (verify per BioProject)',
    usageNote: 'Primary source for harmonized assemblies, metadata years, and lineage tags for clade-held-out splits.',
  },
  {
    id: 'ncbi_bioproject',
    name: 'NCBI BioProject / Pathogen Detection (AMRFinderPlus)',
    repository: 'NCBI / NLM',
    url: 'https://www.ncbi.nlm.nih.gov/pathogens/',
    astAntibiotics: 'BioSample antibiogram phenotypes (CRO, AZM, CIP)',
    lineageField: 'SNP Cluster / MLST',
    temporalRange: '2000–present (depends on submission cohort)',
    usageNote: 'Verify laboratory-confirmed AST method (MIC / agar dilution / Etest) and deduplicate BioSamples before splitting.',
  },
  {
    id: 'ena_eurogasp',
    name: 'ENA Euro-GASP Surveillance Cohorts',
    repository: 'European Nucleotide Archive',
    url: 'https://www.ebi.ac.uk/ena/browser/home',
    astAntibiotics: 'CRO, AZM, CIP (EUCAST-linked laboratory AST)',
    lineageField: 'Core-genome cluster / MLST',
    temporalRange: 'Multi-wave European surveillance (check accession dates)',
    usageNote: 'Suitable for temporal generalization tests across surveillance waves without random clonal leakage.',
  },
];
