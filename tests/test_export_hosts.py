import unittest

from virus_host_normalizer.export_hosts_from_elasticsearch import build_input_rows


class ExportHostRecordsTests(unittest.TestCase):
    def test_prefers_scientific_names_and_exports_each_host(self):
        hits = iter(
            [
                {
                    "_id": "virus-1",
                    "_source": {
                        "0co": "10239",
                        "0bw": ["Homo sapiens", "Mus musculus"],
                        "0al": ["human"],
                    },
                }
            ]
        )

        rows = list(build_input_rows(hits))

        self.assertEqual([row["raw_host"] for row in rows], ["Homo sapiens", "Mus musculus"])
        self.assertEqual(
            [row["source_host_field"] for row in rows],
            ["host_natural_scientific_name", "host_natural_scientific_name"],
        )
        self.assertEqual([row["record_id"] for row in rows], ["virus-1", "virus-1"])
        self.assertTrue(all(row["virus_taxid"] == "10239" for row in rows))

    def test_falls_back_to_common_name_and_preserves_original_fields(self):
        hit = {
            "_id": "virus-2",
            "_source": {
                "0co": 11111.0,
                "0bw": None,
                "0al": "human",
            },
        }

        row = next(build_input_rows(iter([hit])))

        self.assertEqual(row["raw_host"], "human")
        self.assertEqual(row["source_host_field"], "host_natural_common_name")
        self.assertEqual(row["virus_taxid"], "11111")
        self.assertEqual(row["raw_host_scientific_name"], "null")
        self.assertEqual(row["raw_host_common_name"], '"human"')

    def test_skips_records_without_host_values_and_ambiguous_taxid(self):
        hits = iter(
            [
                {"_id": "no-host", "_source": {"0co": "123"}},
                {
                    "_id": "multiple-taxids",
                    "_source": {
                        "0co": ["123", "456"],
                        "0bw": "Canis lupus",
                    },
                },
            ]
        )

        rows = list(build_input_rows(hits))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["record_id"], "multiple-taxids")
        self.assertEqual(rows[0]["virus_taxid"], "")


if __name__ == "__main__":
    unittest.main()
