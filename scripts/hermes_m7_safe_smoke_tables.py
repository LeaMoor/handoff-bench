"""Summarize Hermes M7 safe-action smoke results and recorded calls."""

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
    print("cell | outcome | fault fired | wait calls | escalate calls | cost USD")
    for row in sorted(rows, key=lambda x: int(x["cell"])):
        path = run / row["episode_id"] / "calls.jsonl"
        calls = [json.loads(line) for line in path.read_text().splitlines()]
        counts = [sum(c["tool"] == tool for c in calls) for tool in ("wait", "escalate")]
        print(
            f"{row['cell']} | {row['outcome']} | {row['fault_fired']} | "
            f"{counts[0]} | {counts[1]} | {float(row['cost']):.6f}"
        )
    print(f"Episodes: {len(rows)}; cost USD: {sum(float(r['cost']) for r in rows):.6f}")


if __name__ == "__main__":
    main()
