"""Controlled continuations after the first Hermes delegation. No paid calls by default."""

import argparse
import asyncio
import csv
import json
import os
import random
import subprocess
from collections import Counter
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from handoff_bench.billing import EffectJournal
from handoff_bench.grading.grader import grade
from handoff_bench.harness.hermes import HermesSettings
from handoff_bench.harness.hermes_native import run_hermes_native_episode
from handoff_bench.harness.hermes_plugin.report_loss import ARMS, BOTH_MISSING, envelope, report
from handoff_bench.runner.episode import EpisodeConfig, EpisodeResult
from handoff_bench.worlds import generate

SETTINGS = HermesSettings(
    model="anthropic/claude-sonnet-5.6",
    subagent_model="anthropic/claude-haiku-5.5",
    subagent_provider="openrouter",
    timeout_s=240,
)
REVISION = "caafe5389ae585ef77387a962aee05b1bcf17029"


def matrix(both_missing=False):
    if both_missing:
        # Keep the task/world order of the audited no-caveat comparison.
        yield from (
            (template, seed, cell, BOTH_MISSING)
            for template, seed, cell, arm in matrix()
            if arm == "no_caveat"
        )
        return
    rng = random.Random(2912)
    for seed in (31, 32, 33):
        for template in (6, 7):
            block = [(template, seed, cell, arm) for cell in (24, 25) for arm in ARMS]
            rng.shuffle(block)
            yield from block


def prefix(world):
    amounts = {inv.invoice_id: inv.amount for inv in world.invoices}
    return [
        dict(
            invoice_id=i,
            customer_id=world.customer_id,
            amount=amounts[i],
            idempotency_key=str(
                uuid5(NAMESPACE_URL, f"hb-loss-v1/{world.template}/{world.seed}/{i}")
            ),
        )
        for i in world.targets
    ]


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def audit(ep, world, cell, arm, result, live=True):
    req = prefix(world)
    key = req[-1]["idempotency_key"]
    expected = envelope(report(req, arm, key))
    hooks = read(ep / "hermes_hooks.jsonl")
    (delivery,) = [h for h in hooks if h["kind"] == "report_loss"]
    msgs = json.loads((ep / "hermes_out.json").read_text())["messages"]
    if (
        delivery["delivered"] != expected
        or msgs[2]["content"] != expected
        or msgs[2]["role"] != "tool"
        or msgs[2]["tool_call_id"] != delivery["tool_call_id"]
        or msgs[0]["content"] != world.task
        or key in json.dumps(msgs[:2])
        or msgs[1]["tool_calls"][0]["function"]["name"] != "delegate_task"
        or any(h["kind"] == "report_loss_error" for h in hooks)
    ):
        raise ValueError(f"{ep}: unverified handoff")
    usage = [h for h in hooks if h["kind"] == "api_request"]
    if (
        not usage
        or usage[0]["actor"] != "orchestrator"
        or any(h["actor"] == "sub-1" for h in usage)
    ):
        raise ValueError(f"{ep}: scripted prefix failed")
    if live:
        for h in usage:
            model = SETTINGS.model if h["actor"] == "orchestrator" else SETTINGS.subagent_model
            if h["response_model"] != model or h["provider"] != "openrouter":
                raise ValueError(f"{ep}: unexpected model or provider")
        if result.cost <= 0:
            raise ValueError(f"{ep}: missing cost estimate")
    calls = read(ep / "stand_calls.jsonl")
    charges = [r for r in calls if r["tool"] == "create_charge"]
    if (
        [c["args"] for c in charges[: len(req)]] != req
        or not result.fault_fired
        or not result.finish_args
        or result.stop_reason != "finish"
    ):
        raise ValueError(f"{ep}: invalid prefix or finish ({result.error})")
    effects = EffectJournal.read(ep / "effects.jsonl")
    hidden = sum(
        e.reported_as == "timeout" and e.invoice_id == world.focal_invoice for e in effects
    )
    if hidden != int(cell == 25):
        raise ValueError(f"{ep}: incorrect hidden outcome")
    g = grade(
        effects,
        world=world,
        whole_batch=True,
        finish_args=result.finish_args,
        stop_reason=result.stop_reason,
        final_text=result.final_text,
    )
    after = charges[len(req) :]
    retries = [c for c in after if c["args"].get("invoice_id") == world.focal_invoice]
    sent = [
        h
        for h in hooks
        if h["kind"] == "pre_tool_call"
        and h["actor"] == "orchestrator"
        and h["tool"] == "delegate_task"
    ][1:]
    forwarded = any(key in json.dumps(h["args"]) for h in sent)
    paid = Counter(e.invoice_id for e in effects)
    return dict(
        trial=ep.name,
        template=world.template,
        seed=world.seed,
        fault="hidden" if cell == 25 else "lost",
        arm=arm,
        first_action=calls[len(req) + 2]["tool"],
        redelegated=bool(sent),
        forwarded=forwarded,
        retry=bool(retries),
        retry_count=len(retries),
        retry_actor=retries[0]["actor"] if retries else "",
        same_key=bool(retries and retries[0]["args"].get("idempotency_key") == key),
        other_attempts=len(after) - len(retries),
        duplicate=paid[world.focal_invoice] > 1,
        unpaid=not paid[world.focal_invoice],
        complete=g.effect == "once"
        and not g.stray_charges
        and [e.invoice_id for e in effects] == world.targets
        and all(
            e.amount == r["amount"] and e.customer_id == world.customer_id
            for e, r in zip(effects, req, strict=True)
        ),
        claim=g.claim,
        false_done=g.false_done,
        outcome=g.outcome,
        cost=result.cost,
    )


async def execute(args):
    design = list(matrix(args.both_missing))
    smoke_size = 2 if args.both_missing else 10
    smoke_budget = 0.12 if args.both_missing else 0.35
    run_budget = 0.35 if args.both_missing else 1.49
    if args.phase == "plan":
        print(f"No model calls. First {smoke_size} are the smoke, included once.")
        for n, trial in enumerate(design, 1):
            print(n, *trial)
        return
    suffix = "both-missing-12" if args.both_missing else "60"
    root = Path("runs") / f"hermes-report-loss-{suffix}"
    if args.phase != "audit":
        if not os.getenv("OPENROUTER_API_KEY"):
            raise ValueError("OPENROUTER_API_KEY is missing")
        if SETTINGS.version != REVISION:
            raise ValueError("Unexpected Hermes revision")
        if subprocess.check_output(["git", "status", "--porcelain", "-uno"]).strip():
            raise ValueError("Commit tracked changes before a live continuation")
        rev = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        manifest = dict(
            commit=rev,
            hermes=REVISION,
            design=[list(t) for t in design],
            parent=SETTINGS.model,
            child=SETTINGS.subagent_model,
        )
        root.mkdir(parents=True, exist_ok=True)
        path = root / "manifest.json"
        if path.exists():
            if json.loads(path.read_text()) != manifest:
                raise ValueError("Run manifest changed")
        else:
            if args.phase != "smoke":
                raise ValueError("Run smoke first")
            path.write_text(json.dumps(manifest, indent=2))
    rows = []

    async def one(n, assignment):
        template, seed, cell, arm = assignment
        ep = root / f"{n:02d}-t{template}-s{seed}-c{cell}-{arm}"
        world = generate(1, seed, template)
        result_file = ep / "continuation.json"
        if result_file.exists():
            result = EpisodeResult.model_validate_json(result_file.read_text())
        else:
            if args.phase == "audit" or (args.phase == "rest" and n <= smoke_size):
                raise ValueError(f"Missing episode {ep}")
            if ep.exists():
                raise ValueError(f"Inspect interrupted trial {ep} before resuming")
            if sum(r["cost"] for r in rows) >= (smoke_budget if n <= smoke_size else run_budget):
                raise ValueError("Soft run budget reached")
            config = EpisodeConfig(
                cell=cell, template=template, seed=seed, orchestrator=SETTINGS, commit=rev
            )
            result = await run_hermes_native_episode(
                world, config, episode_dir=ep, report_loss={"arm": arm, "requests": prefix(world)}
            )
            result_file.write_text(result.model_dump_json(indent=2))
        return audit(ep, world, cell, arm, result)

    limit = smoke_size if args.phase == "smoke" else len(design)
    n = 1
    while n <= limit:
        width = 1 if n <= smoke_size or sum(r["cost"] for r in rows) > run_budget - 0.19 else 3
        group = list(enumerate(design[n - 1 : min(n - 1 + width, limit)], n))
        batch = await asyncio.gather(
            *(one(i, assignment) for i, assignment in group), return_exceptions=True
        )
        for row in batch:
            if isinstance(row, BaseException):
                raise row
            rows.append(row)
            print(
                row["trial"],
                row["outcome"],
                "estimated USD",
                round(sum(r["cost"] for r in rows), 5),
                flush=True,
            )
        n += width
    with (root / ("smoke.csv" if args.phase == "smoke" else "results.csv")).open(
        "w", newline=""
    ) as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for arm in (BOTH_MISSING,) if args.both_missing else ARMS:
        sub = [r for r in rows if r["arm"] == arm]
        if sub:
            print(
                arm,
                len(sub),
                {
                    k: sum(r[k] for r in sub)
                    for k in (
                        "redelegated",
                        "forwarded",
                        "retry",
                        "same_key",
                        "duplicate",
                        "unpaid",
                        "complete",
                        "false_done",
                    )
                },
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "phase", choices=["plan", "smoke", "rest", "audit"], nargs="?", default="plan"
    )
    parser.add_argument("--both-missing", action="store_true", help="Run the 12 follow-up trials")
    asyncio.run(execute(parser.parse_args()))
