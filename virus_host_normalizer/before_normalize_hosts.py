#!/bin/bash
set -euo pipefail

CONDA_ROOT="${CONDA_ROOT:-/data/fass5/me73peh_shahram/miniconda3}"
eval "$("$CONDA_ROOT/bin/python" -m conda shell.bash hook)"
conda activate virus_host_norm

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ -n "${VIRUS_HOST_NORMALIZER_INPUT:-}" ]]; then
    input_path="$VIRUS_HOST_NORMALIZER_INPUT"
    if [[ "$input_path" != /* ]]; then
        input_path="$SCRIPT_DIR/../$input_path"
    fi

    duplicated_prefix="$SCRIPT_DIR/$(basename -- "$SCRIPT_DIR")/"
    if [[ ! -f "$input_path" && "$input_path" == "$duplicated_prefix"* ]]; then
        corrected_path="$SCRIPT_DIR/${input_path#"$duplicated_prefix"}"
        if [[ -f "$corrected_path" ]]; then
            printf 'Corrected duplicated script-directory prefix: %s\n' "$corrected_path"
            input_path="$corrected_path"
        fi
    fi

    if [[ ! -f "$input_path" ]]; then
        printf 'Input file not found: %s\n' "$input_path" >&2
        exit 1
    fi
    VIRUS_HOST_NORMALIZER_INPUT="$(realpath -- "$input_path")"
    export VIRUS_HOST_NORMALIZER_INPUT
    echo "Using supplied input file: $VIRUS_HOST_NORMALIZER_INPUT"
else
    python "$SCRIPT_DIR/export_hosts_from_elasticsearch.py"
fi
python "$SCRIPT_DIR/normalize_hosts.py"
