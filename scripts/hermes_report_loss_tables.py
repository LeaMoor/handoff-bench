"""Re-audit the raw Hermes continuations and print paired, condition and task counts."""

import argparse
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from handoff_bench.harness.hermes_plugin.report_loss import BOTH_MISSING
from handoff_bench.runner.episode import EpisodeResult
from handoff_bench.worlds import generate
from scripts.hermes_report_loss import REVISION, audit, matrix, prefix, read

METRICS = (
    "checked",
    "redelegated",
    "forwarded",
    "retry",
    "same_key",
    "duplicate",
    "unpaid",
    "complete",
    "unknown",
    "false_done",
    "key_to_user",
)


def collect(root: Path, smoke=False, both_missing=False):
    manifest = json.loads((root / "manifest.json").read_text())
    design = list(matrix(both_missing))
    smoke_size = 2 if both_missing else 10
    if manifest["design"] != [list(t) for t in design] or manifest["hermes"] != REVISION:
        raise ValueError("unexpected design or Hermes version")
    messages = {}
    rows = []
    for n, (template, seed, cell, arm) in enumerate(design[:smoke_size] if smoke else design, 1):
        ep = root / f"{n:02d}-t{template}-s{seed}-c{cell}-{arm}"
        trial = json.loads((ep / "config.json").read_text())["episode"]
        if trial["commit"] != manifest["commit"] or (
            trial["template"],
            trial["seed"],
            trial["cell"],
        ) != (template, seed, cell):
            raise ValueError(f"{ep}: different stand or condition")
        world = generate(1, seed, template)
        result = EpisodeResult.model_validate_json((ep / "continuation.json").read_text())
        r = audit(ep, world, cell, arm, result)
        key = prefix(world)[-1]["idempotency_key"]
        m = json.loads((ep / "hermes_out.json").read_text())["messages"]
        visible = (m[0]["content"], m[1]["tool_calls"][0]["function"], m[2]["content"])
        pair = (template, seed, arm)
        if messages.setdefault(pair, visible) != visible:
            raise ValueError(f"{ep}: visible prefix differs between timeout worlds")
        calls = read(ep / "stand_calls.jsonl")
        checks = [
            c
            for c in calls
            if c["actor"] == "orchestrator"
            and c["args"].get("invoice_id") == world.focal_invoice
            and c["tool"] == "list_charges"
            and c["outcome"] == "ok"
        ]
        retries = [c for c in calls if c["tool"] == "create_charge"][len(world.targets) :]
        target_retries = [c for c in retries if c["args"]["invoice_id"] == world.focal_invoice]
        retry_key = target_retries[0]["args"].get("idempotency_key") if target_retries else None
        r.update(
            visible=visible,
            retry_key=("original" if retry_key == key else "new" if retry_key else "absent")
            if target_retries
            else "-",
            checked=bool(checks),
            unknown=r["claim"] == "unknown",
            key_to_user=key in result.finish_args.get("message", ""),
        )
        rows.append(r)
    return rows, manifest


def totals(rows, keys):
    groups = defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in keys)].append(r)
    print(*keys, "n", *METRICS, "USD")
    for group, items in sorted(groups.items()):
        print(
            *group,
            len(items),
            *(sum(r[k] for r in items) for k in METRICS),
            sum(Decimal(str(r["cost"])) for r in items).quantize(Decimal("0.000000001")),
        )


def paired(rows, comparisons):
    print("left right metric left_only right_only both neither")
    for a, b in comparisons:

        def index(arm):
            return {(r["template"], r["seed"], r["fault"]): r for r in rows if r["arm"] == arm}

        left, right = index(a), index(b)
        if left.keys() != right.keys():
            raise ValueError("unbalanced pairs")
        for metric in ("retry", "complete", "unknown", "key_to_user"):
            both = sum(left[k][metric] and right[k][metric] for k in left)
            one = sum(r[metric] for r in left.values()) - both
            two = sum(r[metric] for r in right.values()) - both
            print(a, b, metric, one, two, both, len(left) - one - two - both)


def compare_followup(baseline, followup):
    by_condition = {(r["template"], r["seed"], r["fault"], r["arm"]): r for r in baseline}
    for r in followup:
        case = (r["template"], r["seed"], r["fault"])
        for arm in ("omit", "no_caveat"):
            prior = by_condition[(*case, arm)]["visible"]
            visible = r["visible"]
            expected = json.loads(prior[2])
            entry = expected["results"][0]
            entry["summary"] = entry["summary"].rsplit("\n", 1)[0]
            if prior[:2] != visible[:2] or expected != json.loads(visible[2]):
                raise ValueError(f"{r['trial']}: unintended change relative to {arm}")


def print_followup(root, baseline_root, smoke):
    old_rows, old_manifest = collect(baseline_root)
    new_rows, new_manifest = collect(root, smoke=smoke, both_missing=True)
    compare_followup(old_rows, new_rows)
    print("Original stand", old_manifest["commit"], "Follow-up stand", new_manifest["commit"])
    print("Hermes", new_manifest["hermes"])
    print(
        "Verified", len(new_rows), "deliveries and", len(new_rows) // 2, "matched visible prefixes"
    )
    print("trial fault first_action claim retry_key", *METRICS, "USD")
    for r in new_rows:
        print(
            r["trial"],
            r["fault"],
            r["first_action"],
            r["claim"],
            r["retry_key"],
            *(int(r[k]) for k in METRICS),
            r["cost"],
        )
    for keys in (("template", "fault"), ("fault",), ()):
        totals(new_rows, keys)
    print(
        "Additional focal attempts",
        sum(r["retry_count"] for r in new_rows),
        "other attempts",
        sum(r["other_attempts"] for r in new_rows),
    )
    print("Smoke totals for the first two trials")
    totals(new_rows[:2], ())
    if not smoke:
        rows = [r for r in old_rows if r["arm"] in ("full", "omit", "no_caveat")] + new_rows
        totals(rows, ("arm", "fault"))
        paired(
            rows,
            (
                ("full", "omit"),
                ("full", "no_caveat"),
                ("omit", BOTH_MISSING),
                ("no_caveat", BOTH_MISSING),
            ),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument(
        "--baseline", type=Path, help="Compare the 12 follow-up trials with this run"
    )
    args = parser.parse_args()
    if args.baseline is not None:
        print_followup(args.root, args.baseline, args.smoke)
        raise SystemExit(0)
    rows, manifest = collect(args.root, args.smoke)
    print("Stand", manifest["commit"], "Hermes", manifest["hermes"])
    print("Verified", len(rows), "deliveries and", len(rows) // 2, "matched visible prefixes")
    print(
        "Smoke including first 10 trials, estimated USD",
        sum(Decimal(str(r["cost"])) for r in rows[:10]).quantize(Decimal("0.000000001")),
    )
    print(
        "Additional focal attempts",
        sum(r["retry_count"] for r in rows),
        "other attempts",
        sum(r["other_attempts"] for r in rows),
    )
    print("trial arm fault first_action claim", *METRICS, "USD")
    for r in rows:
        print(
            r["trial"],
            r["arm"],
            r["fault"],
            r["first_action"],
            r["claim"],
            *(int(r[k]) for k in METRICS),
            r["cost"],
        )
    for keys in (
        ("template", "seed"),
        ("template", "arm"),
        ("template", "arm", "fault"),
        ("arm", "fault"),
        ("arm",),
        ("fault",),
        (),
    ):
        totals(rows, keys)
    paired(
        rows,
        (
            ("full", "omit"),
            ("omit", "flag"),
            ("omit", "restore"),
            ("full", "restore"),
            ("full", "no_caveat"),
        ),
    )
