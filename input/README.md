# GonoAMR Hybrid — Demo & Validation Input Collection (`input/`)

> **Scientific Honesty Notice:** Every FASTA, CSV, and AMRFinderPlus TSV file in this folder is a **synthetic format/validation fixture** created solely to exercise parsers, QC gates, leakage auditing, and UI/API workflows. **None** are real clinical *Neisseria gonorrhoeae* isolates, and **no biological resistance predictions or model probabilities are fabricated**.

## Folder Layout
- `sample_manifest.csv` — Master index of all 16 documented test cases (`CASE_01`–`CASE_16`).
- `fasta/` — 6 valid-format synthetic nucleotide FASTA files (multi-contig baseline, individual motif-screening fixtures, multi-motif panel, and high-GC fragmented QC-warning file).
- `metadata/` — 3 schema-compliant CSV files matching the exact columns expected by `DatasetManagerView` and `backend/app/dataset_prep.py` (all biological AST labels are honestly `NA`):
  - `sample_metadata_schema.csv`
  - `ast_labels_schema.csv`
  - `sample_to_genome_mapping.csv` (with real SHA-256 checksums of the local synthetic FASTAs)
- `amrfinder_tsv/` — 5 format-example TSV files matching the exact tab-separated headers parsed by `backend/app/genomics.py:parse_amrfinder_tsv()` (rows marked `FORMAT_ONLY`).
- `validation_samples/` — 10 edge/error/QC test cases (empty FASTA, missing `>`, header-only, non-IUPAC chars, high `N`/IUPAC ambiguity, missing CSV columns, duplicate SHA-256 hash, all-`NA` AST, ambiguous EUCAST MIC bounds, unsupported `.txt` file).
- `expected_results/` — Honest expected validation, preprocessing, and ML prediction status (`NOT AVAILABLE` while untrained) in JSON and CSV.
- `images/` — 5 supporting visual documentation diagrams (NOT model inputs).

## How to Test
1. **Frontend Upload (`01. Genome Upload & Validation`)**: Upload any file from `input/fasta/` or `input/validation_samples/` (`.fasta`/`.fa`/`.fna`).
2. **Dataset Manager (`05. Dataset Manager & Split Audit`)**: Import `input/metadata/sample_metadata_schema.csv` or `input/validation_samples/val_06`–`val_09`.
3. **Backend API (after running Docker on port `8001`)**:
   ```cmd
   curl -X POST http://127.0.0.1:8001/validate -F "file=@input/fasta/syn_05_multi_determinant_panel.fasta"
   curl -X POST http://127.0.0.1:8001/validate -F "file=@input/validation_samples/val_02_missing_header_invalid.fasta"
   ```
   *(Expect HTTP `503` on `/infer` and `/infer-text` until real checkpoints are trained with laboratory-confirmed *N. gonorrhoeae* AST datasets.)*

## Real Public Datasets for Actual Training
See `backend/DATASET_GUIDE.md` for verified public cohorts (`PRJNA317462`, `PRJEB34068`, `PRJEB2999`, `PRJDB6496`, `PRJEB17738`, Pathogenwatch).
