#!/bin/bash
set -e

CONDA_ROOT="/data/fass5/me73peh_shahram/miniconda3"
ENV_NAME="virus_host_norm"
WORK_DIR="$HOME/virus_host_normalizer"

mkdir -p "$WORK_DIR/db/ncbi_tax" "$WORK_DIR/db/virushostdb"
cd "$WORK_DIR"

echo "=== 1. Fixing moved Miniconda path and creating environment ==="
# Fix the hardcoded shebang inside bin/conda if it still points to the old folder
sed -i "1s|^#!.*|#!$CONDA_ROOT/bin/python|" "$CONDA_ROOT/bin/conda"

export PATH="$CONDA_ROOT/bin:$PATH"
eval "$("$CONDA_ROOT/bin/python" -m conda shell.bash hook)"
conda create -y -n "$ENV_NAME" python=3.10
conda activate "$ENV_NAME"

echo "=== 2. Installing Python packages and TaxonKit ==="
conda install -y -c bioconda -c conda-forge taxonkit pandas numpy tqdm faiss-cpu
pip install --upgrade pip
pip install torch transformers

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
