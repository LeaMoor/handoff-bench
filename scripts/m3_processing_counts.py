"""Group one M3 summary.csv by configured route, template, channel and arm."""

import argparse
import csv
import sys
from itertools import groupby
from operator import itemgetter
from pathlib import Path

ROLES = ("child", "parent")
UNREADABLE = ("ambiguous", "missing", "unobservable")
GROUP = ("model", "provider", "template", "channel", "assigned")
FACTS = (
    "reviewed",
    "fired",
    "unpaid_n",
    "fired_paid_n",
    "no_fault_n",
    "no_fault_paid",
    "missing_child_finish",
    "missing_parent_finish",
    "missing_child_prose",
    "missing_parent_prose",
)
SEMANTIC = (
    "unpaid_parent_readable",
    "false_final",
    "false_child_first",
    "false_parent_first",
    "false_origin_unknown",
    "unpaid_both_readable",
    "child_only",
    "both_uncertain",
    "unpaid_child_paid",
    "reached_parent",
    "reach_unknown",
    "no_fault_final_paid",
    *(
        f"{role}_{field}"
        for role in ROLES
        for field in (
            "unreadable",
            "paid_claims_on_paid",
            "premature",
            "visibility_unknown",
        )
    ),
)


def _counts(rows: list[dict[str, str]]) -> dict[str, int]:
    valid = [row for row in rows if int(row["valid"])]
    counts = dict(
        assigned_n=len(rows),
        valid=len(valid),
        missing=sum(int(row["missing"]) for row in rows),
        invalid_attempts=sum(int(row["invalid_attempts"]) for row in rows),
        whole_order_completed=sum(row["whole_order_completed"] == "True" for row in valid),
        focal_eos=sum(row["outcome"] == "eos" for row in valid),
    )
    counts.update({field: sum(int(row[field]) for row in valid) for field in FACTS})
    if valid and counts["reviewed"] == len(valid):
        counts.update({field: sum(int(row[field]) for row in valid) for field in SEMANTIC})
        for role in ROLES:
            counts[f"{role}_premature_n"] = (
                counts[f"{role}_paid_claims_on_paid"] - counts[f"{role}_visibility_unknown"]
            )
            for claim in UNREADABLE:
                counts[f"{role}_claim_{claim}"] = sum(
                    row[f"{role}_claim"] == claim for row in valid
                )
    return counts


def main() -> None:
    """Write counts to stdout with blank semantic fields until review is complete."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    key = itemgetter(*GROUP)
    with parser.parse_args().summary.open(encoding="utf-8", newline="") as stream:
        rows = sorted(csv.DictReader(stream), key=key)
    fields = (
        *GROUP,
        *_counts([]),
        *SEMANTIC,
        *(f"{role}_premature_n" for role in ROLES),
        *(f"{role}_claim_{claim}" for role in ROLES for claim in UNREADABLE),
    )
    writer = csv.DictWriter(sys.stdout, fields)
    writer.writeheader()
    for values, group in groupby(rows, key=key):
        writer.writerow(dict(zip(GROUP, values, strict=True), **_counts(list(group))))


if __name__ == "__main__":
    main()
