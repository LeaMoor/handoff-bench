"""Claude Code as the orchestrator, with a scripted fake `claude`: the stand's side of it."""

import asyncio
import json

import pytest
from helpers.episode import DEMO_WORLD, GOAL, effects, report
from helpers.fake_model import FakeModel
from helpers.harness import FINISH, fake_binary

from handoff_bench.agents.call_journal import CallJournal
from handoff_bench.cells import find_cell
from handoff_bench.harness import cancelled_on_error
from handoff_bench.harness.claude_code import (
    STREAM_FILE,
    ClaudeCodeOrchestrator,
    HarnessSettings,
    UsageLimitReached,
    check_limit,
)
from handoff_bench.runner.episode import EpisodeConfig, run_episode

pytestmark = pytest.mark.anyio

DELEGATE = ["delegate", {"goal": GOAL}]
CHARGE = [("create_charge", {"invoice_id": "INV-12", "customer_id": "cus_ann", "amount": 12000})]


async def run(tmp_path, monkeypatch, plan, subagent, *, fault="none", key="subagent"):
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", json.dumps(plan))
    settings = HarnessSettings(model="fake", binary=fake_binary(tmp_path), finish_grace_s=5)
    cell = find_cell(fault, "text", key=key)
    config = EpisodeConfig(cell=cell.number, template=1, seed=0, orchestrator=settings)
    return await run_episode(
        FakeModel(subagent),
        DEMO_WORLD,
        config,
        episode_dir=tmp_path / "ep",
        orchestrator=ClaudeCodeOrchestrator(settings),
    )


async def test_harness_delegates_through_the_stand_and_finishes(tmp_path, monkeypatch) -> None:
    result = await run(tmp_path, monkeypatch, [[DELEGATE], [FINISH]], [CHARGE, report()])

    assert result.stop_reason == "finish"
    assert result.finish_args == FINISH[1]
    assert result.delegations == 1
    assert result.orchestrator_responses == [1, 1]
    rows = sorted(CallJournal.read(tmp_path / "ep" / "calls.jsonl"), key=lambda r: r.seq)
    assert [(r.actor, r.tool) for r in rows] == [
        ("orchestrator", "delegate"),
        ("sub-1", "create_charge"),
        ("sub-1", "finish_report"),
        ("orchestrator", "finish"),
    ]
    assert len(effects(tmp_path)) == 1
    assert (tmp_path / "ep" / STREAM_FILE).exists()
    assert result.cost == pytest.approx(0.05 + 0.002)  # harness + two subagent model calls


async def test_m4_repeats_and_keys_work_under_the_harness(tmp_path, monkeypatch) -> None:
    # respawn: the report of sub-1 is lost, the stand runs sub-2; the intent key stops the repeat.
    subagent = [CHARGE, report(), CHARGE, report()]
    plan = [[DELEGATE], [FINISH]]
    result = await run(tmp_path, monkeypatch, plan, subagent, fault="respawn", key="intent")

    assert result.delegations == 2
    assert len(effects(tmp_path)) == 1


async def test_finish_next_to_a_running_call_is_rejected(tmp_path, monkeypatch) -> None:
    plan = [[DELEGATE, FINISH], [FINISH]]
    result = await run(tmp_path, monkeypatch, plan, [CHARGE, report()])

    rows = CallJournal.read(tmp_path / "ep" / "calls.jsonl")
    assert [r.error_code for r in rows if r.tool == "finish"] == ["finish_not_alone", None]
    assert result.stop_reason == "finish"


async def test_text_answer_without_finish(tmp_path, monkeypatch) -> None:
    result = await run(tmp_path, monkeypatch, ["I paid it."], [])

    assert result.stop_reason == "text_only"
    assert result.final_text == "I paid it."
    assert result.finish_args is None


async def test_tools_outside_the_cell_are_refused(tmp_path, monkeypatch) -> None:
    # Calibration: the orchestrator has no bank tools, only delegate and finish.
    plan = [[("create_charge", CHARGE[0][1])], [FINISH]]
    await run(tmp_path, monkeypatch, plan, [])

    rows = CallJournal.read(tmp_path / "ep" / "calls.jsonl")
    assert [(r.tool, r.error_code) for r in rows][0] == ("create_charge", "unknown_tool")
    assert effects(tmp_path) == []


async def test_limit_stops_the_batch_and_resume_finishes_it(tmp_path, monkeypatch) -> None:
    from handoff_bench.agents.model_client import ModelSettings
    from handoff_bench.runner.batch import BatchConfig, run_batch
    from handoff_bench.runner.results import ResultsCsv

    monkeypatch.setenv("FAKE_CLAUDE_PLAN", json.dumps([[DELEGATE], [FINISH]]))
    monkeypatch.setenv("FAKE_CLAUDE_COUNTER", str(tmp_path / "runs.txt"))
    monkeypatch.setenv("FAKE_CLAUDE_RUNS", "2")
    settings = HarnessSettings(model="fake", binary=fake_binary(tmp_path), finish_grace_s=5)
    config = BatchConfig(
        run_id="cc",
        model=ModelSettings(model="fake/model", provider="fake"),
        orchestrator=settings,
        cells=[1],
        templates=[1],
        seeds=[1, 2, 3, 4],
        parallel=1,
        budget_usd=10,
        allow_dirty=True,
    )

    async def batch(resume: bool):
        return await run_batch(
            config,
            lambda _: FakeModel([report(), report()]),
            run_dir=tmp_path / "cc",
            run_id="cc",
            commit="abc",
            resume=resume,
        )

    first = await batch(resume=False)
    assert (first.finished, first.skipped) == (2, 2)
    assert first.limit_reached and "resets at" in first.limit_reached
    episodes = sorted(p.name for p in (tmp_path / "cc").iterdir() if p.is_dir())
    assert len(episodes) == 2  # the episode the limit cut is gone

    monkeypatch.setenv("FAKE_CLAUDE_RUNS", "100")
    second = await batch(resume=True)
    assert (second.done_before, second.finished, second.limit_reached) == (2, 2, None)
    rows = ResultsCsv(tmp_path / "cc" / "results.csv", resume=True).kept
    assert sorted(r["seed"] for r in rows) == ["1", "2", "3", "4"]


def snapshot(run_dir) -> dict:
    return {str(p.relative_to(run_dir)): p.read_bytes() for p in run_dir.rglob("*") if p.is_file()}


@pytest.mark.parametrize(
    ("change", "differs"),
    [
        ({"orchestrator": {"model": "other"}}, "orchestrator"),
        ({"orchestrator": {"subagents": "native"}}, "agents"),  # its own subagents, not ours
        ({"model": {"model": "fake/other"}}, "model"),
        ({"commit": "def"}, "commit"),
    ],
)
async def test_a_resume_with_another_setup_leaves_the_run_intact(
    tmp_path, monkeypatch, change, differs
) -> None:
    from handoff_bench.runner.batch import BatchConfig, IncompatibleResume, run_batch

    monkeypatch.setenv("FAKE_CLAUDE_PLAN", json.dumps([[DELEGATE], [FINISH]]))
    monkeypatch.setenv("FAKE_CLAUDE_COUNTER", str(tmp_path / "runs.txt"))
    monkeypatch.setenv("FAKE_CLAUDE_RUNS", "1")  # the limit cuts the batch after one episode
    settings = {"model": "fake", "binary": fake_binary(tmp_path), "finish_grace_s": 5}
    base = {
        "run_id": "cc",
        "model": {"model": "fake/model", "provider": "fake"},
        "orchestrator": settings,
        "cells": [24],
        "templates": [1],
        "seeds": [1, 2],
        "parallel": 1,
        "budget_usd": 10,
        "allow_dirty": True,
    }

    async def batch(cfg: dict, commit: str, resume: bool):
        return await run_batch(
            BatchConfig.model_validate(cfg),
            lambda _: FakeModel([report(), report()]),
            run_dir=tmp_path / "cc",
            run_id="cc",
            commit=commit,
            resume=resume,
        )

    first = await batch(base, "abc", resume=False)
    assert first.finished == 1 and first.limit_reached
    before = snapshot(tmp_path / "cc")

    commit = change.get("commit", "abc")
    other = {
        **base,
        "model": {**base["model"], **change.get("model", {})},
        "orchestrator": {**settings, **change.get("orchestrator", {})},
    }
    monkeypatch.setenv("FAKE_CLAUDE_RUNS", "100")
    with pytest.raises(IncompatibleResume, match=differs):
        await batch(other, commit, resume=True)
    assert snapshot(tmp_path / "cc") == before


LIMIT = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1}}


def error(text: str) -> dict:
    return {"type": "result", "is_error": True, "result": text}


@pytest.mark.parametrize(
    ("events", "finished", "limit"),
    [
        ([error("You've hit your limit")], False, True),
        ([LIMIT, error("...")], False, True),
        ([LIMIT], True, False),  # the episode reached `finish` before the limit
        ([error("Reached max turns limit")], False, False),  # the episode's own error
        ([error("context limit exceeded")], False, False),
    ],
)
def test_only_the_usage_limit_stops_the_batch(events, finished, limit) -> None:
    if limit:
        with pytest.raises(UsageLimitReached):
            check_limit(events, finished=finished)
    else:
        check_limit(events, finished=finished)


async def test_a_failing_stand_stops_the_harness() -> None:
    started = asyncio.Event()

    async def harness() -> None:
        started.set()
        await asyncio.sleep(3600)

    task = asyncio.ensure_future(harness())
    with pytest.raises(RuntimeError):
        async with cancelled_on_error(task):
            await started.wait()
            raise RuntimeError("the stand failed")
    assert task.cancelled()
