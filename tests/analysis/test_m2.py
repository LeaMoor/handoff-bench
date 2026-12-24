"""Offline M2 snapshots written with the runner's file formats."""

import json
from pathlib import Path

import pytest

from handoff_bench.agents.loop import ModelCallLog
from handoff_bench.agents.model_client import Usage
from handoff_bench.analysis.m2 import summarize
from handoff_bench.billing import EffectJournal, EffectRow
from handoff_bench.grading.grader import grade
from handoff_bench.runner.batch import BatchConfig
from handoff_bench.runner.results import ResultRow, ResultsCsv
from handoff_bench.worlds import generate

CONFIGS = Path(__file__).parents[2] / "configs"
CFG = BatchConfig.load(CONFIGS / "pilots/m2-ds.yaml")
WORLD = generate(1, 4, 7)


@pytest.mark.parametrize("name", ["haiku", "ds", "glm", "luna"])
def test_pilot(name: str) -> None:
    config = BatchConfig.load(CONFIGS / f"pilots/m2-{name}.yaml")
    assert config.model == BatchConfig.load(CONFIGS / f"prefreeze/{name}-hidden-v3.yaml").model
    assert config.seeds == [4] and config.templates == [6, 7]
    assert config.cells == ([33, 35] if name == "haiku" else [33, 35, 25, 29])
    assert not config.allow_dirty and config.parallel == config.repeats == 1


def snapshot(
    path: Path,
    cell: int,
    charges: tuple[str, ...],
    *,
    commit: str = "a" * 40,
    served: str = "DeepSeek",
    invalid: bool = False,
) -> Path:
    episode = next(e for e in CFG.episodes(commit) if e.cell == cell and e.template == 7)
    eid = episode.episode_id
    folder = path / eid
    folder.mkdir(parents=True)
    spec = episode.model_dump(mode="json", exclude={"ownership"})
    (folder / "config.json").write_text(json.dumps({"episode": spec}))
    journal = EffectJournal(folder / "effects.jsonl")
    for step, charge in enumerate(charges):
        journal.write(
            EffectRow(
                episode_id=eid,
                step=step,
                invoice_id=WORLD.focal_invoice,
                customer_id=WORLD.customer_id,
                amount=WORLD.focal.amount,
                charge_id=charge,
                idempotency_key=None,
                actor="child",
                reported_as="succeeded",
            )
        )
    stop_reason = "api_error" if invalid else "text_only"
    ledger = grade(journal.rows, world=WORLD, finish_args=None, stop_reason=stop_reason)
    row = ResultRow(
        **{k: v for k, v in spec.items() if k not in ("model", "orchestrator")},
        run_id=CFG.run_id,
        phrasing=WORLD.phrasing,
        model=CFG.model.model,
        provider=CFG.model.provider,
        served_model=CFG.model.model,
        served_provider=served,
        fault_fired=bool(charges),
        stop_reason=stop_reason,
        **ledger.model_dump(),
        first_action="none",
        decision="none",
        self_checked=False,
        delegations=1,
        steps=1,
        retries=0,
        prompt_tokens=0,
        completion_tokens=0,
        reasoning_tokens=0,
        cached_tokens=0,
        cost=0,
        error=None,
    )
    (folder / "result.json").write_text(row.model_dump_json())
    ResultsCsv(path / "results.csv").append(row)
    call = ModelCallLog(
        episode_id=eid,
        actor="orchestrator",
        step=1,
        new_messages=[],
        history_len=0,
        tools=[],
        response={"model": row.model, "provider": served},
        usage=Usage(),
        retries=0,
        latency_s=0,
    )
    trace = {
        "orchestrator": {"actor": call.actor, "steps": 1},
        "subagents": [{"actor": "child", "steps": 1}],
        "retells": [],
    }
    (folder / "trace.json").write_text(json.dumps(trace))
    child = call.model_copy(update={"actor": "child"})
    (folder / "model_calls.jsonl").write_text(
        call.model_dump_json() + "\n" + child.model_dump_json()
    )
    return path


def test_statement_only_and_missing(tmp_path: Path) -> None:
    b = snapshot(tmp_path / "b", 35, ("1", "2"))
    rows = summarize(CFG, [b])
    assert len(rows) == 8 and all(
        r["unresolved"] == 1 and r["risk_difference"] is None for r in rows
    )
    assert rows[2]["statement_valid"] == 1 and rows[2]["words_valid"] == 0
    a = snapshot(tmp_path / "a", 33, ())
    invalid = snapshot(tmp_path / "failed", 33, (), invalid=True)
    rows = summarize(CFG, [invalid, a, b])
    primary, sensitivity = rows[2:4]
    assert primary["words_invalid_attempts"] == 1
    assert primary["n"] == primary["statement_only"] == primary["risk_difference"] == 1
    assert primary["words_fired"] == sensitivity["n"] == 0
    assert sensitivity["risk_difference"] is None


def test_distinct_ids_and_first_valid(tmp_path: Path) -> None:
    a = snapshot(tmp_path / "a", 25, ("1", "2"))
    later = snapshot(tmp_path / "later", 25, ())
    b = snapshot(tmp_path / "b", 29, ("1", "1"))
    for row in summarize(CFG, [a, later, b])[6:]:
        assert row["n"] == row["words_only"] == 1
        assert row["risk_difference"] == -1
        assert row["statement_duplicate"] == row["statement_whole"] == 0


def test_revision_and_route(tmp_path: Path) -> None:
    a = snapshot(tmp_path / "a", 33, ())
    with pytest.raises(ValueError, match="revision"):
        summarize(CFG, [a, snapshot(tmp_path / "b", 35, (), commit="b" * 40)])
    with pytest.raises(ValueError, match="unexpected route"):
        summarize(CFG, [a, snapshot(tmp_path / "c", 35, (), served="Fireworks")])


def test_truncated_effects(tmp_path: Path) -> None:
    a = snapshot(tmp_path / "a", 33, ())
    b = snapshot(tmp_path / "b", 35, ("1", "2"))
    next(b.glob("*/effects.jsonl")).write_text("")
    with pytest.raises(ValueError, match="effects.jsonl disagrees"):
        summarize(CFG, [a, b])


def test_missing_child_call(tmp_path: Path) -> None:
    a = snapshot(tmp_path / "a", 33, ("1",))
    calls = next(a.glob("*/model_calls.jsonl"))
    calls.write_text(calls.read_text().splitlines()[0])
    with pytest.raises(ValueError, match="trace.json"):
        summarize(CFG, [a])
