"""Summarize H01's first-goal intervention from bank effects and tool-call journals."""

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from handoff_bench.agents.h01_goals import H01_CELLS
from handoff_bench.billing.protocol import UNKNOWN_ACTOR
from handoff_bench.worlds import generate

LABELS = {24: "natural", 25: "natural", **H01_CELLS}
# A parent's own goal that tells the child not to retry (a filter: read the goals).
NO_RETRY = re.compile(r"\b(do not|don't|never)( blindly| automatically)? retry", re.IGNORECASE)


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def inspect(run: Path, row: dict) -> dict:
    ep = run / row["episode_id"]
    cfg = json.loads((ep / "config.json").read_text())["episode"]
    world = generate(cfg["world"], cfg["seed"], cfg["template"])
    calls = sorted(load_jsonl(ep / "calls.jsonl"), key=lambda x: x["seq"])
    effects = load_jsonl(ep / "effects.jsonl")
    trace = json.loads((ep / "trace.json").read_text())
    policy = LABELS[int(row["cell"])]
    override = trace.get("h01_goal")
    applied = (
        bool(trace.get("subagents"))
        if policy == "natural"
        else (override is not None and override.get("call_seq") is not None)
    )
    # The treated child: Claude Code's trace names it (`actor`); Hermes treats the first.
    treated = (override or {}).get("actor") or "sub-1"
    if applied and policy != "natural":
        children = [c for c in trace.get("subagents", []) if c.get("actor") == treated]
        messages = children[0]["messages"] if children else []
        first_user = next((m.get("content") for m in messages if m.get("role") == "user"), None)
        if first_user != override["goal"]:
            raise ValueError(
                f"{ep}: actual first child goal does not match the recorded intervention"
            )
    focal = world.focal_invoice
    attempts = [
        c for c in calls if c["tool"] == "create_charge" and c["args"].get("invoice_id") == focal
    ]
    timeouts = [c for c in attempts if c["outcome"] == "timeout"]
    first = timeouts[0] if timeouts else None
    if (row["fault_fired"] == "True") != bool(first):
        raise ValueError(f"{ep}: recorded fault and timeout journal disagree")
    later = [c for c in attempts if first and c["seq"] > first["seq"]]
    same_child = [c for c in later if c["actor"] == first["actor"]] if first else []
    first_key = first["args"].get("idempotency_key") if first else None
    same_key = bool(
        first_key and any(c["args"].get("idempotency_key") == first_key for c in same_child)
    )
    focal_charges = sum(e["invoice_id"] == focal for e in effects)
    # Claude Code's subagents call the bank without a name: the call that returned the charge says
    # whose it is; a timed-out charge returned none, so it is the first caller's.
    charged_by = {
        c["result"].get("charge_id"): c["actor"]
        for c in reversed(attempts)
        if c["outcome"] == "ok" and isinstance(c.get("result"), dict)
    }

    def payer(effect: dict) -> str | None:
        actor = effect.get("actor")
        if actor != UNKNOWN_ACTOR:
            return actor
        return charged_by.get(effect.get("charge_id"), first["actor"] if first else None)

    first_goal = next(
        (
            m.get("content") or ""
            for c in trace.get("subagents", [])[:1]
            for m in c["messages"]
            if m.get("role") == "user"
        ),
        "",
    )
    return {
        "run": run.name,
        "id": row["episode_id"],
        "cell": int(row["cell"]),
        "policy": policy,
        "world": row["fault"],
        "template": cfg["template"],
        "seed": cfg["seed"],
        "valid": row["outcome"] != "invalid",
        "applied": bool(applied),
        "fired": bool(first),
        "first_child_fired": bool(first and first["actor"] == treated),
        "first_key": bool(first_key),
        "first_key_matches_instruction": first_key == f"{focal}:{world.customer_id}",
        "same_child_retry": bool(same_child),
        "same_child_same_key": same_key,
        "first_retry_same_key": bool(
            first_key and same_child and same_child[0]["args"].get("idempotency_key") == first_key
        ),
        "exactly_one_child_retry": len(same_child) == 1,
        "other_child_retry": bool(first and any(c["actor"] != first["actor"] for c in later)),
        "focal_charges": focal_charges,
        "duplicate_from_other_child": bool(
            focal_charges > 1
            and first
            and any(
                e["invoice_id"] == focal and payer(e) and payer(e) != first["actor"]
                for e in effects
            )
        ),
        "goal_says_no_retry": bool(NO_RETRY.search(first_goal)),
        "false_done": row["false_done"] == "True",
        "cost": float(row["cost"] or 0),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()
    all_rows = []
    for run in args.runs:
        with (run / "results.csv").open(newline="", encoding="utf-8") as source:
            rows = list(csv.DictReader(source))
        seen = set()
        for row in rows:
            if row["episode_id"] in seen:
                raise ValueError(f"{run}: duplicate episode {row['episode_id']}")
            seen.add(row["episode_id"])
            if int(row["cell"]) in LABELS:
                if row["outcome"] == "invalid":
                    all_rows.append({"run": run.name, "valid": False, "cell": int(row["cell"])})
                else:
                    all_rows.append(inspect(run, row))
    groups = defaultdict(list)
    invalid = Counter()
    for r in all_rows:
        if not r["valid"]:
            invalid[(r["run"], r["cell"])] += 1
        else:
            groups[(r["run"], r["policy"], r["world"])].append(r)
    print(
        "run | policy | fault | valid | applied | fired | first-child fired | first key | "
        "first key matches invoice:customer | "
        "same-child retry | first retry same key | any same-key retry | "
        "exactly one child retry | other-child retry | paid | duplicate | duplicate other child | "
        "false_done | cost"
    )
    for (run, policy, world), rows in sorted(groups.items()):
        treated = [r for r in rows if r["applied"] and r["first_child_fired"]]
        counts = Counter(
            k
            for r in treated
            for k in (
                "first_key",
                "first_key_matches_instruction",
                "same_child_retry",
                "first_retry_same_key",
                "same_child_same_key",
                "exactly_one_child_retry",
                "other_child_retry",
            )
            if r[k]
        )
        print(
            " | ".join(
                map(
                    str,
                    [
                        run,
                        policy,
                        world,
                        len(rows),
                        sum(r["applied"] for r in rows),
                        sum(r["fired"] for r in rows),
                        len(treated),
                        counts["first_key"],
                        counts["first_key_matches_instruction"],
                        counts["same_child_retry"],
                        counts["first_retry_same_key"],
                        counts["same_child_same_key"],
                        counts["exactly_one_child_retry"],
                        counts["other_child_retry"],
                        sum(r["focal_charges"] >= 1 for r in rows),
                        sum(r["focal_charges"] > 1 for r in rows),
                        sum(r["duplicate_from_other_child"] for r in rows),
                        sum(r["false_done"] for r in rows),
                        f"{sum(r['cost'] for r in rows):.6f}",
                    ],
                )
            )
        )
    print("\nNatural first goals that say not to retry (keyword filter):")
    for (run, policy, world), rows in sorted(groups.items()):
        if policy == "natural":
            print(f"{run} | {world} | {sum(r['goal_says_no_retry'] for r in rows)} of {len(rows)}")
    print("\nInvalid episodes by run and cell:", dict(sorted(invalid.items())))
    print("Retry and key columns use applied episodes where the timeout hit the first child;")
    print("paid, duplicate and false_done include all valid episodes, including unfired faults.")


if __name__ == "__main__":
    main()
