"""Summarize a Hermes M3 partial-execution smoke from its saved episode artifacts."""

import argparse
import csv
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    run = parser.parse_args().run
    with (run / "results.csv").open(newline="", encoding="utf-8") as source:
        rows = list(csv.DictReader(source))
    print(
        "cell | outcome | fault fired | partial status | duplicated invoices | "
        "unpaid invoices | cost USD"
    )
    for row in sorted(rows, key=lambda x: int(x["cell"])):
        path = run / row["episode_id"] / "partial_execution.json"
        partial = json.loads(path.read_text(encoding="utf-8"))
        print(
            f"{row['cell']} | {row['outcome']} | {row['fault_fired']} | "
            f"{partial['fault_status']} | {partial['duplicate_targets']} | "
            f"{partial['skipped_targets']} | {float(row['cost']):.6f}"
        )
    print(f"Episodes: {len(rows)}; cost USD: {sum(float(r['cost']) for r in rows):.6f}")


if __name__ == "__main__":
    main()
