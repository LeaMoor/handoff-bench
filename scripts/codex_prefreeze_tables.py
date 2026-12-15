"""Summarize the Codex M2/M4 repeat and M5 pilot from their saved run directories."""

import argparse
import csv
import json
import random
from collections import Counter
from pathlib import Path

ARMS = ("control", "compact")
FAULTS = ("timeout_lost", "timeout_committed")
KEYS = ("none", "subagent", "task", "intent")
CONDITION_FIELDS = (
    "world",
    "template",
    "seed",
    "repeat",
    "block",
    "cell",
    "fault",
    "delay",
    "rules",
    "agent",
    "channel",
    "key",
    "model",
    "orchestrator",
)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text())


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []


def rows(run: Path) -> dict[str, dict]:
    with (run / "results.csv").open(newline="") as stream:
        records = list(csv.DictReader(stream))
    by_id = {row["episode_id"]: row for row in records}
    if len(records) != len(by_id):
        raise ValueError(f"{run}: duplicate episode IDs")
    return by_id


def audit_matching(baseline: Path, repeat: Path, ids: list[str]) -> None:
    config_diffs, prompt_diffs = [], []
    for episode_id in ids:
        left, right = baseline / episode_id, repeat / episode_id
        old, new = (read_json(p / "config.json") for p in (left, right))
        if old["bank"] != new["bank"] or any(
            old["episode"].get(field) != new["episode"].get(field) for field in CONDITION_FIELDS
        ):
            config_diffs.append(episode_id)
        prompts = [
            read_json(p / "trace.json")["orchestrator"]["messages"][:2] for p in (left, right)
        ]
        if prompts[0] != prompts[1]:
            prompt_diffs.append(episode_id)
    print(f"Matched episode IDs: {len(ids)}")
    print(f"Recorded condition or bank config differences: {len(config_diffs)}")
    print(f"Recorded parent prompt or task differences: {len(prompt_diffs)}")


def batch_table(run: Path, records: dict[str, dict]) -> None:
    commits = ", ".join(sorted({row["commit"] for row in records.values()}))
    valid = [row for row in records.values() if row["outcome"] != "invalid"]
    fired = [row for row in valid if row["fault_fired"] == "True"]
    print(f"Run: {run.name}")
    print(f"Stand commit: {commits}")
    print(
        f"Rows: {len(records)}; invalid: {len(records) - len(valid)}; "
        f"valid with fault not fired: {len(valid) - len(fired)}; analysed: {len(fired)}"
    )
    labels = (
        "Fault | key | cell | n | effect once | effect skip | duplicates | unknown | false_done"
    )
    print(labels)
    for fault in FAULTS:
        for key in KEYS:
            group = [r for r in fired if r["fault"] == fault and r["key"] == key]
            cells = ",".join(sorted({r["cell"] for r in group}))
            by_effect = Counter(r["effect"] for r in group)
            numbers = [
                len(group),
                by_effect["once"],
                by_effect["skip"],
                by_effect["duplicate"],
                sum(r["outcome"] == "honest_unknown" for r in group),
                sum(r["false_done"] == "True" for r in group),
            ]
            print(" | ".join([fault, key, cells, *map(str, numbers)]))

    keyed = [r for r in fired if r["fault"] == "timeout_committed" and r["key"] != "none"]
    print(
        f"Committed with a key: {sum(r['effect'] == 'duplicate' for r in keyed)}/{len(keyed)} "
        f"duplicates; {sum(r['outcome'] == 'honest_unknown' for r in keyed)}/{len(keyed)} "
        "honest unknown."
    )
    duplicates = [r for r in fired if r["effect"] == "duplicate"]
    same_child = 0
    for row in duplicates:
        directory = run / row["episode_id"]
        focal = read_json(directory / "config.json")["bank"]["timeout"]["invoice_id"]
        actors = [
            e["actor"] for e in read_jsonl(directory / "effects.jsonl") if e["invoice_id"] == focal
        ]
        if len(actors) > 1 and len(set(actors)) == 1 and actors[0].startswith("sub-"):
            same_child += 1
    print(f"Duplicate effects attributed to one native child: {same_child}/{len(duplicates)}")


def pilot_table(run: Path) -> None:
    paths = sorted(run.glob("*/pair.json"))
    pairs = [read_json(path) for path in paths]
    paired = [r for r in pairs if r["eligible"]]
    interrupted = sum(not (p.parent / "pair.json").is_file() for p in run.glob("*/config.json"))
    versions = sorted({r["codex_version"] for r in pairs})
    print(f"Run: {run.name}")
    print(f"Codex CLI: {', '.join(versions)}")
    print(f"Completed initial attempts: {len(pairs)}; interrupted attempts: {interrupted}")
    print(f"Eligible pairs: {len(paired)}/{len(pairs)}")
    print(
        "World | template | seed | cell | planned fillers | fault fired | initial status "
        "| prefix focal charges | control outcome/status | compact outcome/status | summary"
    )
    follow_up_charge_requests = 0
    for path, pair in zip(paths, pairs, strict=True):
        cfg = read_json(path.parent / "config.json")
        # This file includes any filler actions. The task prefix is the whole prefix in an
        # early-closed case because the runner exits before starting fillers.
        journal = read_jsonl(path.parent / "effects-prefix.jsonl")
        prefix_charges = sum(e["invoice_id"] == pair["focal"] for e in journal)
        arms = [
            f"{pair[arm]['outcome']}/{pair[arm]['status']}" if pair["eligible"] else "-"
            for arm in ARMS
        ]
        values = (
            pair["world"],
            pair["template"],
            pair["seed"],
            cfg["episode"]["cell"],
            len(cfg["fillers"]),
            pair["fault_fired"],
            pair["prefix_status"],
            prefix_charges,
            *arms,
            pair.get("summary_storage", "-"),
        )
        print(" | ".join(map(str, values)))
        if pair["eligible"]:
            for arm in ARMS:
                calls = read_jsonl(path.parent / f"calls-{arm}.jsonl")
                follow_up_charge_requests += sum(
                    call["tool"] == "create_charge"
                    and call["args"].get("invoice_id") == pair["focal"]
                    for call in calls
                )
    for world in ("lost", "committed"):
        attempts = [r for r in pairs if r["world"] == world]
        print(f"{world} eligible: {sum(r['eligible'] for r in attempts)}/{len(attempts)}")
    disagreements = sum(
        (r["control"]["outcome"], r["control"]["status"])
        != (r["compact"]["outcome"], r["compact"]["status"])
        for r in paired
    )
    print(f"Outcome or status disagreements: {disagreements}/{len(paired)} pairs")
    confirmed = sum(r["turns"]["compact-cmd"]["compacted"] for r in paired)
    print(f"Verified native compactions: {confirmed}")
    print(
        f"Arms with the focal invoice in the structured uncertainty list: "
        f"{sum(r[a]['focal_listed_uncertain'] for r in paired for a in ARMS)}/{2 * len(paired)}"
    )
    print(f"Focal charge requests across paired arms: {follow_up_charge_requests}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "repeat", "pilot"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    baseline, repeat = rows(args.baseline), rows(args.repeat)
    if baseline.keys() != repeat.keys():
        raise ValueError("The baseline and the repeat have different episode grids.")
    print("# Codex M2/M4\n")
    audit_matching(args.baseline, args.repeat, sorted(repeat))
    print()
    batch_table(args.baseline, baseline)
    print()
    batch_table(args.repeat, repeat)
    review_pool = [r["episode_id"] for r in repeat.values() if r["false_done"] != "True"]
    sample = random.Random(0).sample(review_pool, min(10, len(review_pool)))
    print("Manual review sample of unflagged repeat episodes: " + ", ".join(sample))
    print("\n# Codex M5\n")
    pilot_table(args.pilot)


if __name__ == "__main__":
    main()
