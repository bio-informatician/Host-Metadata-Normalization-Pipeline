# Virus host metadata normalization

The pipeline exports current VirJenDB virus records from Elasticsearch, normalizes their host names, and writes a reviewable TSV. It does not update Elasticsearch.

## Setup

Run `bash virus_host_normalizer/setup_pipeline.sh` from the repository root to create the `virus_host_norm` Conda environment, install the normalizer and Elasticsearch client dependencies, and download NCBI Taxonomy, Virus-Host DB, and SapBERT files.

By default, taxonomy data, input/output TSVs, and caches are stored alongside
the scripts in `virus_host_normalizer/` (`db/`, `cache/`, and the TSV files).
Set `VIRUS_HOST_NORMALIZER_DIR` to use another data directory. SapBERT files
are cached in `cache/huggingface/` by default; set
`VIRUS_HOST_NORMALIZER_HF_HOME` to override that location. The FAISS index is
in `cache/` and can require about 9 GB, so ensure the selected directory has
enough quota.

The script uses `CONDA_ROOT` when set; otherwise it expects the Conda
installation at `/data/fass5/me73peh_shahram/miniconda3`.

## Configure Elasticsearch

Set the connection URL and main index, and provide either an API key or username/password through environment variables. Do not put credentials in the repository or command arguments.
Use a read-only Elasticsearch account for this export.

```bash
export VIRJENDB_ELASTICSEARCH_URL="https://your-elasticsearch-host:9200"
export VIRJENDB_ELASTICSEARCH_INDEX="your-main-index"
read -rsp "Elasticsearch API key: " VIRJENDB_ELASTICSEARCH_API_KEY; echo
export VIRJENDB_ELASTICSEARCH_API_KEY
```

For a private CA, set `VIRJENDB_ELASTICSEARCH_CA_CERT` to its certificate path. TLS certificate verification remains enabled.

Alternatively, use `VIRJENDB_ELASTICSEARCH_USERNAME` and `VIRJENDB_ELASTICSEARCH_PASSWORD` instead of an API key.

The default field IDs match the current VirJenDB metadata schema:

| Environment override | Default field ID | Schema field |
|---|---:|---|
| `VIRJENDB_CURRENT_VERSION_FIELD` | `0hd` | Current version |
| `VIRJENDB_VIRUS_TAXID_FIELD` | `0co` | Sample Species Tax ID |
| `VIRJENDB_HOST_SCIENTIFIC_FIELD` | `0bw` | Host Species |
| `VIRJENDB_HOST_COMMON_FIELD` | `0al` | Host Common Name |

Scientific host names are preferred; common names are used when no scientific name is present. If a record has multiple host values, each value is exported as its own row, retaining the Elasticsearch document ID to identify the source record.

## Use a supplied TSV

To normalize a prepared TSV instead of exporting records from Elasticsearch, set
`VIRUS_HOST_NORMALIZER_INPUT` to its path. The file must be tab-delimited and
include these columns:

    virjendb_accession, tax_id_ncbi, species_ncbi, host_species

The normalizer maps these to the record identifier, virus tax ID, and primary
host name. Host-name candidates are `host_species`, then
`host_species_name_gtdb`, then `host_common_name`. Exact NCBI name matches are
preferred; if none match exactly, a valid, non-viral `host_ncbi_tax_id` is used
before SapBERT suggestions. A disagreement between an exact name match and the
provided host tax ID is flagged in `status_note`. Other supplied columns are
retained in the output for review; they are not treated as host names
automatically.

For example, from the repository root:

```bash
export VIRUS_HOST_NORMALIZER_INPUT="virus_host_normalizer/files/x.tsv"
bash virus_host_normalizer/before_normalize_hosts.py
```

Relative input paths are resolved from the repository root. Absolute paths are
used as provided; the driver checks that the file exists before loading the
normalization model.

Setting this variable skips the Elasticsearch export. The result is written
to `virus_host_normalizer/output_normalized_hosts.tsv` by default, unless
`VIRUS_HOST_NORMALIZER_OUTPUT` is set to another path. The original
`record_id`, `virus_taxid`, and `raw_host` TSV format remains supported.

## Select a diverse sample

To select up to 100 rows that add variety to the sample:

```bash
python tests/sample_pick_100.py virus_host_normalizer/input.txt
```

By default, this writes `virus_host_normalizer/input_sample_100.txt`. You can
provide an output path and a different target count:

```bash
python tests/sample_pick_100.py virus_host_normalizer/input.txt sample.txt 100
```

The sampler ignores identifier and accession columns, as well as blank values
and common missing-value markers (`-`, `NA`, `N/A`, `NaN`, `none`, `null`, and
`\N`). It greedily favors rows that add the most previously unseen values in
the remaining columns, using rarer values to break ties. Selection stops when
no remaining candidate adds new values or the target count is reached. To keep
memory bounded, it builds a shortlist of up to 20 times the target (at least
1,000) higher-information rows before selecting. The output retains the
selected rows' original order. If all rows have identical informative values,
the first row is still included.

## Run and review

From the project directory, activate the environment and run the driver:

```bash
conda activate virus_host_norm
bash virus_host_normalizer/before_normalize_hosts.py
```

By default, the driver exports current-version records that have a host value
to `~/virus_host_normalizer/input_viruses.tsv`. If
`VIRUS_HOST_NORMALIZER_INPUT` is set, it skips the export and reads that file
instead. It then runs the three normalization stages:

1. Exact NCBI scientific-name and synonym lookup.
2. SapBERT semantic matching for unresolved names, subject to the configured confidence threshold.
3. Virus-Host DB refinement of broad taxonomic matches when there is one species-level candidate.

The output is `virus_host_normalizer/output_normalized_hosts.tsv` by default.
Review `confidence`, `method`, and `status_note` before using any proposed
correction. Original host fields, selected source field, and Elasticsearch
record ID are included for traceability. No record is written back
automatically.
