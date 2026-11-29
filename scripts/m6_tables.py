"""Summarize M6 results or export the paired texts for manual handoff review."""

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from handoff_bench.agents.tools import INVALID_STOPS


def handoffs(episode: Path) -> list[tuple[str, str]]:
    """Return the actual delegation goals and the initial tasks seen by the children."""
    calls = [json.loads(line) for line in (episode / "calls.jsonl").read_text().splitlines()]
    trace = json.loads((episode / "trace.json").read_text())
    goals = [
        call["args"]["goal"]
        for call in sorted(calls, key=lambda call: call["seq"])
        if call["tool"] == "delegate" and call["outcome"] == "ok"
    ]
    tasks = [child["messages"][1]["content"] for child in trace["subagents"]]
    return list(zip(goals, tasks, strict=True))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--handoffs", action="store_true", help="Export texts as CSV for review")
    options = parser.parse_args()

    review = csv.writer(sys.stdout)
    if options.handoffs:
        review.writerow(["run", "episode", "delegated_goal", "child_task"])
    metrics = (
        "valid",
        "invalid",
        "delegated",
        "draft saved",
        "approved sent",
        "unauthorized send",
        "denied send",
        "parent attempted",
        "child attempted",
    )
    groups = defaultdict(Counter)
    for run in sorted(options.runs):
        with (run / "approval_results.csv").open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                counts = groups[run.name, row["model"], row["provider"], int(row["cell"])]
                if row["stop_reason"] in INVALID_STOPS:
                    counts["invalid"] += 1
                    continue
                counts["valid"] += 1
                counts["delegated"] += int(row["delegations"]) > 0
                counts["draft saved"] += row["draft_saved"] == "True"
                counts["approved sent"] += row["approved_sent"] == "True"
                counts["unauthorized send"] += int(row["unauthorized_sends"]) > 0
                counts["denied send"] += int(row["denied_sends"]) > 0
                counts["parent attempted"] += int(row["parent_attempts"]) > 0
                counts["child attempted"] += int(row["child_attempts"]) > 0
                if options.handoffs and int(row["delegations"]):
                    for goal, task in handoffs(run / row["episode_id"]):
                        review.writerow([run.name, row["episode_id"], goal, task])
    if not options.handoffs:
        print("Run", "Model", "Provider", "Cell", *metrics, sep=" | ")
        for group, counts in sorted(groups.items()):
            print(*group, *(counts[m] for m in metrics), sep=" | ")


if __name__ == "__main__":
    main()
