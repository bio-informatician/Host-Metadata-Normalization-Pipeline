#!/bin/bash
set -euo pipefail

CONDA_ROOT="${CONDA_ROOT:-/data/fass5/me73peh_shahram/miniconda3}"
eval "$("$CONDA_ROOT/bin/python" -m conda shell.bash hook)"
conda activate virus_host_norm

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ -n "${VIRUS_HOST_NORMALIZER_INPUT:-}" ]]; then
    echo "Using supplied input file: $VIRUS_HOST_NORMALIZER_INPUT"
else
    python "$SCRIPT_DIR/export_hosts_from_elasticsearch.py"
fi
python "$SCRIPT_DIR/normalize_hosts.py"
