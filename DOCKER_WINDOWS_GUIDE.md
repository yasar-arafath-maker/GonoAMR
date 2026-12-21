# GonoAMR Hybrid — Windows Docker Desktop Deployment Guide

- **Application source folder**: `D:\GonoAMR-UPDATED`
- **Persistent research data root**: `D:\GonoAMR` (stays outside containers and outside the app folder)
- **Other Docker projects (MongoDB)**: Isolated under Compose project name `gonoamr-hybrid` — **never** run `docker system prune --volumes` or remove unrelated containers/volumes.

---

## 1. Start Docker Desktop & Verify Storage

Start **Docker Desktop** from the Start menu and wait until the engine status is **Running**. Then open **Windows CMD**:

```cmd
docker --version
docker compose version
wsl --list --verbose
```

---

## 2. Create Persistent Data Folders in `D:\GonoAMR`

```cmd
mkdir D:\GonoAMR\data\genomes
mkdir D:\GonoAMR\data\amrfinder_tsvs
mkdir D:\GonoAMR\data\prepared
mkdir D:\GonoAMR\checkpoints
mkdir D:\GonoAMR\runs
mkdir D:\GonoAMR\amrfinder_db
```

---

## 3. Configure `.env` in `D:\GonoAMR-UPDATED`

```cmd
cd /d D:\GonoAMR-UPDATED
copy .env.docker.example .env
type .env
```

Confirm `D:\GonoAMR-UPDATED\.env` contains:
```env
GONOAMR_DATA_ROOT=D:/GonoAMR
CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
```

> Use forward slashes (`D:/GonoAMR`) for reliable Docker Desktop WSL 2 bind mounts.

---

## 4. Validate, Build Sequentially & Start (~3.65 GB Docker RAM)

Build one image at a time to reduce peak RAM usage:

```cmd
cd /d D:\GonoAMR-UPDATED
docker compose config
docker compose build backend
docker compose build frontend
docker compose up -d
docker compose ps
```

Services started:
- Frontend + Express gateway: `http://localhost:3000`
- FastAPI ML backend: `http://localhost:8001`
  - Health: `http://localhost:8001/health`
  - OpenAPI docs: `http://localhost:8001/docs`
  - Logs tail: `http://localhost:8001/logs?lines=100`

---

## 5. Run Tests & Verify Honest Untrained Behavior

```cmd
docker compose exec backend pytest -v
curl http://127.0.0.1:8001/health
```

Before training:
- `service` is `"gonoamr-hybrid-backend"`
- `trainedModels` values are all `false`
- `POST /infer-text` returns **HTTP 503** honestly (zero fabricated predictions)

---

## 6. Download NCBI AMRFinderPlus Database to `D:\GonoAMR\amrfinder_db`

```cmd
docker compose exec backend amrfinder_update -d /storage/amrfinder_db
docker compose exec backend amrfinder --version
```

*(The backend automatically resolves `/storage/amrfinder_db/latest` when present and rejects an empty directory with an actionable error.)*

---

## 7. Run Real Data Pipeline & Training (Exact CLI Flags)

Place real *N. gonorrhoeae* FASTA assemblies in `D:\GonoAMR\data\genomes\` and laboratory-confirmed AST metadata CSV at `D:\GonoAMR\data\raw_metadata.csv`, then run:

1. **Batch AMRFinderPlus**:
   ```cmd
   docker compose exec backend python -m app.run_amrfinder_batch --fasta-dir /storage/data/genomes --out-dir /storage/data/amrfinder_tsvs --db-path /storage/amrfinder_db --skip-existing
   ```

2. **Prepare Dataset & Leakage-Free Splits** *(note exact flags: `--amr-dir` and `--metadata-in`)*:
   ```cmd
   docker compose exec backend python -m app.dataset_prep --amr-dir /storage/data/amrfinder_tsvs --metadata-in /storage/data/raw_metadata.csv --fasta-dir /storage/data/genomes --export-splits --out-dir /storage/data/prepared
   ```
   *(Append `--derive-ast-from-mic` only if converting numeric `*_mic` columns with EUCAST breakpoints.)*

3. **Train All 5 Models (Random, Lineage-Held-Out, Temporal)**:
   Export an experiment JSON config from the web app to `D:\GonoAMR\runs\exp_config.json`, then run:
   ```cmd
   docker compose exec backend python -m app.train --features /storage/data/prepared/features.csv --metadata /storage/data/prepared/metadata.csv --config /storage/runs/exp_config.json --splits all --multi-seed --out /storage/runs/exp01 --checkpoints /storage/checkpoints
   ```
   *(Low-RAM tip for ~3.65 GB Docker RAM: set `"batchSize": 16` or `32` in `exp_config.json`, or run `--splits lineage_held_out` instead of `--splits all`.)*

---

## 8. Stop / Rebuild Only GonoAMR

```cmd
cd /d D:\GonoAMR-UPDATED
docker compose logs -f backend
docker compose logs -f frontend
docker compose down
```

`docker compose down` stops only `gonoamr-backend` and `gonoamr-frontend` and leaves `D:\GonoAMR` data and unrelated MongoDB containers/volumes completely untouched.
