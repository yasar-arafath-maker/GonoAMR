# Public *Neisseria gonorrhoeae* AST + WGS Dataset Guide

> Never fabricate isolate records, sequence hashes, or R/S labels. Every training sample must come from a real public assembly paired with laboratory-confirmed AST/MIC metadata.

## 1. Verified Public Cohorts

| Source / Accession | Description | Target Drugs | Access |
| --- | --- | --- | --- |
| **NCBI BioProject `PRJNA317462`** | U.S. CDC / GISP *N. gonorrhoeae* whole-genome surveillance paired with phenotypic MIC values. | CRO, AZM, CIP | `https://www.ncbi.nlm.nih.gov/bioproject/PRJNA317462` |
| **ENA / BioProject `PRJEB34068`** | Euro-GASP 2018 genomic surveillance survey across European countries with AST profiles. | CRO, AZM, CIP | `https://www.ebi.ac.uk/ena/browser/view/PRJEB34068` |
| **ENA / BioProject `PRJEB2999`** | U.S. & global *N. gonorrhoeae* epidemiology tracking reduced susceptibility to cephalosporins & macrolides. | CRO, AZM, CIP | `https://www.ebi.ac.uk/ena/browser/view/PRJEB2999` |
| **NCBI BioProject `PRJDB6496`** | National AMR surveillance repository paired with agar dilution / E-test MIC distributions. | CRO, AZM, CIP | `https://www.ncbi.nlm.nih.gov/bioproject/PRJDB6496` |
| **ENA / BioProject `PRJEB17738`** | Genomic transmission & resistance-determinant study of *N. gonorrhoeae*. | CRO, AZM, CIP | `https://www.ebi.ac.uk/ena/browser/view/PRJEB17738` |
| **Pathogenwatch (*N. gonorrhoeae*)** | Curated public assemblies with MLST, NG-MAST, NG-STAR, and linked study metadata. | CRO, AZM, CIP | `https://pathogen.watch/ngonorrhoeae` |

Key literature references aligned with the proposal:
- **Harris et al. (2018)**, *The Lancet Infectious Diseases* — Euro-GASP genomic survey.
- **Grad et al. (2016 onward)** — ML prediction of *N. gonorrhoeae* MIC/AST phenotypes from GISP/Euro-GASP/WHO cohorts.

---

## 2. Required Raw Metadata CSV Schema (`data/raw_metadata.csv`)

Provide either direct laboratory `*_ast` calls (`R`, `S`, or `NA`) **or** numeric laboratory `*_mic` values (mg/L) with `--derive-ast-from-mic`:

```csv
isolate_id,year,lineage_mlst,accession,sequence_hash,ceftriaxone_ast,azithromycin_ast,ciprofloxacin_ast,ceftriaxone_mic,azithromycin_mic,ciprofloxacin_mic
```

- `isolate_id` must match the FASTA filename stem (`data/genomes/<isolate_id>.fasta`) and AMRFinderPlus output stem (`data/amrfinder_tsvs/<isolate_id>.tsv`).
- `lineage_mlst` (e.g., `ST-1901`, `ST-9363`) is required for **lineage-held-out** splitting.
- `year` (integer collection year) is required for **temporal** splitting.
- `sequence_hash` is optional if you pass `--fasta-dir data/genomes` to `dataset_prep` (SHA-256 will be computed automatically to prevent duplicate leakage).

### EUCAST MIC Cutoffs Used Only When `--derive-ast-from-mic` Is Passed
- **Ceftriaxone (`CRO`)**: Resistant if MIC `> 0.125 mg/L`
- **Azithromycin (`AZM`)**: Non-susceptible / ECOFF if MIC `> 1.0 mg/L`
- **Ciprofloxacin (`CIP`)**: Resistant if MIC `> 0.06 mg/L`

*(Ambiguous inequalities such as `>0.032` for CRO are safely left as `NA` rather than guessed.)*

---

## 3. End-to-End Download → AMRFinderPlus → Split Preparation

1. Download public assemblies (e.g., from Pathogenwatch exported `.fasta` zip or NCBI Datasets CLI `datasets download genome accession --inputfile accessions.txt`) into `backend/data/genomes/`.
2. Export the accompanying BioProject/supplementary table containing laboratory AST/MIC, collection year, and MLST into `backend/data/raw_metadata.csv`.
3. Run AMRFinderPlus batch extraction (inside **WSL2 Ubuntu**):

```bash
cd backend
python -m app.run_amrfinder_batch \
  --fasta-dir data/genomes \
  --out-dir data/amrfinder_tsvs \
  --update-db \
  --skip-existing
```

4. Build aligned, deduplicated feature matrices and all three leakage-free splits:

```bash
python -m app.dataset_prep \
  --amr-dir data/amrfinder_tsvs \
  --metadata-in data/raw_metadata.csv \
  --fasta-dir data/genomes \
  --derive-ast-from-mic \
  --export-splits \
  --out-dir data/prepared
```

Outputs created in `backend/data/prepared/`:
- `metadata.csv` — deduplicated aligned metadata + AST labels
- `features.csv` — binary AMRFinderPlus gene/mutation matrix
- `feature_schema_preview.json` — ordered feature vocabulary
- `prep_summary.json` — class balance, dedup counts, and MIC-derivation audit
- `splits/{random,lineage_held_out,temporal}/{train,val,test}.csv` + `split_audit.json`
