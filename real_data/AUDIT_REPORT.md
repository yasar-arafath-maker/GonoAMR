# GonoAMR Hybrid — Real Public Data Acquisition & Isolate-Level Matching Audit

Generated (UTC): `2026-12-20T17:13:08.444110+00:00`

## 1. Sources Acquired, URLs, Licences & Provenance

All raw files are preserved untouched under `real_data/raw/` with SHA-256 checksums recorded in `real_data/manifests/source_provenance.json` (`55` raw files).

| Source | Primary URL / DOI | Licence | Role |
| :--- | :--- | :--- | :--- |
| ENA Portal API (7 target + 13 ngono_cro BioProjects) | `https://www.ebi.ac.uk/ena/portal/api/filereport` | INSDC open public archive | Run/sample/collection-date/country metadata & FTP links (no multi-GB FASTQs downloaded) |
| **AMRverse/AMRgen** (`eurogasps_MICs`, `eurogasps_amrfp`, `ngono_cro_pheno`, `ngono_cro_geno`) | `https://github.com/AMRverse/AMRgen` | GPL-3.0 | **Primary Track A**: matched lab MICs + uniform **AMRFinderPlus v4.0.23** (DB `2025-03-25.1`) calls |
| **gradlab/GC_AMR_Lineages** (`Ng-Combined-Metadata.txt`, `mic_clean.csv`, resistance allele/indel/rRNA tables) | `https://github.com/gradlab/GC_AMR_Lineages` | GPL-3.0 | **Secondary Track B**: US CDC GISP (`PRJNA317462`, `PRJEB2999`, etc.), 2000–2019, custom caller |
| **Yahara et al. (2021)** *Genome Medicine* (`TableS1`–`TableS3`) | `doi:10.1186/s13073-021-00860-8` | CC-BY-4.0 | PubMLST ST / NG-STAR / core-genome groups & cohort overlap (`PRJDB6496`, `PRJEB17738`, `PRJEB2999`, `PRJEB9227`) |
| **SensiTyper 2026** (*Nature Communications*, `MOESM3`, `MOESM6`) | `doi:10.1038/s41467-026-79037-z` & `https://github.com/leosanbu/sensityper` | CC-BY-4.0 (data) / GPL-3.0 (code) | Study-level registry (32 cohorts, 13,646 isolates) & aggregate metrics; **no per-isolate MIC table embedded** |

## 2. Target BioProject Acquisition & Unmatched-Genome Audit

Genomes/runs **without** matched laboratory AST/MIC labels are **never** counted as supervised training examples.

| BioProject | ENA Runs | Unique Samples | Multi-Run Samples | Year Range (ENA) | Matched in Track A (AMRgen) | Matched in Track B (GradLab) | Matched in Yahara 2021 | Status |
| :--- | ---: | ---: | ---: | :--- | ---: | ---: | ---: | :--- |
| `PRJNA317462` | 32209 | 30919 | 1193 | 2001-2025 | 0 | 4169 | 0 | Matched |
| `PRJDB6496` | 206 | 206 | 0 | 2015-2015 | 0 | 0 | 115 | ENA metadata + Yahara ST-1901/7363 subset only (no AZM/complete MIC matrix) |
| `PRJEB34068` | 2374 | 2374 | 0 | missing_in_ENA_read_run | 2374 | 0 | 0 | Matched |
| `PRJEB17738` | 94 | 94 | 0 | 2006-2014 | 0 | 0 | 10 | ENA metadata + Yahara ST-1901/7363 subset only (no AZM/complete MIC matrix) |
| `PRJEB2999` | 196 | 192 | 4 | 2009-2010 | 0 | 182 | 108 | Matched |
| `PRJEB9227` | 1097 | 1097 | 0 | missing_in_ENA_read_run | 1054 | 0 | 213 | Matched |
| `PRJEB58139` | 1932 | 1932 | 0 | missing_in_ENA_read_run | 1932 | 0 | 0 | Matched |

### Cross-Cohort Overlap & Deduplication Checks
- **Euro-GASP (`eurogasps_MICs`) ∩ `ngono_cro_pheno`**: **1932** overlapping isolates (100% of `golparian2024` / `PRJEB58139`). Verified **0 CRO MIC mismatches**. Deduplicated so each isolate appears exactly once.
- **Track A (AMRgen) ∩ Track B (GradLab)**: **0** overlapping isolates (completely independent cohorts: Europe/Global vs US CDC GISP).
- **Yahara 2021 (`TableS1`–`TableS2`) overlaps**: `{"yahara_total": 1260, "overlap_track_a": 212, "overlap_track_b": 449}` — used to enrich real PubMLST ST labels without double-counting isolates.
- **Duplicate `WHO_*_2024` aliases resolved** between `ngono_cro_pheno` and `ngono_cro_geno`: **361** AMRFinderPlus rows matched cleanly to `WHO_*` phenotype IDs.
- **Duplicate `sample_accession` runs dropped**: Track A = **0**, Track B = **0**.
- **SensiTyper 2026 overlap check**: `MOESM3` sums **13702** isolates across **32** BioProject rows, including `PRJEB9227`, `PRJEB34068`, and `PRJEB58139`. It does **not** include per-isolate AST rows; `MOESM6` holds Table 3 aggregate evaluation metrics and Figure 1 accession links.

## 3. Track A — Primary AMRFinderPlus-Native Dataset (`real_data/processed/amrgen_amrfp/`)

- **Why Track A is kept strictly separate from Track B**: Track A uses uniform **NCBI AMRFinderPlus v4.0.23 (DB `2025-03-25.1`)** features (**70** binary features), matching GonoAMR Hybrid's live FASTA → AMRFinderPlus inference schema. Mixing Grad Lab's custom caller directly into this matrix would create severe caller/cohort confounding.
- **Deduplicated isolates**: **5620** (5444 with ≥1 AMRFinderPlus hit + 175 verified Euro-GASP AMRFinderPlus-negative wild-type isolates retained as all-zero rows per AMRgen vignette; `CIP>0.06` count among those 175 = 0).
- **Important caveat**: `ngono_cro`-only rows (`vanderveen2026`, `unemo2024`, `fifer2024`, `day2022`, n=259) contribute **ceftriaxone** MICs only (`azithromycin_mic` & `ciprofloxacin_mic` are missing / `NA` for those 259 rows). Zero-hit `ngono_cro`-only rows: **1**.

| Antibiotic | EUCAST Cutoff | Usable (R+S) | Resistant (R) | Susceptible (S) | R % | Missing/NA MIC | Ambiguous Censored | Training Gate |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| Ceftriaxone | `>0.125 mg/L` | 5620 | 212 | 5408 | 3.77% | 0 | 0 | **READY_WITH_CAUTION** |
| Azithromycin | `>1.0 mg/L` | 5055 | 386 | 4669 | 7.64% | 565 | 0 | **READY_WITH_CAUTION** |
| Ciprofloxacin | `>0.06 mg/L` | 5026 | 2605 | 2421 | 51.83% | 594 | 0 | **READY** |

### Breakpoint & MIC Unit Sensitivity Notes (Track A)
- **MIC Units**: mg/L (confirmed in AMRgen `R/data.R` and `NeisseriaGonoExamples.Rmd`).
- **Ceftriaxone**: EUCAST clinical `>0.125 mg/L` yields **R=212, S=5408**; CLSI DS `>0.25 mg/L` yields **R=148, S=5472** (`NA` censored: 0).
- **Ciprofloxacin Etest `0.064 mg/L` sensitivity**: **2** isolates have raw MIC `0.064 mg/L`! Strict `>0.06` (matching `backend/app/dataset_prep.py`) classifies them as **R** (**R=2605, S=2421**), whereas Etest doubling-dilution rounding (`>0.064`) yields **R=2603, S=2423** (and CLSI `>0.5` yields **R=2337, S=2689**).
- **Lineage annotation honesty**: `[["amr_backbone_profile_proxy", 3217], ["ngono_cro_penA_allele_proxy", 2191], ["Yahara2021_TableS1_ST1901", 212]]`. Only isolates matched to Yahara 2021 carry verified PubMLST STs; unmatched isolates use explicit `PROXY_penA:` / `PROXY_AMR:` backbone-profile groups (not presented as real MLST!).

## 4. Track B — Secondary Grad Lab / US CDC GISP Dataset (`real_data/processed/gradlab_us_gisp/`)

- **Genotype caller**: `gradlab_custom_pipeline` (Snakemake allele/indel/rRNA/penA/mtr caller, **133** binary-encoded features). **Do not mix directly with Track A** unless assemblies are re-processed with AMRFinderPlus v4.0.23.
- **Deduplicated isolates**: **5348** (years `2000-2019`, US CDC GISP cohorts: `[["Reimche2023", 1710], ["Reimche2021", 1479], ["Grad2014_2016", 1100], ["Thomas2019", 649], ["Gernert2020", 410]]`).
- **Requested BioProjects matched here**: `PRJNA317462` (**4169** isolates), `PRJEB2999` (**182** isolates).

| Antibiotic | EUCAST Cutoff | Usable (R+S) | Resistant (R) | Susceptible (S) | R % | Missing/NA MIC | Ambiguous Censored | Training Gate |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| Ceftriaxone | `>0.125 mg/L` | 5348 | 12 | 5336 | 0.22% | 0 | 0 | **STOP_INSUFFICIENT_MINORITY_CLASS** |
| Azithromycin | `>1.0 mg/L` | 5348 | 717 | 4631 | 13.41% | 0 | 0 | **READY_WITH_CAUTION** |
| Ciprofloxacin | `>0.06 mg/L` | 4699 | 1894 | 2805 | 40.31% | 649 | 0 | **READY_WITH_CAUTION** |

## 5. Reproducible Split Manifests & Leakage Verification

### Track A (`real_data/manifests/splits_amrgen/`)
| Split | Train | Val | Test | Excluded (missing key) | Year Ranges | Leakage Free | CRO (R/S) Val / Test | AZM (R/S) Val / Test | CIP (R/S) Val / Test |
| :--- | ---: | ---: | ---: | ---: | :--- | :---: | :--- | :--- | :--- |
| `random` | 3933 | 844 | 843 | 0 | tr:2013-2024 va:2013-2024 te:2013-2024 | YES | 31/813 vs 34/809 | 56/713 vs 53/697 | 415/347 vs 397/348 |
| `lineage_held_out` | 3934 | 843 | 843 | 0 | tr:2013-2024 va:2013-2024 te:2013-2023 | YES | 4/839 vs 4/839 | 19/766 vs 20/769 | 207/579 vs 553/234 |
| `temporal` | 1054 | 2374 | 1932 | 0 | tr:2013-2013 va:2018-2018 te:2020-2020 | YES | 1/2373 vs 1/1931 | 190/2184 vs 181/1751 | 1144/1229 vs 1120/812 |
| `temporal_cro_2021_2024` | 3441 | 1991 | 127 | 61 | tr:2013-2018 va:2019-2020 te:2021-2024 | YES | 53/1938 vs 115/12 | 181/1751 vs 0/0 | 1120/812 vs 0/0 |

### Track B (`real_data/manifests/splits_gradlab/`)
| Split | Train | Val | Test | Excluded (missing key) | Year Ranges | Leakage Free | CRO (R/S) Val / Test | AZM (R/S) Val / Test | CIP (R/S) Val / Test |
| :--- | ---: | ---: | ---: | ---: | :--- | :---: | :--- | :--- | :--- |
| `random` | 3743 | 802 | 803 | 0 | tr:2000-2019 va:2000-2019 te:2000-2019 | YES | 0/802 vs 2/801 | 100/702 vs 100/703 | 285/415 vs 298/427 |
| `lineage_held_out` | 397 | 26 | 26 | 4899 | tr:2002-2013 va:2003-2013 te:2004-2013 | YES | 1/25 vs 0/26 | 3/23 vs 0/26 | 26/0 vs 26/0 |
| `temporal` | 2159 | 1479 | 1710 | 0 | tr:2000-2017 va:2018-2018 te:2019-2019 | YES | 0/1479 vs 1/1709 | 66/1413 vs 101/1609 | 510/969 vs 644/1066 |

## 6. Honest Training Readiness Decision (Per Antibiotic)

### Track A (Primary AMRFinderPlus-Native — recommended for GonoAMR Hybrid training)
- **Ceftriaxone — `READY_WITH_CAUTION`**: 5620 usable isolates (212 R / 5408 S, 3.77% R). Per-split gates: random=READY, lineage_held_out=STOP, temporal_cro_2021_2024=STOP. Classical baselines & regularized deep models are viable on passing splits; interpret STOP/CAUTION splits honestly (clonal/temporal rarity).
- **Azithromycin — `READY_WITH_CAUTION`**: 5055 usable isolates (386 R / 4669 S, 7.64% R). Per-split gates: random=READY, lineage_held_out=CAUTION, temporal=STOP. Classical baselines & regularized deep models are viable on passing splits; interpret STOP/CAUTION splits honestly (clonal/temporal rarity).
- **Ciprofloxacin — `READY`**: 5026 usable isolates (2605 R / 2421 S, 51.83% R). All three splits pass (random=READY, lineage_held_out=READY, temporal=READY). Well-powered for all 5 model families (RF, XGBoost, Transformer, GNN, Hybrid).

### Track B (Secondary Grad Lab US GISP — custom caller)
- **Ceftriaxone — `STOP_INSUFFICIENT_MINORITY_CLASS`**: Only 12 minority-class (R) isolates overall (random=10/3733/0/802/2/801). Stop supervised 5-model training for this antibiotic on this cohort.
- **Azithromycin — `READY_WITH_CAUTION`**: 5348 usable isolates (717 R / 4631 S, 13.41% R). Per-split gates: random=READY, lineage_held_out=STOP, temporal=READY. Classical baselines & regularized deep models are viable on passing splits; interpret STOP/CAUTION splits honestly (clonal/temporal rarity).
- **Ciprofloxacin — `READY_WITH_CAUTION`**: 4699 usable isolates (1894 R / 2805 S, 40.31% R). Per-split gates: random=READY, lineage_held_out=STOP, temporal=READY. Classical baselines & regularized deep models are viable on passing splits; interpret STOP/CAUTION splits honestly (clonal/temporal rarity).

## 7. Execution Environment Note
- Real data acquisition, isolate-level matching, deduplication, MIC/breakpoint auditing, feature matrix construction, and leakage-verified split manifests were executed inside this environment using pure Python 3.11 stdlib.
- **No models were trained in this environment** because PyTorch, PyTorch Geometric, scikit-learn, XGBoost, and AMRFinderPlus are not installed here. To run actual five-model training (`RF`, `XGBoost`, `Transformer`, `GNN`, `Hybrid`), copy `real_data/processed/amrgen_amrfp/features.csv` and `metadata.csv` into your local Windows Docker volume (`D:\GonoAMR\data\prepared\`) and execute `python -m app.train` inside the backend container.
- Synthetic demo fixtures in `input/` were **never** touched or mixed into `real_data/`.
