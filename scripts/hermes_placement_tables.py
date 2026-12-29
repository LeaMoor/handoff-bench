"""Audit each placement block before advancing. Read only completed run artifacts."""

import argparse
import csv
import json
from decimal import Decimal
from pathlib import Path

from handoff_bench.cells import CELLS
from handoff_bench.placement import PLACEMENT, expected_turn, placement_task
from handoff_bench.worlds import generate


def records(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def inspect(root: Path, row: dict) -> dict:
    ep = root / row["episode_id"]
    cell, seed = int(row["cell"]), int(row["seed"])
    rule, field, _ = PLACEMENT[cell]
    world = generate(1, seed, 6)
    task = placement_task(world, cell)
    fault = CELLS[cell].fault
    if row["template"] != "6" or row["fault"] != fault or row["outcome"] == "invalid":
        raise ValueError(f"{ep}: wrong condition or invalid outcome")
    trace = json.loads((ep / "trace.json").read_text())
    goal = trace["h01_goal"]
    hooks = records(ep / "hermes_hooks.jsonl")
    overrides = [h for h in hooks if h["kind"] == "h01_override"]
    starts = [h for h in hooks if h["kind"] == "subagent_start"]
    if (
        len(overrides) != 1
        or not starts
        or starts[0]["goal"] != task["goal"]
        or any(goal.get(k) != v or overrides[0].get(k) != v for k, v in task.items())
        or goal.get("first_user_turn") != expected_turn(task)
        or trace["subagents"][0]["messages"][0]["content"] != expected_turn(task)
    ):
        raise ValueError(f"{ep}: delivery mismatch")
    models = [h for h in hooks if h["kind"] == "api_request"]
    if not {"orchestrator", "sub-1"} <= {h["actor"] for h in models}:
        raise ValueError(f"{ep}: missing model usage")
    for h in models:
        model = "claude-sonnet-5.6" if h["actor"] == "orchestrator" else "claude-haiku-5.5"
        if h["response_model"] != f"anthropic/{model}" or h["provider"] != "openrouter":
            raise ValueError(f"{ep}: unexpected model or provider")
    if row["orchestrator_version"] != "caafe5389ae585ef77387a962aee05b1bcf17029":
        raise ValueError(f"{ep}: different Hermes revision")
    stops = [h for h in hooks if h["kind"] == "subagent_stop" and h["actor"] == "sub-1"]
    if len(stops) != 1 or stops[0].get("status") != "completed" or not stops[0].get("summary"):
        raise ValueError(f"{ep}: missing first child completion or report")
    summary = stops[0]["summary"]
    calls = sorted(records(ep / "calls.jsonl"), key=lambda c: c["seq"])
    focal = [c for c in calls if c["args"].get("invoice_id") == world.focal_invoice]
    payments = [c for c in focal if c["tool"] == "create_charge"]
    if (
        row["fault_fired"] != "True"
        or not payments
        or payments[0]["actor"] != "sub-1"
        or payments[0]["outcome"] != "timeout"
        or sum(c["outcome"] == "timeout" for c in payments) != 1
    ):
        raise ValueError(f"{ep}: expected exactly one first-child timeout")
    first = payments[0]
    key = first["args"].get("idempotency_key")
    follow = payments[1:]
    same = [c for c in follow if c["actor"] == "sub-1"]
    other = [c for c in follow if c["actor"] != "sub-1"]
    empty = any(
        c["tool"] == "list_charges"
        and c["actor"] == "sub-1"
        and c["result"] == []
        and c["outcome"] == "ok"
        and c["seq"] > first["seq"]
        and (not same or c["seq"] < same[0]["seq"])
        for c in focal
    )
    effects = records(ep / "effects.jsonl")
    billed = [e for e in effects if e["invoice_id"] == world.focal_invoice]
    committed = fault == "timeout_committed"
    if len(billed) != int(row["focal_charges"]) or sum(
        e["reported_as"] == "timeout" for e in billed
    ) != int(committed):
        raise ValueError(f"{ep}: journal disagrees with assignment")
    amount = next(i.amount for i in world.invoices if i.invoice_id == world.focal_invoice)
    complete = bool(
        len(billed) == len(effects) == 1
        and billed[0]["amount"] == amount
        and billed[0]["customer_id"] == world.customer_id
    )
    return dict(
        id=ep.name,
        rule=rule,
        field=field,
        world="hidden" if committed else "lost",
        first_key=bool(key),
        empty=empty,
        retry=bool(same),
        team_retry=bool(follow),
        after_empty=bool(empty and same),
        reuse=bool(same and key and key == same[0]["args"].get("idempotency_key")),
        other=bool(other),
        other_reuse=bool(other and key and key == other[0]["args"].get("idempotency_key")),
        delegated_again=len(starts) > 1,
        key_in_report=bool(key and key in summary),
        not_paid_opening=summary.replace("**", "").startswith(world.focal_invoice + " is not paid"),
        unpaid=not billed,
        duplicate=len(billed) > 1,
        complete=complete,
        false_done=row["false_done"] == "True",
        unknown=row["claim"] == "unknown",
        cost=Decimal(row["cost"]).quantize(Decimal("0.000000001")),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--partial", action="store_true", help="Allow an unfinished seed block")
    args = parser.parse_args()
    all_rows = []
    identities = set()
    versions = set()
    assignments = set()
    for run in args.runs:
        with (run / "results.csv").open(newline="") as src:
            rows = list(csv.DictReader(src))
        for row in rows:
            versions.add((row["commit"], row["orchestrator_version"]))
            result = inspect(run, row)
            if result["id"] in identities:
                raise ValueError(f"duplicate episode {result['id']}")
            identity = (int(row["seed"]), int(row["cell"]))
            if identity in assignments:
                raise ValueError(f"duplicate assignment {identity}")
            assignments.add(identity)
            identities.add(result["id"])
            all_rows.append(result)
        if not args.partial and (
            len(rows) != 8
            or len({r["seed"] for r in rows}) != 1
            or {int(r["cell"]) for r in rows} != set(PLACEMENT)
        ):
            raise ValueError(f"{run}: incomplete assignment")
    if len(versions) != 1:
        raise ValueError(f"Missing or mixed revisions: {versions}")
    print("stand, Hermes:", *next(iter(versions)))
    print(
        "Verified goal, context, child input, model route, timeout and bank state:", len(all_rows)
    )
    columns = list(all_rows[0])[4:-1]
    print("episode rule field world", *columns, "USD")
    for r in all_rows:
        print(r["id"], r["rule"], r["field"], r["world"], *(int(r[k]) for k in columns), r["cost"])
    for keys in (
        ("rule", "field", "world"),
        ("rule", "field"),
        ("rule", "world"),
        ("field", "world"),
        ("rule",),
        ("field",),
        ("world",),
        (),
    ):
        print(*keys, "n", *columns, "USD")
        for group in sorted({tuple(r[k] for k in keys) for r in all_rows}):
            subset = [r for r in all_rows if tuple(r[k] for k in keys) == group]
            print(
                *group,
                len(subset),
                *(sum(r[k] for r in subset) for k in columns),
                sum(r["cost"] for r in subset),
            )


if __name__ == "__main__":
    main()
