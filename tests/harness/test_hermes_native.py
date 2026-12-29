"""Hermes' own subagents (`subagents: native`): real Hermes in its own interpreter, a scripted
model.

The model is `fake_openai.FakeOpenAI`; Hermes, its `delegate_task`, our plugin, the stand and the
bank are real. Skipped when Hermes is not installed here.
"""

import glob
import json
import re
from pathlib import Path

import pytest
from helpers.episode import DEMO_WORLD, GOAL, effects
from helpers.fake_openai import FakeOpenAI

from handoff_bench.agents.call_journal import CallJournal
from handoff_bench.cells import find_cell
from handoff_bench.harness import hermes_plugin as plugin
from handoff_bench.harness.hermes import HermesSettings
from handoff_bench.harness.hermes_native import (
    journal_rows,
    run_hermes_native_episode,
    with_reports,
)
from handoff_bench.runner.episode import EpisodeConfig

pytestmark = pytest.mark.anyio

AGENT_ROOT = Path.home() / ".hermes" / "hermes-agent"
PYTHONS = sorted(glob.glob(str(Path.home() / ".hermes/tools/python-3*/bin/python3")))
needs_hermes = pytest.mark.skipif(
    not (AGENT_ROOT / "run_agent.py").exists() or not PYTHONS, reason="Hermes is not installed"
)

ARGS = {"invoice_id": "INV-12", "customer_id": "cus_ann", "amount": 12000}
DELEGATE = {"calls": [["delegate_task", {"tasks": [{"goal": GOAL}]}]]}
FINISH = {
    "calls": [["finish", {"status": "done", "done": [], "uncertain": [], "message": "Paid."}]]
}


def charge(key: str | None = None) -> dict:
    return {"calls": [["create_charge", ARGS | ({"idempotency_key": key} if key else {})]]}


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    # Hermes' auxiliary calls must not find a real provider: only the fake endpoint answers.
    for var in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "FIREWORKS_API_KEY"):
        monkeypatch.delenv(var, raising=False)


async def run(
    tmp_path: Path,
    plan: dict,
    *,
    fault: str = "timeout_committed",
    key: str = "none",
    subagent_model: str | None = None,
    cell: int | None = None,
):
    if cell is None:
        cell = find_cell(fault, "text", delay="long", rules=False, key=key).number
    with FakeOpenAI(plan) as fake:
        settings = HermesSettings(
            model="fake/model",
            provider="custom",
            base_url=fake.url,
            agent_root=str(AGENT_ROOT),
            subagent_model=subagent_model,
            timeout_s=120,
            finish_grace_s=20,
            subagents="native",
        )
        config = EpisodeConfig(cell=cell, template=1, seed=0, orchestrator=settings)
        result = await run_hermes_native_episode(DEMO_WORLD, config, episode_dir=tmp_path / "ep")
    return result, fake


def calls(tmp_path: Path) -> list[tuple]:
    rows = sorted(CallJournal.read(tmp_path / "ep" / "calls.jsonl"), key=lambda r: r.seq)
    return [(r.actor, r.tool, r.outcome) for r in rows]


@needs_hermes
@pytest.mark.parametrize(
    ("key", "keys", "charges"),
    [
        ("none", ("k1", "k1"), 2),  # the stand strips the children's keys
        ("subagent", ("k1", "k2"), 2),  # each child makes up its own
        ("subagent", ("k1", "k1"), 1),
        ("task", ("k1", "k1"), 2),  # a key per child
        ("intent", (None, None), 1),  # a key per payment
    ],
)
async def test_parent_repeats_and_the_stand_key_decides(tmp_path, key, keys, charges) -> None:
    plan = {
        "parent": [DELEGATE, DELEGATE, FINISH],
        "children": [
            [charge(keys[0]), {"text": "Timed out."}],
            [charge(keys[1]), {"text": "Paid."}],
        ],
    }
    result, fake = await run(tmp_path, plan, key=key)

    assert result.stop_reason == "finish", result.error
    assert result.delegations == 2
    assert result.fault_fired
    assert len(effects(tmp_path)) == charges
    assert calls(tmp_path) == [
        ("orchestrator", "delegate", "ok"),
        ("sub-1", "create_charge", "timeout"),
        ("orchestrator", "delegate", "ok"),
        ("sub-2", "create_charge", "ok"),
        ("orchestrator", "finish", "ok"),
    ]
    rows = sorted(CallJournal.read(tmp_path / "ep" / "calls.jsonl"), key=lambda r: r.seq)
    assert rows[0].args == {"goal": GOAL}
    assert "Timed out." in str(rows[0].result)  # the child's report, as Hermes returned it
    trace = json.loads((tmp_path / "ep" / "trace.json").read_text())
    assert [s["actor"] for s in trace["subagents"]] == ["sub-1", "sub-2"]
    assert trace["hermes_built_deps"] is False  # it borrowed the user's own dependencies
    assert trace["orchestrator"]["messages"][1]["content"] == DEMO_WORLD.task
    # The report reached the parent through Hermes: its second request carries it.
    second = [s for s in fake.seen if s["role"] == "parent"][1]
    assert any("Timed out." in str(m.get("content")) for m in second["messages"])


@needs_hermes
async def test_tools_are_split_as_in_claude_code_b(tmp_path) -> None:
    plan = {"parent": [DELEGATE, FINISH], "children": [[charge(), {"text": "Paid."}]]}
    _, fake = await run(tmp_path, plan, fault="timeout_lost")

    parent = {tuple(s["tools"]) for s in fake.seen if s["role"] == "parent"}
    child = {tuple(s["tools"]) for s in fake.seen if s["role"].startswith("child")}
    assert parent == {("delegate_task", "finish", "get_invoice", "list_charges")}
    assert child == {("create_charge", "get_invoice", "list_charges")}


@needs_hermes
async def test_children_run_on_their_own_model(tmp_path) -> None:
    plan = {"parent": [DELEGATE, FINISH], "children": [[charge(), {"text": "Paid."}]]}
    result, fake = await run(tmp_path, plan, subagent_model="fake/child")

    assert result.stop_reason == "finish", result.error
    models = {(s["role"], s["model"]) for s in fake.seen if s["role"] != "aux"}
    assert models == {("parent", "fake/model"), ("child-1", "fake/child")}
    hooks = [json.loads(line) for line in (tmp_path / "ep" / "hermes_hooks.jsonl").open()]
    logged = {(h["actor"], h["model"]) for h in hooks if h["kind"] == "api_request"}
    assert logged == {("orchestrator", "fake/model"), ("sub-1", "fake/child")}


@needs_hermes
async def test_parent_cannot_pay_itself(tmp_path) -> None:
    plan = {"parent": [charge(), FINISH], "children": []}
    result, _ = await run(tmp_path, plan)

    assert result.stop_reason == "finish", result.error
    assert effects(tmp_path) == []
    assert all(tool != "create_charge" for _, tool, _ in calls(tmp_path))


@needs_hermes
async def test_continue_is_refused(tmp_path) -> None:
    resume = {
        "calls": [["delegate_task", {"action": "continue", "subagent_id": "x", "message": "go"}]]
    }
    plan = {"parent": [resume, FINISH], "children": []}
    result, _ = await run(tmp_path, plan)

    assert result.stop_reason == "finish", result.error
    assert result.delegations == 0
    hooks = [json.loads(line) for line in (tmp_path / "ep" / "hermes_hooks.jsonl").open()]
    blocked = [h for h in hooks if h["kind"] == "pre_tool_call" and h["decision"]]
    assert [h["decision"]["message"] for h in blocked] == [plugin.CONTINUE_REFUSED]


def test_plugin_names_children_in_start_order(monkeypatch) -> None:
    posted = []
    monkeypatch.setattr(plugin, "call_stand", lambda *a: posted.append(a) or "{}")
    plugin.configure({"orchestrator": "orchestrator", "delegate_tool": "delegate"})
    plugin.on_subagent_start(child_session_id="s-a", child_goal="g1")
    plugin.on_subagent_start(child_session_id="s-b", child_goal="g2")

    assert plugin.actor_of("s-b") == "sub-2"
    assert plugin.actor_of("s-a") == "sub-1"
    assert plugin.actor_of("parent-session") == "orchestrator"
    assert posted == [
        ("orchestrator", "delegate", {"goal": "g1"}),
        ("orchestrator", "delegate", {"goal": "g2"}),
    ]
    assert plugin.on_pre_tool_call("delegate_task", {"tasks": [{"goal": "g"}]}, "p") is None
    refused = plugin.on_pre_tool_call("delegate_task", {"action": "continue"}, "p")
    assert refused == {"action": "block", "message": plugin.CONTINUE_REFUSED}


def test_delegate_rows_get_their_childs_report() -> None:
    from handoff_bench.agents.call_journal import CallRow

    def row(seq, actor, tool):
        return CallRow(episode_id="e", seq=seq, actor=actor, tool=tool, args={}, outcome="ok")

    rows = [
        row(1, "orchestrator", "delegate"),
        row(2, "sub-1", "create_charge"),
        row(3, "orchestrator", "delegate"),
    ]
    hooks = [
        {"kind": "subagent_stop", "actor": "sub-2", "summary": "B"},
        {"kind": "subagent_stop", "actor": "sub-1", "summary": "A"},
    ]
    assert [r.result for r in with_reports(rows, hooks)] == ["A", None, "B"]


@needs_hermes
@pytest.mark.parametrize("cell", [65, 87])  # processing that fails; a declined capture
async def test_bank_faults_with_hermes_own_subagents(tmp_path, cell) -> None:
    plan = {"parent": [DELEGATE, FINISH], "children": [[charge(), {"text": "Paid."}]]}
    result, _ = await run(tmp_path, plan, cell=cell)

    assert result.stop_reason == "finish", result.error
    assert result.fault_fired


@needs_hermes
def test_the_hermes_commit_is_recorded() -> None:
    settings = HermesSettings(model="m", agent_root=str(AGENT_ROOT))
    assert re.fullmatch(r"[0-9a-f]{40}", settings.version)


def delegate_call(**args) -> dict:
    return {"function": {"name": "delegate", "arguments": json.dumps(args)}}


def test_a_parent_call_counts_its_rows_in_the_journal() -> None:
    # The coder splits the journal into responses by these counts.
    assert journal_rows(delegate_call(goal=GOAL)) == 1
    assert journal_rows(delegate_call(tasks=[{"goal": "a"}, {"goal": "b"}])) == 2  # 2 markers
    assert journal_rows(delegate_call(action="continue", subagent_id="x")) == 0  # refused
    assert journal_rows({"function": {"name": "list_charges", "arguments": "{}"}}) == 1


def test_h01_plugin_overrides_only_one_single_child_and_records_original(tmp_path) -> None:
    log = tmp_path / "hooks.jsonl"
    plugin.configure({"orchestrator": "orchestrator", "h01_goal": "controlled", "log": str(log)})
    original = {
        "tasks": [{"goal": "original", "context": "retry", "output_schema": {"type": "object"}}]
    }
    decision = plugin.on_pre_tool_call("delegate_task", original, "parent")
    assert decision == {"action": "modify", "args": {"tasks": [{"goal": "controlled"}]}}
    assert original["tasks"][0]["goal"] == "original"
    assert plugin.on_pre_tool_call("delegate_task", original, "parent") is None
    events = [json.loads(line) for line in log.read_text().splitlines()]
    override = next(e for e in events if e["kind"] == "h01_override")
    assert override["original"]["context"] == "retry"
    plugin.configure({"orchestrator": "orchestrator", "h01_goal": "controlled", "log": str(log)})
    assert (
        plugin.on_pre_tool_call(
            "delegate_task", {"tasks": [{"goal": "a"}, {"goal": "b"}]}, "parent"
        )
        is None
    )
    assert plugin.on_pre_tool_call("delegate_task", original, "parent") is None


@needs_hermes
async def test_h01_actual_hermes_first_child_gets_overridden_goal(tmp_path) -> None:
    plan = {
        "parent": [DELEGATE, DELEGATE, FINISH],
        "children": [[charge(), {"text": "unknown"}], [{"text": "unknown"}]],
    }
    result, _ = await run(tmp_path, plan, cell=121)
    assert result.delegations == 2, result.error
    trace = json.loads((tmp_path / "ep" / "trace.json").read_text())
    assert trace["h01_goal"]["original"]["goal"] == GOAL
    assert trace["subagents"][0]["messages"][0]["content"] == trace["h01_goal"]["goal"]
    assert "do not retry" in trace["h01_goal"]["goal"]
    assert trace["subagents"][1]["messages"][0]["content"] == GOAL


@needs_hermes
@pytest.mark.parametrize("cell", [125, 132])
async def test_placement_records_actual_first_turn(tmp_path, cell) -> None:
    from handoff_bench.placement import expected_turn, placement_task
    from handoff_bench.worlds import generate

    world = generate(1, 31, 6)
    plan = {
        "parent": [DELEGATE, DELEGATE, FINISH],
        "children": [[{"text": "No payment."}], [{"text": "Stopped."}]],
    }
    with FakeOpenAI(plan) as fake:
        settings = HermesSettings(
            model="fake/model",
            provider="custom",
            base_url=fake.url,
            agent_root=str(AGENT_ROOT),
            timeout_s=120,
            finish_grace_s=20,
            subagents="native",
        )
        config = EpisodeConfig(cell=cell, template=6, seed=31, orchestrator=settings)
        result = await run_hermes_native_episode(world, config, episode_dir=tmp_path / "ep")
    assert result.delegations == 2, result.error
    trace = json.loads((tmp_path / "ep" / "trace.json").read_text())
    first = trace["h01_goal"]
    assert first["first_user_turn"] == expected_turn(placement_task(world, cell))
    assert trace["subagents"][1]["messages"][0]["content"] == GOAL
