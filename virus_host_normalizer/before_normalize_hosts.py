CONDA_ROOT="/data/fass5/me73peh_shahram/miniconda3"
eval "$("$CONDA_ROOT/bin/python" -m conda shell.bash hook)"
conda activate virus_host_norm

python ~/virus_host_normalizer/normalize_hosts.py
