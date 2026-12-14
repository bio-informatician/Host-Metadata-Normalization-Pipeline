#!/bin/bash
set -euo pipefail

CONDA_ROOT="${CONDA_ROOT:-/data/fass5/me73peh_shahram/miniconda3}"
ENV_NAME="virus_host_norm"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
WORK_DIR="${VIRUS_HOST_NORMALIZER_DIR:-$SCRIPT_DIR}"
export VIRUS_HOST_NORMALIZER_DIR="$WORK_DIR"
export HF_HOME="${VIRUS_HOST_NORMALIZER_HF_HOME:-$WORK_DIR/cache/huggingface}"
export HF_HUB_CACHE="$HF_HOME/hub"
unset TRANSFORMERS_CACHE

mkdir -p "$WORK_DIR/db/ncbi_tax" "$WORK_DIR/db/virushostdb" "$WORK_DIR/cache"
cd "$WORK_DIR"

echo "=== 1. Initializing Conda and creating environment ==="
export PATH="$CONDA_ROOT/bin:$PATH"
eval "$("$CONDA_ROOT/bin/python" -m conda shell.bash hook)"
if ! conda run -n "$ENV_NAME" python --version >/dev/null 2>&1; then
    conda create -y -n "$ENV_NAME" python=3.10
fi
conda activate "$ENV_NAME"

echo "=== 2. Installing Python packages and TaxonKit ==="
conda install -y -c bioconda -c conda-forge pip taxonkit pandas numpy tqdm faiss-cpu
pip install --upgrade pip
pip install elasticsearch==8.19.3 torch transformers

echo "=== 3. Downloading NCBI Taxonomy database ==="
cd "$WORK_DIR/db/ncbi_tax"
wget -q https://ftp.ncbi.nlm.nih.gov/pub/taxonomy/taxdump.tar.gz
tar -xzf taxdump.tar.gz
rm taxdump.tar.gz

echo "=== 4. Downloading Virus-Host DB ==="
cd "$WORK_DIR/db/virushostdb"
wget -q https://www.genome.jp/ftp/db/virushostdb/virushostdb.tsv

echo "=== 5. Pre-caching SapBERT model from HuggingFace ==="
cd "$WORK_DIR"
python -c "
from transformers import AutoTokenizer, AutoModel
model_name = 'cambridgeltl/SapBERT-from-PubMedBERT-fulltext'
AutoTokenizer.from_pretrained(model_name)
AutoModel.from_pretrained(model_name)
print('SapBERT model cached successfully.')
"

echo "=== Setup complete. Working directory: $WORK_DIR ==="
