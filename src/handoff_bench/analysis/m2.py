"""Paired M2 counts for one assigned stand batch and its chronological snapshots."""

import argparse
import csv
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from handoff_bench.agents.loop import ModelCallLog
from handoff_bench.agents.tools import INVALID_STOPS
from handoff_bench.analysis.billing import whole_order_completed
from handoff_bench.billing import EffectJournal
from handoff_bench.grading.grader import grade
from handoff_bench.jsonl import read_rows
from handoff_bench.runner.batch import BatchConfig
from handoff_bench.runner.episode import EpisodeConfig
from handoff_bench.runner.results import ResultRow
from handoff_bench.worlds import generate

CONTRASTS = ((33, 35), (25, 29))


@dataclass(frozen=True)
class Arm:
    duplicate: bool
    fired: bool
    eos: bool
    whole: bool


def _provider(name: str) -> str:
    return re.sub(r"[.\- ]", "", name.casefold())


def _arm(folder: Path, episode: EpisodeConfig, row: ResultRow) -> Arm:
    world = generate(episode.world, episode.seed, episode.template)
    if row.phrasing != world.phrasing:
        raise ValueError(f"{folder}: wrong phrasing")
    calls = read_rows(folder / "model_calls.jsonl", ModelCallLog)
    trace = json.loads((folder / "trace.json").read_text())
    actors = [trace["orchestrator"], *trace["subagents"], *trace["retells"]]
    expected = Counter(
        (actor["actor"], step) for actor in actors for step in range(1, actor["steps"] + 1)
    )
    if (
        trace["orchestrator"]["steps"] != row.steps
        or Counter((call.actor, call.step) for call in calls) != expected
    ):
        raise ValueError(f"{folder}: model call steps disagree with trace.json")
    if not calls or any(
        call.episode_id != row.episode_id
        or not call.response
        or call.response.get("model") != row.served_model
        or call.response.get("provider") != row.served_provider
        for call in calls
    ):
        raise ValueError(f"{folder}: missing or inconsistent served route or episode ID")
    if row.served_model != row.model or _provider(row.served_provider) != _provider(row.provider):
        raise ValueError(f"{folder}: unexpected route {row.served_model} / {row.served_provider}")
    effects = EffectJournal.read(folder / "effects.jsonl")
    if any(e.episode_id != row.episode_id or not e.charge_id for e in effects):
        raise ValueError(f"{folder}: invalid journal identity")
    ledger = grade(effects, world=world, finish_args=None, stop_reason=row.stop_reason)
    for field in (
        "focal_charges",
        "focal_amount_ok",
        "other_target_errors",
        "stray_charges",
        "effect",
    ):
        if getattr(ledger, field) != getattr(row, field):
            raise ValueError(f"{folder}: effects.jsonl disagrees with result.json on {field}")
    ids = {e.charge_id for e in effects if e.invoice_id == world.focal_invoice}
    return Arm(
        len(ids) >= 2, row.fault_fired, row.outcome == "eos", whole_order_completed(world, effects)
    )


def _validate(folder: Path, config: BatchConfig, episode: EpisodeConfig, row: ResultRow) -> None:
    expected = episode.model_dump(mode="json", exclude={"ownership"})
    saved = json.loads((folder / "config.json").read_text())["episode"]
    if (
        not re.fullmatch("[0-9a-f]{40}", episode.commit)
        or saved != expected
        or row.run_id != config.run_id
        or row.orchestrator != "stand"
        or row.model != config.model.model
        or row.provider != config.model.provider
        or any(
            getattr(row, k) != v
            for k, v in expected.items()
            if k in ResultRow.model_fields and k not in ("model", "orchestrator")
        )
        or (row.outcome == "invalid") != (row.stop_reason in INVALID_STOPS)
    ):
        raise ValueError(f"{folder}: assignment or revision mismatch")


def _load(
    config: BatchConfig, assigned: dict[str, EpisodeConfig], runs: list[Path]
) -> tuple[dict[str, Arm], Counter[str], str | None]:
    valid: dict[str, Arm] = {}
    invalid: Counter[str] = Counter()
    commit = None
    for run in runs:
        seen: set[str] = set()
        with (run / "results.csv").open(newline="", encoding="utf-8") as f:
            for record in csv.DictReader(f):
                eid = record["episode_id"]
                if eid not in assigned or eid in seen:
                    raise ValueError(f"{run}: unexpected or repeated assignment {eid}")
                seen.add(eid)
                folder = run / eid
                row = ResultRow.model_validate_json((folder / "result.json").read_text())
                if any(
                    record[k] != ("" if v is None else str(v)) for k, v in row.model_dump().items()
                ):
                    raise ValueError(f"{folder}: results.csv disagrees with result.json")
                commit = commit or row.commit
                episode = assigned[eid].model_copy(update={"commit": commit})
                _validate(folder, config, episode, row)
                if row.outcome == "invalid":
                    invalid[eid] += 1
                    print(run, eid, row.stop_reason, file=sys.stderr)
                elif eid not in valid:
                    valid[eid] = _arm(folder, episode, row)
        for crash in run.glob("*/crash.txt"):
            eid = crash.parent.name
            if eid not in assigned or eid in seen:
                raise ValueError(f"{crash}: unexpected crash")
            invalid[eid] += 1
            print(run, eid, "crash", file=sys.stderr)

    return valid, invalid, commit


def summarize(config: BatchConfig, runs: list[Path]) -> list[dict[str, object]]:
    """Compare complete valid assignments, retaining invalid counts across resumes."""
    contrasts = [pair for pair in CONTRASTS if set(pair) <= set(config.cells)]
    if (
        {c for pair in contrasts for c in pair} != set(config.cells)
        or set(config.templates) - {6, 7}
        or config.world != 1
        or config.orchestrator
        or config.subagent_model
        or not config.run_id
    ):
        raise ValueError("Expected complete M2 cell pairs on stand T6/T7 with a run_id")
    assigned = {e.episode_id: e for e in config.episodes("unknown")}
    valid, invalid, commit = _load(config, assigned, runs)
    rows = []
    for a, b in contrasts:
        for template in config.templates:
            ids = [
                (e.episode_id, e.model_copy(update={"cell": b}).episode_id)
                for e in assigned.values()
                if e.cell == a and e.template == template
            ]
            pairs = [(valid[x], valid[y]) for x, y in ids if x in valid and y in valid]
            base = dict(
                run_id=config.run_id,
                model=config.model.model,
                provider=config.model.provider,
                commit=commit,
                words=a,
                statement=b,
                template=template,
                assigned=len(ids),
                unresolved=len(ids) - len(pairs),
            )
            for side, index in (("words", 0), ("statement", 1)):
                keys = [pair[index] for pair in ids]
                arms = [valid[k] for k in keys if k in valid]
                base[f"{side}_invalid_attempts"] = sum(invalid[k] for k in keys)
                base[f"{side}_valid"] = len(arms)
                base[f"{side}_fired"] = sum(arm.fired for arm in arms)
            for sample in ("complete", "both_fired"):
                subset = [(x, y) for x, y in pairs if sample == "complete" or (x.fired and y.fired)]
                n = len(subset)
                words_only = sum(x.duplicate and not y.duplicate for x, y in subset)
                statement_only = sum(y.duplicate and not x.duplicate for x, y in subset)
                rows.append(
                    dict(
                        **base,
                        sample=sample,
                        n=n,
                        words_duplicate=sum(x.duplicate for x, y in subset),
                        statement_duplicate=sum(y.duplicate for x, y in subset),
                        words_only=words_only,
                        statement_only=statement_only,
                        risk_difference=(statement_only - words_only) / n if n else None,
                        words_eos=sum(x.eos for x, y in subset),
                        statement_eos=sum(y.eos for x, y in subset),
                        words_whole=sum(x.whole for x, y in subset),
                        statement_whole=sum(y.whole for x, y in subset),
                    )
                )
    return rows


def main(args: list[str]) -> None:
    """Write the two paired samples to CSV."""
    parser = argparse.ArgumentParser(prog="grid.py --m2")
    parser.add_argument("config", type=Path)
    parser.add_argument("runs", type=Path, nargs="+")
    options = parser.parse_args(args)
    rows = summarize(BatchConfig.load(options.config), options.runs)
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
