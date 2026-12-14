import tempfile
import unittest
from pathlib import Path

from sample_pick_100 import main


class SamplePickerCliTests(unittest.TestCase):
    def test_input_only_writes_a_diverse_sample_to_default_output(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            input_path = Path(temporary_directory) / "input.tsv"
            output_path = Path(temporary_directory) / "input_sample_100.tsv"
            input_path.write_text(
                "record_id\thost\tgroup\tnote\n"
                "r1\tA\tx\t\n"
                "r2\tA\tx\tNA\n"
                "r3\tB\ty\t\n"
                "r4\tC\ty\tz\n"
                "r5\tD\ty\tz\n",
                encoding="utf-8",
            )

            main([str(input_path)])

            self.assertEqual(
                output_path.read_text(encoding="utf-8").splitlines(),
                [
                    "record_id\thost\tgroup\tnote",
                    "r1\tA\tx\t",
                    "r3\tB\ty\t",
                    "r4\tC\ty\tz",
                    "r5\tD\ty\tz",
                ],
            )

    def test_identical_rows_still_produce_one_sample_row(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            input_path = Path(temporary_directory) / "input.tsv"
            output_path = Path(temporary_directory) / "input_sample_100.tsv"
            input_path.write_text(
                "record_id\tfield_a\tfield_b\n"
                "id1\tsame\tsame\n"
                "id2\tsame\tsame\n",
                encoding="utf-8",
            )

            main([str(input_path)])

            self.assertEqual(
                output_path.read_text(encoding="utf-8").splitlines(),
                ["record_id\tfield_a\tfield_b", "id1\tsame\tsame"],
            )

    def test_explicit_output_and_target_are_still_supported(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            input_path = Path(temporary_directory) / "input.tsv"
            output_path = Path(temporary_directory) / "chosen.tsv"
            input_path.write_text("column\nfirst\nsecond\n", encoding="utf-8")

            main([str(input_path), str(output_path), "1"])

            self.assertEqual(
                output_path.read_text(encoding="utf-8").splitlines(),
                ["column", "first"],
            )


if __name__ == "__main__":
    unittest.main()
