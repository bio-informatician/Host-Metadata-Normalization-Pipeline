import argparse
import heapq
import re
from collections import Counter
from pathlib import Path


MISSING_VALUES = {"", "-", "na", "n/a", "nan", "none", "null", r"\n"}
IDENTIFIER_TOKENS = {
    "accession",
    "accessions",
    "checksum",
    "guid",
    "hash",
    "id",
    "ids",
    "identifier",
    "identifiers",
    "md5",
    "taxid",
    "taxids",
    "uuid",
}


def _is_missing(value: str) -> bool:
    return value.strip().casefold() in MISSING_VALUES


def _column_is_identifier(name: str) -> bool:
    tokens = set(re.findall(r"[a-z0-9]+", name.casefold()))
    return bool(tokens & IDENTIFIER_TOKENS)


def _features(fields, content_columns):
    features = []
    for column in content_columns:
        value = fields[column].strip()
        if not _is_missing(value):
            features.append((column, value.casefold()))
    return tuple(features)


def pick_diverse_rows(input_path: str, output_path: str, target: int = 100) -> None:
    with open(input_path, "r", encoding="utf-8", buffering=8 * 1024 * 1024) as fin:
        header = fin.readline()
        if not header:
            return

        headers = header.lstrip("\ufeff").rstrip("\r\n").split("\t")
        num_cols = len(headers)
        content_columns = [
            index
            for index, name in enumerate(headers)
            if not _column_is_identifier(name)
        ]
        frequencies = [Counter() for _ in headers]
        malformed_rows = 0

        for line in fin:
            fields = line.rstrip("\r\n").split("\t")
            if len(fields) != num_cols:
                malformed_rows += 1
                continue
            for column, value in _features(fields, content_columns):
                frequencies[column][value] += 1

    candidate_limit = max(target * 20, 1000)
    candidate_heap = []
    with open(input_path, "r", encoding="utf-8", buffering=8 * 1024 * 1024) as fin:
        fin.readline()
        for row_number, line in enumerate(fin):
            fields = line.rstrip("\r\n").split("\t")
            if len(fields) != num_cols:
                continue
            row_features = _features(fields, content_columns)
            rarity = sum(
                1.0 / frequencies[column][value]
                for column, value in row_features
            )
            rank = (len(row_features), rarity, -row_number)
            candidate = (*rank, row_number, line, row_features)
            if len(candidate_heap) < candidate_limit:
                heapq.heappush(candidate_heap, candidate)
            elif rank > candidate_heap[0][:3]:
                heapq.heapreplace(candidate_heap, candidate)

    candidates = {
        row_number: (line, row_features)
        for _, _, _, row_number, line, row_features in candidate_heap
    }
    seen_per_column = [set() for _ in headers]
    selected_rows = []

    while candidates and len(selected_rows) < target:
        best_row = None
        best_score = None
        for row_number, (_, row_features) in candidates.items():
            novel_features = [
                (column, value)
                for column, value in row_features
                if value not in seen_per_column[column]
            ]
            rarity = sum(
                1.0 / frequencies[column][value]
                for column, value in novel_features
            )
            score = (len(novel_features), rarity, -row_number)
            if best_score is None or score > best_score:
                best_row = row_number
                best_score = score

        if selected_rows and best_score[0] == 0:
            break

        line, row_features = candidates.pop(best_row)
        selected_rows.append((best_row, line))
        for column, value in row_features:
            seen_per_column[column].add(value)

    with open(output_path, "w", encoding="utf-8", buffering=1024 * 1024) as fout:
        fout.write(header)
        for _, line in sorted(selected_rows):
            fout.write(line if line.endswith("\n") else line + "\n")

    print(
        f"Collected {len(selected_rows)} rows; skipped {malformed_rows} "
        f"malformed rows; wrote {output_path}"
    )


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(
        description="Write a diverse TSV sample, up to the requested row count."
    )
    parser.add_argument("input_path", help="Path to the input TSV.")
    parser.add_argument(
        "output_path",
        nargs="?",
        help="Output path (default: <input>_sample_<target><extension>).",
    )
    parser.add_argument(
        "target",
        nargs="?",
        type=int,
        default=100,
        help="Maximum number of rows to collect (default: 100).",
    )
    args = parser.parse_args(argv)
    if args.target <= 0:
        parser.error("target must be a positive integer")

    input_path = Path(args.input_path)
    output_path = (
        Path(args.output_path)
        if args.output_path
        else input_path.with_name(
            f"{input_path.stem}_sample_{args.target}{input_path.suffix}"
        )
    )
    if input_path.resolve() == output_path.resolve():
        parser.error("output_path must not overwrite input_path")

    pick_diverse_rows(str(input_path), str(output_path), args.target)


if __name__ == "__main__":
    main()