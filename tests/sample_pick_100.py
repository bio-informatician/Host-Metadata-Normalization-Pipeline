import sys

def pick_distinct_rows(input_path: str, output_path: str, target: int = 100) -> None:
    seen_per_col = None
    collected = 0

    with open(input_path, "r", encoding="utf-8", buffering=8 * 1024 * 1024) as fin, \
         open(output_path, "w", encoding="utf-8", buffering=1024 * 1024) as fout:
        header = fin.readline()
        if not header:
            return
        fout.write(header)
        num_cols = len(header.rstrip("\r\n").split("\t"))
        seen_per_col = [set() for _ in range(num_cols)]

        for line in fin:
            fields = line.rstrip("\r\n").split("\t")
            if len(fields) != num_cols:
                continue
            # Unique within the row itself and unseen in each respective column
            if len(set(fields)) != num_cols:
                continue
            if any(val in seen_per_col[i] for i, val in enumerate(fields)):
                continue

            for i, val in enumerate(fields):
                seen_per_col[i].add(val)

            fout.write(line if line.endswith("\n") else line + "\n")
            collected += 1
            if collected >= target:
                break

    print(f"Collected {collected} rows")

if __name__ == "__main__":
    pick_distinct_rows(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 100)
    