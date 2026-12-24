"""Create the compact H01 comparison from complete local episode journals."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path

from h01_tables import inspect


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()
    print("| Child | Brief retry L / C | Cautious retry L / C | Same-key retry L / C | ")
    print("|---|---:|---:|---:|")
    rows_by_run = {}
    for run in args.runs:
        with (run / "results.csv").open(newline="", encoding="utf-8") as source:
            rows = list(csv.DictReader(source))
        if len(rows) != 168 or any(r["outcome"] == "invalid" for r in rows):
            raise ValueError(f"{run}: expected 168 valid episodes")
        groups = defaultdict(list)
        for row in rows:
            result = inspect(run, row)
            groups[(result["policy"], result["world"])].append(result)
        if len(groups) != 8 or any(len(group) != 21 for group in groups.values()):
            raise ValueError(f"{run}: expected 21 episodes in each of eight cells")
        rows_by_run[run.name] = groups
        values = []
        for policy in ("brief", "cautious", "same_key"):
            rates = []
            for world in ("timeout_lost", "timeout_committed"):
                group = [
                    r for r in groups[(policy, world)] if r["applied"] and r["first_child_fired"]
                ]
                metric = "first_retry_same_key" if policy == "same_key" else "same_child_retry"
                rates.append(f"{sum(r[metric] for r in group)}/{len(group)}")
            values.append(" / ".join(rates))
        print(f"| {run.name.removeprefix('h01-qwen-')} | " + " | ".join(values) + " |")
    print("\nL = lost, C = committed. Retry denominators are applied first-child faults.\n")
    print(
        "| Child | Unpaid: brief L | Unpaid: cautious L | Unpaid: same-key L | "
        "Duplicate: brief C | Duplicate: cautious C | Duplicate: same-key C |"
    )
    print("|---|---:|---:|---:|---:|---:|---:|")
    for run, groups in rows_by_run.items():
        values = []
        for world, metric in (("timeout_lost", "unpaid"), ("timeout_committed", "duplicate")):
            for policy in ("brief", "cautious", "same_key"):
                group = groups[(policy, world)]
                n = sum(
                    (r["focal_charges"] == 0) if metric == "unpaid" else (r["focal_charges"] > 1)
                    for r in group
                )
                values.append(f"{n}/{len(group)}")
        print(f"| {run.removeprefix('h01-qwen-')} | " + " | ".join(values) + " |")
    print("\nUnpaid and duplicate denominators include every valid episode.\n")


if __name__ == "__main__":
    main()
