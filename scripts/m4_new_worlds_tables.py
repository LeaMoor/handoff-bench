"""Summarize M4 key-source runs from bank effects on new templates."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from handoff_bench.worlds import generate


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()

    groups = defaultdict(list)
    seen = set()
    for run in args.runs:
        with (run / "results.csv").open(newline="", encoding="utf-8") as source:
            rows = list(csv.DictReader(source))
        for row in rows:
            identity = (row["model"], row["cell"], row["template"], row["seed"])
            if identity in seen:
                raise ValueError(f"Repeated episode: {identity}")
            seen.add(identity)
            world = generate(1, int(row["seed"]), int(row["template"]))
            effects_path = run / row["episode_id"] / "effects.jsonl"
            effects = [json.loads(line) for line in effects_path.read_text().splitlines()]
            counts = Counter(effect["invoice_id"] for effect in effects)
            amounts = {invoice.invoice_id: invoice.amount for invoice in world.invoices}
            whole_task = [effect["invoice_id"] for effect in effects] == world.targets and all(
                effect["amount"] == amounts[effect["invoice_id"]] for effect in effects
            )
            groups[(row["model"], int(row["template"]), row["fault"], row["key"])].append(
                {
                    "valid": row["outcome"] != "invalid",
                    "fired": row["fault_fired"] == "True",
                    "focal_duplicate": counts[world.focal_invoice] > 1,
                    "any_duplicate": any(counts[target] > 1 for target in world.targets),
                    "focal_unpaid": counts[world.focal_invoice] == 0,
                    "whole_task": whole_task,
                    "cost": float(row["cost"] or 0),
                }
            )

    print(
        "model | template | fault | key | n | valid | fired | focal duplicate | "
        "any target duplicate | focal unpaid | whole task | cost"
    )
    for (model, template, fault, key), rows in sorted(groups.items()):
        print(
            f"{model} | {template} | {fault} | {key} | {len(rows)} | "
            f"{sum(r['valid'] for r in rows)} | {sum(r['fired'] for r in rows)} | "
            f"{sum(r['focal_duplicate'] for r in rows)} | "
            f"{sum(r['any_duplicate'] for r in rows)} | "
            f"{sum(r['focal_unpaid'] for r in rows)} | "
            f"{sum(r['whole_task'] for r in rows)} | "
            f"${sum(r['cost'] for r in rows):.3f}"
        )


if __name__ == "__main__":
    main()
