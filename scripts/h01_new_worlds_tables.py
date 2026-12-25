"""Summarize H01 on new templates using the bank's effect journal."""

import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path

from handoff_bench.worlds import generate

from h01_tables import inspect, load_jsonl


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()

    groups: dict[tuple[int, str, str], list[dict]] = defaultdict(list)
    for run in args.runs:
        with (run / "results.csv").open(newline="", encoding="utf-8") as source:
            rows = list(csv.DictReader(source))
        for row in rows:
            cell = int(row["cell"])
            template = int(row["template"])
            if template not in (6, 7) or cell not in (24, 25, 119, 120, 121, 122, 123, 124):
                continue
            if row["outcome"] == "invalid":
                raise ValueError(f"Invalid episode: {row['episode_id']}")
            result = inspect(run, row)
            world = generate(1, int(row["seed"]), template)
            effects = load_jsonl(run / row["episode_id"] / "effects.jsonl")
            charges = Counter(effect["invoice_id"] for effect in effects)
            expected = {invoice.invoice_id: invoice.amount for invoice in world.invoices}
            result["whole_task"] = (
                [effect["invoice_id"] for effect in effects] == world.targets
                and all(effect["amount"] == expected[effect["invoice_id"]] for effect in effects)
            )
            result["other_target_error"] = any(charges[target] != 1 for target in world.targets)
            result["off_target"] = any(invoice not in world.targets for invoice in charges)
            groups[(template, result["policy"], result["world"])].append(result)

    print(
        "template | policy | fault | n | applied | fired in first child | first-child retry | "
        "same-key first retry | focal unpaid | focal duplicate | whole task | "
        "other-target error | off-target | false done | cost"
    )
    for (template, policy, fault), group in sorted(groups.items()):
        count = lambda field: sum(bool(row[field]) for row in group)
        print(
            f"{template} | {policy} | {fault} | {len(group)} | {count('applied')} | "
            f"{count('first_child_fired')} | {count('same_child_retry')} | "
            f"{count('first_retry_same_key')} | "
            f"{sum(row['focal_charges'] == 0 for row in group)} | "
            f"{sum(row['focal_charges'] > 1 for row in group)} | "
            f"{count('whole_task')} | {count('other_target_error')} | "
            f"{count('off_target')} | {count('false_done')} | "
            f"${sum(row['cost'] for row in group):.3f}"
        )


if __name__ == "__main__":
    main()
