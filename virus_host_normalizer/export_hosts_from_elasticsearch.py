import csv
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Iterator


SCRIPT_DIR = Path(__file__).resolve().parent
BASE_DIR = Path(
    os.path.expanduser(
        os.getenv("VIRUS_HOST_NORMALIZER_DIR", str(SCRIPT_DIR))
    )
)
INPUT_FILE = BASE_DIR / "input_viruses.tsv"
INPUT_COLUMNS = (
    "record_id",
    "virus_taxid",
    "raw_host",
    "source_host_field",
    "raw_host_scientific_name",
    "raw_host_common_name",
)

DEFAULT_FIELDS = {
    "current_version": "0hd",
    "virus_taxid": "0co",
    "host_scientific_name": "0bw",
    "host_common_name": "0al",
}


def _configured_field(env_name: str, field_name: str) -> str:
    return os.getenv(env_name, DEFAULT_FIELDS[field_name])


def _host_values(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [host for item in value for host in _host_values(item)]
    if isinstance(value, str):
        return [value] if value.strip() else []
    return []


def _taxid_value(value: Any) -> str:
    values = value if isinstance(value, list) else [value]
    normalized = set()
    for item in values:
        if isinstance(item, bool) or item is None:
            continue
        text = str(item).strip()
        if text.isdigit():
            normalized.add(text)
        elif isinstance(item, float) and item.is_integer():
            normalized.add(str(int(item)))
    return normalized.pop() if len(normalized) == 1 else ""


def _raw_value(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def build_input_rows(
    hits: Iterator[dict],
    virus_taxid_field: str = DEFAULT_FIELDS["virus_taxid"],
    host_scientific_field: str = DEFAULT_FIELDS["host_scientific_name"],
    host_common_field: str = DEFAULT_FIELDS["host_common_name"],
) -> Iterator[dict[str, str]]:
    for hit in hits:
        source = hit.get("_source") or {}
        scientific_hosts = _host_values(source.get(host_scientific_field))
        common_hosts = _host_values(source.get(host_common_field))

        if scientific_hosts:
            source_field = "host_natural_scientific_name"
            hosts = scientific_hosts
        else:
            source_field = "host_natural_common_name"
            hosts = common_hosts

        for host in hosts:
            yield {
                "record_id": str(hit.get("_id", "")),
                "virus_taxid": _taxid_value(source.get(virus_taxid_field)),
                "raw_host": host,
                "source_host_field": source_field,
                "raw_host_scientific_name": _raw_value(
                    source.get(host_scientific_field)
                ),
                "raw_host_common_name": _raw_value(
                    source.get(host_common_field)
                ),
            }


def _create_client():
    from elasticsearch import Elasticsearch

    url = os.getenv("VIRJENDB_ELASTICSEARCH_URL")
    index = os.getenv("VIRJENDB_ELASTICSEARCH_INDEX")
    api_key = os.getenv("VIRJENDB_ELASTICSEARCH_API_KEY")
    username = os.getenv("VIRJENDB_ELASTICSEARCH_USERNAME")
    password = os.getenv("VIRJENDB_ELASTICSEARCH_PASSWORD")
    if not url or not index:
        raise RuntimeError(
            "Set VIRJENDB_ELASTICSEARCH_URL and VIRJENDB_ELASTICSEARCH_INDEX."
        )
    if api_key:
        auth = {"api_key": api_key}
    elif username and password:
        auth = {"basic_auth": (username, password)}
    else:
        raise RuntimeError(
            "Set VIRJENDB_ELASTICSEARCH_API_KEY or both "
            "VIRJENDB_ELASTICSEARCH_USERNAME and "
            "VIRJENDB_ELASTICSEARCH_PASSWORD."
        )

    client_options = {
        "hosts": url,
        "request_timeout": 60,
        "verify_certs": True,
        **auth,
    }
    ca_cert = os.getenv("VIRJENDB_ELASTICSEARCH_CA_CERT")
    if ca_cert:
        client_options["ca_certs"] = ca_cert
    return Elasticsearch(**client_options), index


def export_hosts() -> int:
    from elasticsearch import helpers

    current_version_field = _configured_field(
        "VIRJENDB_CURRENT_VERSION_FIELD", "current_version"
    )
    virus_taxid_field = _configured_field(
        "VIRJENDB_VIRUS_TAXID_FIELD", "virus_taxid"
    )
    host_scientific_field = _configured_field(
        "VIRJENDB_HOST_SCIENTIFIC_FIELD", "host_scientific_name"
    )
    host_common_field = _configured_field(
        "VIRJENDB_HOST_COMMON_FIELD", "host_common_name"
    )
    client, index = _create_client()
    BASE_DIR.mkdir(parents=True, exist_ok=True)

    query = {
        "query": {
            "bool": {
                "filter": [{"term": {current_version_field: True}}],
                "should": [
                    {"exists": {"field": host_scientific_field}},
                    {"exists": {"field": host_common_field}},
                ],
                "minimum_should_match": 1,
            }
        }
    }
    source_fields = [
        virus_taxid_field,
        host_scientific_field,
        host_common_field,
    ]

    temp_path = None
    exported_count = 0
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=BASE_DIR,
            prefix="input_viruses.",
            suffix=".tmp",
            delete=False,
        ) as output:
            temp_path = Path(output.name)
            writer = csv.DictWriter(
                output,
                fieldnames=INPUT_COLUMNS,
                delimiter="\t",
                extrasaction="raise",
            )
            writer.writeheader()
            hits = helpers.scan(
                client,
                index=index,
                query=query,
                _source=source_fields,
                size=500,
                scroll="5m",
                request_timeout=60,
            )
            for row in build_input_rows(
                hits,
                virus_taxid_field,
                host_scientific_field,
                host_common_field,
            ):
                writer.writerow(row)
                exported_count += 1

        temp_path.replace(INPUT_FILE)
    except Exception:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        raise
    finally:
        client.close()

    print(f"Exported {exported_count} host records to {INPUT_FILE}")
    return exported_count


if __name__ == "__main__":
    export_hosts()
