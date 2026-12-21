# GonoAMR Hybrid — Python FastAPI ML Backend

Operational backend implementing:
- **Biopython** FASTA validation (alphabet, N50/L50, GC%, IUPAC vs invalid bases)
- **NCBI AMRFinderPlus** subprocess execution & TSV determinant encoding (`genomics.py`)
- **Dataset preparation CLI** aligning AMRFinderPlus TSV outputs with laboratory-confirmed AST metadata (`dataset_prep.py`)
- **Leakage-free splitting** (`random`, `lineage_held_out`, `temporal`) with deduplication and train/val/test overlap auditing (`splits.py`)
- **Curated + training-only co-occurrence graph builder** (`graph_builder.py`)
- **All 5 real models**: Random Forest, XGBoost, Transformer-only, PyG GNN-only (GCN/GAT/GraphSAGE), and Hybrid Fusion (`gated_cross_attention`, `concat_mlp`, `bilinear`) (`baselines.py`, `models.py`)
- **Post-hoc calibration & uncertainty abstention**: Temperature Scaling, Platt, Isotonic, ECE, Brier score, reliability bins, and abstain threshold gating (`calibration.py`)
- **Checkpoint saving, loading & calibrated inference** with attention rollout / RF importance attributions (`train.py`, `infer_runtime.py`)

---

## Windows Installation (PowerShell)

1. Install **Python 3.11** (recommended for PyTorch & PyG wheel compatibility) and ensure `python` is on `PATH`.
2. Open PowerShell in the `backend` folder and create a virtual environment:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

3. Install PyTorch first (choose CPU or CUDA):

```powershell
# CPU-only (works on any Windows laptop):
pip install torch --index-url https://download.pytorch.org/whl/cpu

# OR NVIDIA GPU (CUDA 12.4):
# pip install torch --index-url https://download.pytorch.org/whl/cu124
```

4. Install the remaining backend dependencies:

```powershell
pip install -r requirements.txt
```

5. **NCBI AMRFinderPlus on Windows**:
   NCBI does not distribute native Windows binaries for AMRFinderPlus. Run it via **WSL2 (Ubuntu)** or **Docker/Bioconda**:

```bash
# Inside WSL2 Ubuntu / Linux / Conda:
conda install -c bioconda -c conda-forge ncbi-amrfinderplus
amrfinder -u
```

*(When running FastAPI inside WSL2, both `amrfinder` and all Python packages live in the same Linux environment seamlessly.)*

---

## Dataset Preparation & Training Pipeline

See [`DATASET_GUIDE.md`](./DATASET_GUIDE.md) for verified public *N. gonorrhoeae* AST + WGS cohorts (`PRJNA317462`, `PRJEB34068`, `PRJEB2999`, `PRJDB6496`, `Pathogenwatch`).

1. Place real public assemblies in `data/genomes/<isolate_id>.fasta` and laboratory AST/MIC metadata in `data/raw_metadata.csv`.
2. Run **AMRFinderPlus** across all assemblies (inside WSL2 Ubuntu):

```bash
python -m app.run_amrfinder_batch \
  --fasta-dir data/genomes \
  --out-dir data/amrfinder_tsvs \
  --update-db \
  --skip-existing
```

*(Quick WSL2 install: `bash scripts/wsl_setup_amrfinder.sh`)*

3. Build aligned, deduplicated feature matrices, SHA-256 hashes, optional EUCAST MIC-to-AST derivation, and all 3 leakage-free splits:

```bash
python -m app.dataset_prep \
  --amr-dir data/amrfinder_tsvs \
  --metadata-in data/raw_metadata.csv \
  --fasta-dir data/genomes \
  --derive-ast-from-mic \
  --export-splits \
  --out-dir data/prepared
```

4. Export `exp_config.json` from the **Model Training** tab in the web UI, then train & evaluate all 5 models across **all 3 splits** (`random`, `lineage_held_out`, `temporal`) into one unified `evaluation_bundle.json`:

```bash
python -m app.train \
  --features data/prepared/features.csv \
  --metadata data/prepared/metadata.csv \
  --config exp_config.json \
  --splits all \
  --multi-seed \
  --out runs/exp01 \
  --checkpoints checkpoints
```

---

## Start the FastAPI Server

*(Use port **8001** if port **8000** is already occupied by another service.)*

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
```

Configure the Node/Express frontend gateway by setting `PYTHON_BACKEND_URL` in the root `.env` file:

```env
PYTHON_BACKEND_URL="http://127.0.0.1:8001"
```

---

## Verify Backend & API Endpoints

Run automated unit/API tests:

```powershell
pytest -v
```

Run the Windows PowerShell smoke verification script (validates genuine `service == "gonoamr-hybrid-backend"` identity and probes `/health`, `/models/info`, `/validate-text`, `/infer-text`, and `/benchmarks`):

```powershell
.\scripts\verify_backend.ps1 -BaseUrl http://127.0.0.1:8001
```

Interactive OpenAPI docs are available automatically at `http://127.0.0.1:8001/docs`.
