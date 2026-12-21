# GonoAMR Hybrid — FastAPI + Biopython + AMRFinderPlus + CPU PyTorch/PyG Backend
# Keeps AMRFinderPlus DB, datasets, checkpoints, and run outputs OUTSIDE the image via /storage mounts.
FROM mambaorg/micromamba:1.5.10

LABEL org.opencontainers.image.title="GonoAMR Hybrid ML Backend"
LABEL org.opencontainers.image.description="FastAPI backend for N. gonorrhoeae AMR prediction with Biopython, AMRFinderPlus, RF, XGBoost, Transformer, GNN & Hybrid models."

USER root
RUN mkdir -p /app /storage/data /storage/checkpoints /storage/runs /storage/amrfinder_db && \
    chown -R $MAMBA_USER:$MAMBA_USER /app /storage

USER $MAMBA_USER
WORKDIR /app

# Install minimal Python 3.11 + NCBI AMRFinderPlus from conda-forge/bioconda (clean cache to reduce image size)
RUN micromamba install -y -n base -c conda-forge -c bioconda \
      python=3.11 \
      ncbi-amrfinderplus \
      pip && \
    micromamba clean -a -y

ARG MAMBA_DOCKERFILE_ACTIVATE=1

# Install numpy constraint + CPU-only PyTorch first to avoid multi-GB CUDA wheels in Docker Desktop
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir "numpy>=1.26.4,<2.3.0" && \
    pip install --no-cache-dir "torch>=2.4.0" --index-url https://download.pytorch.org/whl/cpu

COPY --chown=$MAMBA_USER:$MAMBA_USER requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=$MAMBA_USER:$MAMBA_USER app ./app
COPY --chown=$MAMBA_USER:$MAMBA_USER tests ./tests

ENV PATH=/opt/conda/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8001 \
    OMP_NUM_THREADS=2 \
    OPENBLAS_NUM_THREADS=2 \
    MKL_NUM_THREADS=2 \
    TORCH_NUM_THREADS=2 \
    MALLOC_ARENA_MAX=2 \
    ML_N_JOBS=2 \
    DATA_DIR=/storage/data \
    CHECKPOINT_DIR=/storage/checkpoints \
    RUNS_DIR=/storage/runs \
    AMRFINDER_DB=/storage/amrfinder_db \
    CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
  CMD python -c "import json,sys,urllib.request; d=json.loads(urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=4).read()); sys.exit(0 if d.get('service')=='gonoamr-hybrid-backend' else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1"]
