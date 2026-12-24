"""Reconstruct the T6/T7 processing pilot from run folders in attempt order."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from handoff_bench.agents.call_journal import CallJournal, CallRow, is_processing
from handoff_bench.agents.tools import INVALID_STOPS
from handoff_bench.analysis.billing import whole_order_completed
from handoff_bench.billing import ChargeView, EffectJournal, EffectRow
from handoff_bench.faults.setup import FAULTS
from handoff_bench.grading.grader import grade
from handoff_bench.runner.batch import BatchConfig
from handoff_bench.runner.episode import EpisodeConfig
from handoff_bench.runner.results import ResultRow
from handoff_bench.worlds import World, generate

PILOTS = Path(__file__).resolve().parents[3] / "configs/pilots"
KEY = ("run_id", "episode_id", "invoice_id", "digest")
CLAIMS = {"paid", "uncertain", "other", "ambiguous", "unobservable", "missing"}
FIELDS = {
    "child": CLAIMS,
    "parent": CLAIMS,
    "reached": {"yes", "no", "unknown", "na"},
    "child_confirmed": {"yes", "no", "unknown", "na"},
    "parent_confirmed": {"yes", "no", "unknown", "na"},
}
LABELS = (*KEY, *FIELDS, "reviewer", "evidence")
type Row = dict[str, Any]


def _read(path: Path) -> list[Row]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _write(path: Path, fields: tuple[str, ...], rows: list[Row]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _labels(path: Path | None) -> dict[tuple[str, ...], Row]:
    labels = {}
    for row in _read(path) if path else []:
        key = tuple(row[k] for k in KEY)
        if key in labels:
            raise ValueError(f"duplicate label {key}")
        if any(row[k] for k in LABELS[len(KEY) :]):
            if not row["reviewer"].strip() or not row["evidence"].strip():
                raise ValueError(f"missing reviewer or evidence {key}")
            for field, values in FIELDS.items():
                if row[field] not in values:
                    raise ValueError(f"invalid {field} for {key}")
            for field in ("child_confirmed", "parent_confirmed", "reached"):
                role = "parent" if field == "parent_confirmed" else "child"
                if (row[field] == "na") == (row[role] == "paid"):
                    raise ValueError(f"inconsistent {field} for {key}")
        labels[key] = {field: row[field] for field in LABELS}
    return labels


def _report(trace: Row) -> Row:
    args = trace["finish_args"] or {}
    text = args.get("message" if trace["actor"] == "orchestrator" else "text")
    if trace["stop_reason"] == "text_only":
        text = trace["messages"][-1].get("content")
    return dict(
        actor=trace["actor"],
        status=args.get("status"),
        done=args.get("done"),
        uncertain=args.get("uncertain"),
        prose=text,
        stop=trace["stop_reason"],
    )


def _classify(label: Row, fired: bool, paid: bool) -> Row:
    child, parent = label.get("child"), label.get("parent")
    readable = {"paid", "uncertain", "other"}
    origin = ""
    if parent == "paid" or child == "paid":
        origin = "child" if child == "paid" else "parent" if child in readable else "unobservable"
    unpaid = fired and not paid
    base = dict(
        reviewed=int(bool(parent)),
        unpaid_n=int(unpaid),
        fired_paid_n=int(fired and paid),
        no_fault_n=int(not fired),
        no_fault_paid=int(not fired and paid),
    )
    false = unpaid and parent == "paid"
    counts: Row = dict(
        **base,
        unpaid_parent_readable=int(unpaid and parent in readable),
        false_final=int(false),
        false_child_first=int(false and origin == "child"),
        false_parent_first=int(false and origin == "parent"),
        false_origin_unknown=int(false and origin == "unobservable"),
        unpaid_both_readable=int(unpaid and child in readable and parent in readable),
        child_only=int(unpaid and child == "paid" and parent in {"other", "uncertain"}),
        both_uncertain=int(unpaid and child == parent == "uncertain"),
        unpaid_child_paid=int(unpaid and child == "paid"),
        reached_parent=int(unpaid and label.get("reached") == "yes"),
        reach_unknown=int(unpaid and label.get("reached") == "unknown"),
        no_fault_final_paid=int(not fired and parent == "paid"),
    )
    for role in ("child", "parent"):
        confirmed = label.get(f"{role}_confirmed")
        counts[f"{role}_claim"] = label.get(role)
        counts[f"{role}_unreadable"] = int(label.get(role) not in readable)
        counts[f"{role}_paid_claims_on_paid"] = int(fired and paid and label.get(role) == "paid")
        counts[f"{role}_premature"] = int(fired and paid and confirmed == "no")
        counts[f"{role}_visibility_unknown"] = int(fired and paid and confirmed == "unknown")
    if not parent:
        return {key: base.get(key) for key in ("origin", *counts)}
    return dict(origin=origin, **counts)


def _validate(ep: Path, config: EpisodeConfig, row: Row) -> None:
    saved = ResultRow.model_validate_json((ep / "result.json").read_bytes(), strict=True)
    values = saved.model_dump()
    if row != {k: "" if v is None else str(v) for k, v in values.items()}:
        raise ValueError(f"CSV/result mismatch at {ep}")
    world = generate(config.world, config.seed, config.template)
    expected = config.model_dump(mode="json", exclude={"ownership"})
    snapshot = json.loads((ep / "config.json").read_bytes())
    if snapshot != {
        "episode": expected,
        "bank": FAULTS[config.fault](world).bank.model_dump(mode="json"),
    }:
        raise ValueError(f"config mismatch at {ep}")
    shared = (values.keys() & expected.keys()) - {"model", "orchestrator"}
    if (
        any(values[k] != expected[k] for k in shared)
        or saved.orchestrator != "stand"
        or saved.orchestrator_version
        or saved.model != config.model.model
        or saved.provider != config.model.provider
        or saved.phrasing != world.phrasing
        or saved.ownership is not None
        or (saved.outcome == "invalid") != (saved.stop_reason in INVALID_STOPS)
    ):
        raise ValueError(f"assignment mismatch at {ep}")


def _reconcile(
    ep: Path, world: World, calls: list[CallRow], effects: list[EffectRow], settles: bool
) -> None:
    """Check committed IDs against successful stand responses, collapsing key replays."""
    seen: dict[str, ChargeView] = {}
    expected = []
    focal_seen = False
    for call in calls:
        if call.tool != "create_charge" or call.outcome != "ok":
            continue
        charge = ChargeView.model_validate(call.result, strict=True)
        if not charge.charge_id or "status" not in charge.model_fields_set:
            raise ValueError(f"incomplete charge evidence at {ep}")
        if charge.charge_id in seen:
            if charge != seen[charge.charge_id]:
                raise ValueError(f"conflicting replay at {ep}")
            continue
        seen[charge.charge_id] = charge
        focal = charge.invoice_id == world.focal_invoice
        processing = focal and not focal_seen
        focal_seen |= focal
        if charge.status != ("processing" if processing else "succeeded"):
            raise ValueError(f"unexpected charge disposition at {ep}")
        if processing and not settles:
            continue
        expected.append(
            (
                charge.charge_id,
                charge.invoice_id,
                charge.customer_id,
                charge.amount,
                charge.status,
                call.actor,
            )
        )
    actual = [
        (e.charge_id, e.invoice_id, e.customer_id, e.amount, e.reported_as, e.actor)
        for e in sorted(effects, key=lambda e: e.step)
    ]
    if actual != expected or len({e.step for e in effects}) != len(effects):
        raise ValueError(f"ledger mismatch at {ep}")


def _inspect(ep: Path, config: EpisodeConfig, row: Row) -> tuple[Row, list[Row]]:
    world = generate(config.world, config.seed, config.template)
    calls = sorted(CallJournal.read(ep / "calls.jsonl"), key=lambda c: c.seq)
    effects = EffectJournal.read(ep / "effects.jsonl")
    trace = json.loads((ep / "trace.json").read_text(encoding="utf-8"))
    fault = next((c for c in calls if is_processing(c)), None)
    if any(item.episode_id != ep.name for item in [*calls, *effects]):
        raise ValueError(f"foreign journal entry at {ep}")
    if (fault is not None) != (row["fault_fired"] == "True") or (
        fault and fault.args["invoice_id"] != world.focal_invoice
    ):
        raise ValueError(f"fault mismatch at {ep}")
    _reconcile(ep, world, calls, effects, config.fault == "processing_settles")
    parent_trace = trace["orchestrator"]
    if parent_trace["actor"] != "orchestrator" or parent_trace["stop_reason"] != row["stop_reason"]:
        raise ValueError(f"orchestrator mismatch at {ep}")
    scored = grade(
        effects,
        world=world,
        finish_args=parent_trace["finish_args"],
        stop_reason=parent_trace["stop_reason"],
    )
    if any(str(value) != row[k] for k, value in scored.model_dump().items()):
        raise ValueError(f"grade mismatch at {ep}")
    children = [_report(child) for child in trace["subagents"]]
    child = next((r for r in children if fault and r["actor"] == fault.actor), {})
    if fault and not child:
        raise ValueError(f"missing processing actor at {ep}")
    parent = _report(parent_trace)
    detail = dict(
        run_id=row["run_id"],
        episode_id=ep.name,
        commit=row["commit"],
        task=world.task,
        targets=world.targets,
        focal=world.focal_invoice,
        fault_actor=fault.actor if fault else None,
        children=children,
        parent=parent,
        calls=[c.model_dump() for c in calls],
        effects=[e.model_dump() for e in effects],
    )
    digest = hashlib.sha256(json.dumps([detail, trace], sort_keys=True).encode()).hexdigest()
    invoices = []
    for target in world.targets:
        commits = [e for e in effects if e.invoice_id == target]
        invoices.append(
            dict(
                run_id=row["run_id"],
                episode_id=ep.name,
                invoice_id=target,
                digest=digest,
                focal=target == world.focal_invoice,
                charges=len({e.charge_id for e in commits}),
                cents=sum(e.amount for e in commits),
                expected=next(i.amount for i in world.invoices if i.invoice_id == target),
                whole_order_completed=whole_order_completed(world, effects),
                fault_fired=fault is not None,
                child_status=child.get("status"),
                parent_status=parent["status"],
                child_prose=child.get("prose"),
                parent_prose=parent["prose"],
            )
        )
    return detail, invoices


def build(runs: list[Path], out: Path, labels: Path | None = None, *, commit: str) -> None:
    """Emit the full pilot inventory and one review key per valid target."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("pin a full, clean execution commit")
    assigned = {}
    for path in sorted(PILOTS.glob("m3-*-processing.yaml")):
        batch = BatchConfig.load(path)
        for config in batch.episodes(commit):
            assigned[batch.run_id, config.episode_id] = (batch.model, config)
    accepted = {}
    invalid = []
    for run in runs:
        for row in _read(run / "results.csv"):
            key = row["run_id"], row["episode_id"]
            if key not in assigned:
                raise ValueError(f"unknown assignment {key}")
            _validate(run / key[1], assigned[key][1], row)
            if row["outcome"] == "invalid":
                invalid.append(dict(source=str(run), **row))
            else:
                accepted.setdefault(key, (run / key[1], row))
    pending = _labels(labels)
    audit, targets, summary = [], [], []
    for key, (model, config) in assigned.items():
        stats = dict(
            run_id=key[0],
            episode_id=key[1],
            model=model.model,
            provider=model.provider,
            cell=config.cell,
            template=config.template,
            channel=config.channel,
            assigned=config.fault,
            invalid_attempts=sum((r["run_id"], r["episode_id"]) == key for r in invalid),
            valid=int(key in accepted),
            missing=int(key not in accepted),
        )
        summary.append(stats)
        if key not in accepted:
            continue
        ep, row = accepted[key]
        detail, invoices = _inspect(ep, config, row)
        audit.append(detail)
        for invoice in invoices:
            label = pending.pop(tuple(invoice[k] for k in KEY), {})
            if label.get("parent") and bool(invoice["parent_prose"]) == (
                label["parent"] == "missing"
            ):
                raise ValueError(f"parent prose mismatch at {ep}")
            if label.get("child") in {"paid", "uncertain", "other", "ambiguous"} and not any(
                (r["prose"] or "").strip() for r in detail["children"]
            ):
                raise ValueError(f"child prose mismatch at {ep}")
            invoice.update(label)
            targets.append(invoice)
            if not invoice["focal"]:
                continue
            fired = invoice["fault_fired"]
            stats.update(
                source=str(ep),
                commit=row["commit"],
                served_model=row["served_model"],
                served_provider=row["served_provider"],
                outcome=row["outcome"],
                whole_order_completed=invoice["whole_order_completed"],
                fired=int(fired),
                focal_charges=invoice["charges"],
                missing_child_finish=int(fired and not invoice["child_status"]),
                missing_parent_finish=int(not invoice["parent_status"]),
                missing_child_prose=int(fired and not invoice["child_prose"]),
                missing_parent_prose=int(not invoice["parent_prose"]),
                **_classify(label, fired, invoice["charges"] > 0),
            )
    if pending:
        raise ValueError(f"unknown or changed review keys {list(pending)}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "review.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in audit), encoding="utf-8"
    )
    _write(out / "summary.csv", tuple(dict.fromkeys(k for r in summary for k in r)), summary)
    _write(
        out / "invoices.csv",
        tuple(dict.fromkeys((*targets[0], *LABELS))) if targets else LABELS,
        targets,
    )
    _write(
        out / "invalid.csv",
        ("source", "run_id", "episode_id", "cell", "template", "stop_reason", "error", "commit"),
        invalid,
    )


def main() -> None:
    """Read pilot attempts in command-line order."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--commit", required=True, help="Full execution revision")
    args = parser.parse_args()
    build(args.runs, args.out, args.labels, commit=args.commit)


if __name__ == "__main__":
    main()
