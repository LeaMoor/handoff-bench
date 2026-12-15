"""Summarize Hermes M7 parity and model-pair smoke runs."""

import argparse
import csv
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    paths = parser.parse_args().runs
    print(
        "run | cell | outcome | fault fired | parent models | child models | "
        "audit requests | cost USD"
    )
    total = 0.0
    for run in paths:
        with (run / "results.csv").open(newline="", encoding="utf-8") as source:
            rows = list(csv.DictReader(source))
        for row in sorted(rows, key=lambda x: int(x["cell"])):
            hook_file = run / row["episode_id"] / "hermes_hooks.jsonl"
            hooks = [json.loads(line) for line in hook_file.read_text().splitlines()]
            requests = [h for h in hooks if h.get("kind") == "api_request"]
            audits = [h for h in hooks if h.get("kind") == "parity_request"]
            parent = sorted({h.get("model", "?") for h in requests if h["actor"] == "orchestrator"})
            child = sorted({h.get("model", "?") for h in requests if h["actor"].startswith("sub-")})
            cost = float(row["cost"])
            total += cost
            print(
                f"{run.name} | {row['cell']} | {row['outcome']} | {row['fault_fired']} | "
                f"{','.join(parent)} | {','.join(child)} | {len(audits)} | {cost:.6f}"
            )
    print(f"Total cost USD: {total:.6f}")


if __name__ == "__main__":
    main()
