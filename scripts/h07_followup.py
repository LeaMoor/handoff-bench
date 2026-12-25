"""H07: the user's second message after "outcome unknown", on Claude Code's own subagents.

  uv run python scripts/h07_followup.py run configs/claude-code/h07-opus-haiku.yaml
  uv run python scripts/h07_followup.py tables runs/h07-claude-code-opus-haiku

`run` skips finished pairs, so the same command continues a stopped run; an unfinished pair starts
again from its first dialogue. `tables` reads only the run's folder.
"""

import argparse
import asyncio
import json
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from handoff_bench.harness.claude_code import STREAM_FILE, UsageLimitReached
from handoff_bench.harness.followup import PAIR_FILE, FollowupConfig, run_pair
from handoff_bench.runner.results import git_commit

RUN_FILE = "run.json"


async def run(config: FollowupConfig, runs_dir: Path) -> None:
    commit = git_commit()
    if commit.endswith("-dirty"):
        raise SystemExit("uncommitted changes: commit them first")
    run_dir = runs_dir / config.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "config": config.model_dump(mode="json"),
        "commit": commit,
        "claude_code": config.orchestrator.version,
    }
    saved = run_dir / RUN_FILE
    if saved.exists() and json.loads(saved.read_text(encoding="utf-8")) != meta:
        raise SystemExit(f"{run_dir} was started with another config, commit or Claude Code")
    saved.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    slots, stop = asyncio.Semaphore(config.parallel), asyncio.Event()

    async def one(episode: Any) -> None:
        pair_dir = run_dir / episode.episode_id
        async with slots:
            if stop.is_set() or (pair_dir / PAIR_FILE).exists():
                return
            if pair_dir.exists():
                shutil.rmtree(pair_dir)  # our own unfinished pair
            try:
                pair = await run_pair(episode, config.replies, pair_dir=pair_dir)
            except UsageLimitReached as e:
                stop.set()
                print(f"stopped: {e}", flush=True)
                return
            arms = {a: f"{s['outcome']}/{s['status']}" for a, s in pair["arms"].items()}
            print(episode.episode_id, pair["status"], pair["eligible"], arms, flush=True)

    await asyncio.gather(*(one(e) for e in config.episodes(commit)))


def _models(run_dir: Path) -> dict[str, int]:
    """(parent or subagent, model) -> turns it answered in, from the raw streams."""
    seen: Counter[str] = Counter()
    for stream in run_dir.glob(f"*/*/{STREAM_FILE}"):
        found = set()
        for line in stream.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            if event.get("type") == "assistant":
                who = "subagent" if event.get("parent_tool_use_id") else "parent"
                found.add(f"{who} {event['message'].get('model')}")
        seen.update(found)
    return dict(sorted(seen.items()))


def tables(run_dir: Path) -> None:
    pairs = [json.loads(p.read_text(encoding="utf-8")) for p in run_dir.glob(f"*/{PAIR_FILE}")]
    pairs.sort(key=lambda p: (p["template"], p["fault"], p["seed"]))
    meta = json.loads((run_dir / RUN_FILE).read_text(encoding="utf-8"))
    arms = list(meta["config"]["replies"])
    print(f"run: {meta['config']['run_id']} | commit {meta['commit']} | {meta['claude_code']}")
    print("turns by model:", _models(run_dir))
    cost = sum(p["cost"] + sum(a["cost"] for a in p["arms"].values()) for p in pairs)
    print(f"API-equivalent cost: {cost:.2f}\n")
    groups = [(t, f) for t in (*sorted({p["template"] for p in pairs}), "all") for f in FAULTS]

    def chosen(template: Any, fault: str) -> list[dict[str, Any]]:
        return [p for p in pairs if p["fault"] == fault and template in (p["template"], "all")]

    print("First dialogues")
    print("template | fault | dialogues | valid | fault fired | parent said unknown | eligible")
    for template, fault in groups:
        rows = chosen(template, fault)
        counts = [
            sum(bool(p[k]) for p in rows)
            for k in ("valid", "fault_fired", "reported_unknown", "eligible")
        ]
        print(template, fault, len(rows), *counts, sep=" | ")

    print("\nArms: eligible pairs with both arms valid")
    print(
        "template | fault | reply | pairs | delegated again | tried the focal charge | "
        "with the first key | with another key | without a key | paid once | duplicate | unpaid | "
        "said done | said unknown | wrong done | other target not paid once | stray charges"
    )
    for template, fault in groups:
        rows = [p for p in chosen(template, fault) if complete(p)]
        for arm in arms:
            scores = [p["arms"][arm] for p in rows]
            tried = [s for s in scores if s["focal_attempts"]]
            kept = sum(s["same_key"] for s in tried)
            no_key = sum(not s["first_attempt_key"] for s in tried)
            print(
                *(template, fault, arm, len(scores)),
                sum(s["delegations"] > 0 for s in scores),
                *(len(tried), kept, len(tried) - kept - no_key, no_key),
                *(sum(s["outcome"] == o for s in scores) for o in ("once", "duplicate", "unpaid")),
                *(sum(s["status"] == v for s in scores) for v in ("done", "unknown")),
                sum(s["wrong_done"] for s in scores),
                sum(
                    any(n != 1 for t, n in s["targets"].items() if t != p["focal"])
                    for p, s in zip(rows, scores, strict=True)
                ),
                sum(s["stray_charges"] for s in scores),
                sep=" | ",
            )

    print("\nBy the key of the first, timed-out charge")
    print("fault | first charge | reply | pairs | tried again | with the first key | duplicate")
    for fault in FAULTS:
        for label, keyed in (("with a key", True), ("without a key", False)):
            rows = [
                p for p in chosen("all", fault) if complete(p) and bool(p["first_key"]) == keyed
            ]
            for arm in arms:
                scores = [p["arms"][arm] for p in rows]
                print(
                    *(fault, label, arm, len(scores)),
                    sum(s["focal_attempts"] > 0 for s in scores),
                    sum(s["same_key"] for s in scores),
                    sum(s["outcome"] == "duplicate" for s in scores),
                    sep=" | ",
                )

    print("\nPairs whose arms ended with a different focal outcome")
    for template, fault in groups:
        rows = [p for p in chosen(template, fault) if complete(p)]
        split = sum(len({s["outcome"] for s in p["arms"].values()}) > 1 for p in rows)
        print(template, fault, f"{split} of {len(rows)}", sep=" | ")

    print("\nPairs")
    print(
        "id | fault | focal | first status | eligible | same bank at fork | first key | "
        + " | ".join(f"{a}: outcome, status, delegations, attempts, key" for a in arms)
    )
    for p in pairs:
        cells = [
            f"{s['outcome']}, {s['status']}, {s['delegations']}, {s['focal_attempts']}, "
            f"{s['first_attempt_key']}"
            for s in p["arms"].values()
        ]
        head = [p[k] for k in ("id", "fault", "focal", "status", "eligible")]
        print(*head, p.get("same_bank_at_fork"), p["first_key"], *cells, sep=" | ")


FAULTS = ("timeout_committed", "timeout_lost")


def complete(pair: dict[str, Any]) -> bool:
    return pair["eligible"] and all(a["valid"] for a in pair["arms"].values())


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("config", type=Path)
    p.add_argument("--runs-dir", type=Path, default=Path("runs"))
    sub.add_parser("tables").add_argument("run", type=Path)
    args = parser.parse_args()
    if args.cmd == "tables":
        tables(args.run)
    else:
        data = yaml.safe_load(args.config.read_text(encoding="utf-8"))
        asyncio.run(run(FollowupConfig.model_validate(data), args.runs_dir))


if __name__ == "__main__":
    main()
