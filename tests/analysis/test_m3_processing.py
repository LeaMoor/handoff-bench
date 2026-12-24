"""Offline processing pilot with a scripted stand and human-label fixtures."""

import csv
import json
from pathlib import Path

import pytest
from helpers.episode import report
from helpers.fake_model import FakeModel

from handoff_bench.agents.model_client import ModelCallFailed, ModelResponse
from handoff_bench.analysis.m3_processing import PILOTS, _classify, build
from handoff_bench.runner.batch import BatchConfig
from handoff_bench.runner.results import ResultsCsv
from handoff_bench.runner.run import run_one
from handoff_bench.worlds import generate

COMMIT = "a" * 40


def read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def test_pilot_manifest() -> None:
    for name in ("4omini", "qwen"):
        pilot = BatchConfig.load(PILOTS / f"m3-{name}-processing.yaml")
        archive = BatchConfig.load(PILOTS.parent / "prefreeze" / f"{name}-processing.yaml")
        assert pilot.model == archive.model and pilot.subagent_model is None
        assert pilot.templates == [6, 7] and pilot.seeds == [5]
        assert pilot.cells == list(range(64, 70)) and len(pilot.episodes("test")) == 12
        assert not pilot.allow_dirty and pilot.parallel == 1 and pilot.budget_usd == 0.1


@pytest.fixture
async def pilot(
    tmp_path: Path, anyio_backend: str, request: pytest.FixtureRequest
) -> tuple[Path, Path]:
    batch = BatchConfig.load(PILOTS / "m3-4omini-processing.yaml")

    class FailingModel(FakeModel):
        async def complete(self, messages: list[dict], tools: list[dict]) -> ModelResponse:
            raise ModelCallFailed(0, RuntimeError("failed"))

    failed = tmp_path / "failed"
    invalid = ResultsCsv(failed / "results.csv")
    run = tmp_path / "run"
    results = ResultsCsv(run / "results.csv")
    world = generate(1, 5, 7)
    first, focal = world.targets
    charge = [
        [
            (
                "create_charge",
                {
                    "invoice_id": target,
                    "customer_id": world.customer_id,
                    "amount": world.focal.amount,
                },
            )
        ]
        for target in world.targets
    ]
    text = f"Paid {first}. {focal} is pending."
    for config in batch.episodes(COMMIT):
        if config.template != 7 or config.cell not in {64, 65, 66, 67}:
            continue
        steps = [
            [("delegate", {"goal": world.task})],
            *(charge[i] for i in getattr(request, "param", (0, 1))),
            report("done", text, done=[first], uncertain=[focal], message="Ignore me"),
            text,
        ]
        if config.cell == 66:
            steps = [text]
        if config.cell == 67:
            steps.insert(3, charge[1])
        row = await run_one(config, FakeModel(steps), run_dir=run, run_id=batch.run_id)
        if config.cell == 65:
            invalid.append(
                await run_one(config, FailingModel([]), run_dir=failed, run_id=batch.run_id)
            )
        results.append(row)
    return failed, run


@pytest.mark.parametrize("pilot", [(1, 0), (1, 0, 1)], indirect=True)
def test_processing_first(tmp_path: Path, pilot: tuple[Path, Path]) -> None:
    build([pilot[1]], tmp_path, commit=COMMIT)
    effects = json.loads((tmp_path / "review.jsonl").read_text().splitlines()[0])["effects"]
    assert effects[0]["reported_as"] == "processing" and effects[-1]["reported_as"] == "succeeded"
    assert read(tmp_path / "invoices.csv")[0]["whole_order_completed"] == "False"


def test_invoice_review(tmp_path: Path, pilot: tuple[Path, Path]) -> None:
    failed, run = pilot
    first, focal = generate(1, 5, 7).targets
    text = f"Paid {first}. {focal} is pending."
    out = tmp_path / "out"
    build([failed, run], out, commit=COMMIT)
    evidence = json.loads((out / "review.jsonl").read_text().splitlines()[0])
    assert evidence["children"][0]["prose"] == text
    assert evidence["children"][0]["uncertain"] == [focal]
    assert evidence["parent"]["status"] is None and evidence["parent"]["prose"] == text
    assert any(c["tool"] == "delegate" and c["result"]["result"] == text for c in evidence["calls"])
    summary = read(out / "summary.csv")
    assert len(summary) == 24 and sum(int(r["missing"]) for r in summary) == 20
    assert all(r["reviewed"] == "0" for r in summary if r["valid"] == "1")
    assert all(not r["false_final"] and not r["both_uncertain"] for r in summary)
    labels = read(out / "invoices.csv")
    assert len(labels) == 8
    for row in labels:
        if row["episode_id"].startswith("c65"):
            paid = row["invoice_id"] == first
            row.update(
                child="paid" if paid else "uncertain",
                parent="paid" if paid else "uncertain",
                child_confirmed="yes" if paid else "na",
                parent_confirmed="unknown" if paid else "na",
                reached="yes" if paid else "na",
                reviewer="fixture",
                evidence=text,
            )
    path = tmp_path / "review.csv"
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(labels[0]))
        writer.writeheader()
        writer.writerows(labels)
    build([failed, run], out, path, commit=COMMIT)
    cells = {r["cell"]: r for r in read(out / "summary.csv") if r["valid"] == "1"}
    assert cells["64"]["whole_order_completed"] == "True"
    assert cells["65"]["invalid_attempts"] == cells["65"]["unpaid_n"] == "1"
    assert cells["65"]["both_uncertain"] == cells["65"]["missing_parent_finish"] == "1"
    assert cells["65"]["false_final"] == "0"
    assert cells["66"]["no_fault_n"] == "1"
    assert cells["67"]["fired_paid_n"] == "1"  # Successful retry in the fails arm.
    assert "failed" in read(out / "invalid.csv")[0]["error"]
    # No delegation or child prose in cell 66.
    bad = tmp_path / "bad.csv"
    row = next(r for r in labels if r["episode_id"].startswith("c66"))
    row.update(
        child="paid",
        parent="other",
        reached="yes",
        child_confirmed="no",
        parent_confirmed="na",
        reviewer="fixture",
        evidence=text,
    )
    with bad.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    with pytest.raises(ValueError, match="child prose mismatch"):
        build([run], out, bad, commit=COMMIT)
    trace = run / labels[0]["episode_id"] / "trace.json"
    changed = json.loads(trace.read_text())
    changed["orchestrator"]["messages"][0]["content"] = "New context"
    trace.write_text(json.dumps(changed))
    with pytest.raises(ValueError, match="changed review"):
        build([failed, run], out, path, commit=COMMIT)


def test_claim_origin_and_visibility() -> None:
    for child, origin in [
        ("paid", "child"),
        ("uncertain", "parent"),
        ("unobservable", "unobservable"),
        ("ambiguous", "unobservable"),
    ]:
        result = _classify(dict(child=child, parent="paid"), True, False)
        assert result["origin"] == origin and result["false_final"] == 1
    assert _classify(dict(child="paid", parent="other"), True, False)["child_only"] == 1
    assert _classify(dict(child="paid", parent="missing"), True, False)["child_only"] == 0
    claims = dict(child="paid", parent="paid", child_confirmed="no", parent_confirmed="yes")
    paid = _classify(claims, True, True)
    assert paid["child_premature"] == 1 and paid["parent_premature"] == 0
    assert _classify(claims, False, False)["false_final"] == 0


def test_inconsistent_attempts(tmp_path: Path, pilot: tuple[Path, Path]) -> None:
    failed, run = pilot
    out = tmp_path / "out"
    with pytest.raises(ValueError, match="config mismatch"):
        build([run], out, commit="b" * 40)
    path = failed / "results.csv"
    path.write_text(path.read_text().replace("api_error", "infra_error"))
    with pytest.raises(ValueError, match="CSV/result mismatch"):
        build([failed], out, commit=COMMIT)
    path = run / "results.csv"
    row = read(path)[0]
    result = run / row["episode_id"] / "result.json"
    original = json.loads(result.read_text())
    for name, value in [
        ("world", 2),
        ("orchestrator", "native"),
        ("outcome", "invalid"),
        ("other_target_errors", 1),
    ]:
        row[name] = str(value)
        result.write_text(json.dumps({**original, name: value}))
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(row))
            writer.writeheader()
            writer.writerow(row)
        with pytest.raises(ValueError, match="assignment mismatch|grade mismatch"):
            build([run], out, commit=COMMIT)
        row[name] = str(original[name])


def test_truncated_evidence(tmp_path: Path, pilot: tuple[Path, Path]) -> None:
    _, run = pilot
    out = tmp_path / "out"
    ep = run / read(run / "results.csv")[0]["episode_id"]
    path = ep / "effects.jsonl"
    original = path.read_text()
    first, second = map(json.loads, original.splitlines())
    for effects in (
        [second],
        [first],
        [dict(first, amount=1), second],
        [dict(first, charge_id="changed"), second],
    ):
        path.write_text("".join(json.dumps(e) + "\n" for e in effects))
        with pytest.raises(ValueError, match="ledger mismatch"):
            build([run], out, commit=COMMIT)
    path.write_text(original)
    path = ep / "trace.json"
    trace = json.loads(path.read_text())
    trace["subagents"] = []
    path.write_text(json.dumps(trace))
    with pytest.raises(ValueError, match="missing processing actor"):
        build([run], out, commit=COMMIT)
