#!/usr/bin/env bash
# WSL2 Ubuntu setup script for GonoAMR Hybrid (AMRFinderPlus + Python ML backend)
set -euo pipefail

echo "=== 1. Check conda / mamba ==="
if command -v mamba >/dev/null 2>&1; then
  PKG_MGR="mamba"
elif command -v conda >/dev/null 2>&1; then
  PKG_MGR="conda"
else
  echo "ERROR: conda/mamba not found. Install Miniforge inside WSL2 Ubuntu first:"
  echo "  curl -fsSL https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh -o /tmp/miniforge.sh"
  echo "  bash /tmp/miniforge.sh"
  exit 1
fi

ENV_NAME="${GONOAMR_ENV:-gonoamr}"
echo "=== 2. Create/update environment '${ENV_NAME}' with Python 3.11 + AMRFinderPlus ==="
if ! conda env list | awk '{print $1}' | grep -qx "${ENV_NAME}"; then
  "${PKG_MGR}" create -y -n "${ENV_NAME}" -c conda-forge -c bioconda python=3.11 ncbi-amrfinderplus
else
  "${PKG_MGR}" install -y -n "${ENV_NAME}" -c conda-forge -c bioconda ncbi-amrfinderplus
fi

echo "=== 3. Update NCBI AMRFinderPlus database & verify version ==="
conda run -n "${ENV_NAME}" amrfinder -u
conda run -n "${ENV_NAME}" amrfinder --version

echo "=== 4. Install Python ML dependencies ==="
conda run -n "${ENV_NAME}" python -m pip install --upgrade pip
conda run -n "${ENV_NAME}" pip install torch --index-url https://download.pytorch.org/whl/cpu
conda run -n "${ENV_NAME}" pip install -r requirements.txt

echo "=== 5. Run backend unit tests ==="
conda run -n "${ENV_NAME}" pytest -v

echo ""
echo "Setup complete! Start FastAPI with:"
echo "  conda activate ${ENV_NAME}"
echo "  uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload"
