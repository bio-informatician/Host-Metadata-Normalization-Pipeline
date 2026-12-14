import csv
import tempfile
import unittest
from pathlib import Path

from virus_host_normalizer.input_data import (
    parse_taxid,
    read_input_rows,
    select_host_candidate,
)


CUSTOM_COLUMNS = (
    "virjendb_accession",
    "tax_id_ncbi",
    "species_ncbi",
    "host_species",
    "insdc_accession",
    "host_common_name",
    "organism_name",
    "host_ncbi_tax_id",
    "species_ictv",
    "host_group_ictv",
    "host_accession",
    "collection_source_host_tissue",
    "host_group_bvbrc",
    "host_species_name_gtdb",
    "host_lineage_names",
)


class InputDataTests(unittest.TestCase):
    def write_tsv(self, columns, row):
        temporary_file = tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            suffix=".tsv",
            delete=False,
        )
        self.addCleanup(Path(temporary_file.name).unlink, missing_ok=True)
        with temporary_file:
            writer = csv.DictWriter(
                temporary_file,
                fieldnames=columns,
                delimiter="\t",
            )
            writer.writeheader()
            writer.writerow(row)
        return temporary_file.name

    def test_custom_input_maps_requested_fields_and_retains_metadata(self):
        row = {
            "virjendb_accession": "vj0001",
            "tax_id_ncbi": "1246",
            "species_ncbi": "Virus species",
            "host_species": "",
            "host_common_name": "common host",
            "host_ncbi_tax_id": "1639",
            "host_species_name_gtdb": "Listeria monocytogenes",
        }
        rows = read_input_rows(self.write_tsv(CUSTOM_COLUMNS, row))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["record_id"], "vj0001")
        self.assertEqual(rows[0]["virus_taxid"], "1246")
        self.assertEqual(rows[0]["raw_host"], "")
        self.assertEqual(
            [candidate["field"] for candidate in rows[0]["host_candidates"]],
            ["host_species_name_gtdb", "host_common_name"],
        )
        self.assertEqual(
            rows[0]["source_metadata"]["species_ncbi"],
            "Virus species",
        )

    def test_custom_input_prefers_primary_host_name_and_deduplicates_fallbacks(self):
        row = {
            "virjendb_accession": "vj0002",
            "tax_id_ncbi": "1246",
            "species_ncbi": "",
            "host_species": "Listeria monocytogenes",
            "host_common_name": "Listeria monocytogenes",
            "host_species_name_gtdb": "Listeria monocytogenes",
        }
        rows = read_input_rows(self.write_tsv(CUSTOM_COLUMNS, row))

        self.assertEqual(
            rows[0]["host_candidates"],
            [{"field": "host_species", "value": "Listeria monocytogenes"}],
        )

    def test_legacy_input_format_remains_supported(self):
        columns = (
            "record_id",
            "virus_taxid",
            "raw_host",
            "source_host_field",
        )
        rows = read_input_rows(
            self.write_tsv(
                columns,
                {
                    "record_id": "virus-1",
                    "virus_taxid": "10239",
                    "raw_host": "Canis lupus",
                    "source_host_field": "host_natural_scientific_name",
                },
            )
        )

        self.assertEqual(rows[0]["record_id"], "virus-1")
        self.assertEqual(rows[0]["host_candidates"][0]["value"], "Canis lupus")
        self.assertEqual(
            rows[0]["source_host_field"],
            "host_natural_scientific_name",
        )

    def test_host_taxid_is_used_when_no_host_name_resolves(self):
        candidate, match = select_host_candidate(
            [],
            "1639.0",
            {},
            {1639: (2, "species")},
            {1639: "Listeria monocytogenes"},
            lambda taxid, nodes: False,
        )

        self.assertEqual(candidate["field"], "host_ncbi_tax_id")
        self.assertEqual(match[0], 1639)
        self.assertEqual(match[1], "Listeria monocytogenes")
        self.assertEqual(match[4], "NCBI_Host_TaxID")

    def test_exact_host_name_takes_precedence_over_supplemental_taxid(self):
        candidates = [
            {
                "field": "host_species_name_gtdb",
                "value": "Listeria monocytogenes",
                "cleaned_value": "Listeria monocytogenes",
            }
        ]
        candidate, match = select_host_candidate(
            candidates,
            "999",
            {
                "Listeria monocytogenes": (
                    1639,
                    "Listeria monocytogenes",
                    "species",
                    1.0,
                    "NCBI_Exact_or_Synonym",
                )
            },
            {1639: (2, "species"), 999: (2, "species")},
            {1639: "Listeria monocytogenes", 999: "Other host"},
            lambda taxid, nodes: False,
        )

        self.assertEqual(candidate["field"], "host_species_name_gtdb")
        self.assertEqual(match[0], 1639)

    def test_taxid_parser_accepts_integer_values_and_rejects_non_taxids(self):
        self.assertEqual(parse_taxid("1639"), 1639)
        self.assertEqual(parse_taxid("1639.0"), 1639)
        self.assertIsNone(parse_taxid("unknown"))


if __name__ == "__main__":
    unittest.main()
