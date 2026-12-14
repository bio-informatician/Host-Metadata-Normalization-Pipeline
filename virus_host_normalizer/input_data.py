import csv


LEGACY_REQUIRED_COLUMNS = {"record_id", "virus_taxid", "raw_host"}
CUSTOM_REQUIRED_COLUMNS = {
    "virjendb_accession",
    "tax_id_ncbi",
    "species_ncbi",
    "host_species",
}
HOST_NAME_FIELDS = (
    "host_species",
    "host_species_name_gtdb",
    "host_common_name",
)


def _value(value):
    text = (value or "").strip()
    if text.casefold() in {"", "-", "na", "n/a", "nan", "none", "null"}:
        return ""
    return text


def parse_taxid(value):
    text = _value(value)
    if text.isdigit():
        return int(text)
    whole, separator, fraction = text.partition(".")
    if whole.isdigit() and separator and fraction and set(fraction) == {"0"}:
        return int(whole)
    return None


def read_input_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as input_file:
        reader = csv.DictReader(input_file, delimiter="\t")
        if not reader.fieldnames:
            raise ValueError(f"Input file has no header: {path}")

        columns = {column.strip() for column in reader.fieldnames if column}
        if LEGACY_REQUIRED_COLUMNS.issubset(columns):
            input_format = "legacy"
        elif CUSTOM_REQUIRED_COLUMNS.issubset(columns):
            input_format = "custom"
        else:
            expected = (
                "record_id, virus_taxid, raw_host (legacy), or "
                "virjendb_accession, tax_id_ncbi, species_ncbi, host_species"
            )
            raise ValueError(
                f"Input file must contain {expected}; found: "
                f"{', '.join(sorted(columns))}"
            )

        rows = []
        for line_number, source in enumerate(reader, start=2):
            extra_values = source.get(None)
            if extra_values and any(value.strip() for value in extra_values):
                raise ValueError(
                    f"Input row {line_number} has more fields than its header."
                )
            source = {
                (key or "").strip(): value or ""
                for key, value in source.items()
                if key is not None
            }
            if input_format == "legacy":
                raw_host = _value(source.get("raw_host"))
                candidates = (
                    [{"field": "raw_host", "value": raw_host}]
                    if raw_host
                    else []
                )
                rows.append(
                    {
                        "record_id": _value(source.get("record_id")),
                        "virus_taxid": _value(source.get("virus_taxid")),
                        "raw_host": raw_host,
                        "host_taxid": "",
                        "host_candidates": candidates,
                        "source_host_field": _value(
                            source.get("source_host_field")
                        ),
                        "source_metadata": source,
                        "input_format": input_format,
                    }
                )
                continue

            candidates = []
            seen_names = set()
            for field in HOST_NAME_FIELDS:
                candidate = _value(source.get(field))
                if candidate and candidate.casefold() not in seen_names:
                    candidates.append({"field": field, "value": candidate})
                    seen_names.add(candidate.casefold())

            rows.append(
                {
                    "record_id": _value(source.get("virjendb_accession")),
                    "virus_taxid": _value(source.get("tax_id_ncbi")),
                    "raw_host": _value(source.get("host_species")),
                    "host_taxid": _value(source.get("host_ncbi_tax_id")),
                    "host_candidates": candidates,
                    "source_host_field": "",
                    "source_metadata": source,
                    "input_format": input_format,
                }
            )
        return rows


def select_host_candidate(candidates, host_taxid, matches, nodes, sci_names, is_virus):
    candidate_matches = [
        (candidate, matches.get(candidate["cleaned_value"]))
        for candidate in candidates
        if candidate["cleaned_value"]
    ]

    for candidate, match in candidate_matches:
        if match and match[0] is not None and match[4] == "NCBI_Exact_or_Synonym":
            return candidate, match

    taxid = parse_taxid(host_taxid)
    if (
        taxid is not None
        and taxid in nodes
        and taxid in sci_names
        and not is_virus(taxid, nodes)
    ):
        rank = nodes[taxid][1]
        candidate = {"field": "host_ncbi_tax_id", "value": str(host_taxid)}
        return candidate, (
            taxid,
            sci_names[taxid],
            rank,
            1.0,
            "NCBI_Host_TaxID",
        )

    for candidate, match in candidate_matches:
        if match and match[0] is not None and match[4] == "SapBERT_ML":
            return candidate, match

    low_confidence_matches = [
        (candidate, match)
        for candidate, match in candidate_matches
        if match and match[4] == "Low_Confidence_Unmatched"
    ]
    if low_confidence_matches:
        return max(low_confidence_matches, key=lambda item: item[1][3])
    return None, (None, None, None, 0.0, "Empty")
