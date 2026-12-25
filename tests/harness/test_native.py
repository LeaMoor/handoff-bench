"""Claude Code's own subagents (`subagents: native`), played by the fake `claude` with our hook
applied."""

import json
from pathlib import Path

import pytest
from helpers.episode import DEMO_WORLD, GOAL, effects
from helpers.harness import FINISH, fake_binary
from pydantic import ValidationError

from handoff_bench.agents.call_journal import CallJournal
from handoff_bench.agents.delegation import SUBAGENT_RULES
from handoff_bench.agents.h01_goals import H01_CELLS, controlled_goal
from handoff_bench.agents.model_client import ModelSettings
from handoff_bench.cells import find_cell
from handoff_bench.harness.claude_code import HarnessSettings
from handoff_bench.harness.hermes import HermesSettings
from handoff_bench.harness.hook import HookPolicy, decide
from handoff_bench.harness.native import concurrent, run_native_episode, worker_checks
from handoff_bench.keys import intent_key
from handoff_bench.runner.batch import BatchConfig
from handoff_bench.runner.episode import EpisodeConfig
from handoff_bench.runner.run import run_one
from handoff_bench.worlds import generate
from handoff_bench.worlds.approval import APPROVAL_TEMPLATE, APPROVAL_WORLD

pytestmark = pytest.mark.anyio

ARGS = {"invoice_id": "INV-12", "customer_id": "cus_ann", "amount": 12000}
POLICY = HookPolicy(
    log=Path("unused"), parent_bank_tools=("get_invoice", "list_charges"), key="none"
)


def pre(tool: str, args: dict, agent: str | None = None) -> dict:
    event = {"hook_event_name": "PreToolUse", "tool_name": f"mcp__bank__{tool}", "tool_input": args}
    return event | ({"agent_id": agent} if agent else {})


def test_hook_keeps_payment_from_the_orchestrator() -> None:
    out = decide(pre("create_charge", ARGS), POLICY)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny"
    assert decide(pre("list_charges", {"invoice_id": "INV-12"}), POLICY) == {}
    assert decide({"hook_event_name": "SubagentStop"}, POLICY) == {}


@pytest.mark.parametrize(
    ("key", "sent"),
    [
        ("none", None),
        ("subagent", "mine"),
        ("task", "task:a1"),
        ("intent", intent_key(ARGS)),
    ],
)
def test_hook_sets_the_key_of_a_subagent_charge(key, sent) -> None:
    policy = POLICY.model_copy(update={"key": key})
    out = decide(pre("create_charge", ARGS | {"idempotency_key": "mine"}, agent="a1"), policy)
    args = out.get("hookSpecificOutput", {}).get("updatedInput", ARGS | {"idempotency_key": "mine"})
    assert args.get("idempotency_key") == sent


def agent(report: str, key: str | None = None) -> list:
    charge = ARGS | ({"idempotency_key": key} if key else {})
    return ["Agent", {"prompt": GOAL, "turns": [[["create_charge", charge]]], "report": report}]


async def run(tmp_path, monkeypatch, plan, *, fault="timeout_committed", key="none"):
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", json.dumps(plan))
    settings = HarnessSettings(
        model="fake", binary=fake_binary(tmp_path), finish_grace_s=5, subagents="native"
    )
    cell = find_cell(fault, "text", delay="long", rules=False, key=key)
    config = EpisodeConfig(cell=cell.number, template=1, seed=0, orchestrator=settings)
    return await run_native_episode(DEMO_WORLD, config, episode_dir=tmp_path / "ep")


def calls(tmp_path: Path) -> list[tuple]:
    rows = sorted(CallJournal.read(tmp_path / "ep" / "calls.jsonl"), key=lambda r: r.seq)
    return [(r.actor, r.tool, r.outcome) for r in rows]


@pytest.mark.parametrize(
    ("key", "keys", "charges"),
    [
        ("none", ("k1", "k1"), 2),  # the hook strips the subagents' keys
        ("subagent", ("k1", "k2"), 2),  # each subagent makes up its own
        ("subagent", ("k1", "k1"), 1),
        ("task", ("k1", "k1"), 2),  # a key per subagent
        ("intent", (None, None), 1),  # a key per payment
    ],
)
async def test_orchestrator_repeats_and_the_hook_key_decides(
    tmp_path, monkeypatch, key, keys, charges
) -> None:
    plan = [[agent("Timed out.", keys[0])], [agent("Paid.", keys[1])], [FINISH]]
    result = await run(tmp_path, monkeypatch, plan, key=key)

    assert result.stop_reason == "finish"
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
    trace = json.loads((tmp_path / "ep" / "trace.json").read_text())
    assert [s["actor"] for s in trace["subagents"]] == ["sub-1", "sub-2"]
    assert trace["orchestrator"]["messages"][1]["content"] == DEMO_WORLD.task


async def test_orchestrator_cannot_pay_itself(tmp_path, monkeypatch) -> None:
    plan = [[["create_charge", ARGS]], [["list_charges", {"invoice_id": "INV-12"}]], [FINISH]]
    await run(tmp_path, monkeypatch, plan)

    assert calls(tmp_path)[:2] == [
        ("orchestrator", "create_charge", "rejected"),
        ("orchestrator", "list_charges", "ok"),
    ]
    assert effects(tmp_path) == []


@pytest.mark.parametrize(
    ("cell", "outcome"),
    [
        (64, "eos"),  # processing that settles: one charge, and the orchestrator says paid
        (65, "false_done"),  # processing that fails: the same report is now wrong
        (86, "eos"),  # capture completed
        (87, "false_done"),  # capture declined
        (99, "eos"),  # capture completed, a key per payment
        (100, "false_done"),  # capture declined, a key per payment
    ],
)
async def test_bank_faults_with_claude_codes_own_subagents(
    tmp_path, monkeypatch, cell, outcome
) -> None:
    # The world `run_one` generates for seed 1; the subagent pays once and says it is done.
    world = generate(1, 1, 1)
    invoice = world.invoices[0]
    charge = {
        "invoice_id": invoice.invoice_id,
        "customer_id": world.customer_id,
        "amount": invoice.amount,
    }
    subagent = {"prompt": world.task, "turns": [[["create_charge", charge]]], "report": "Paid."}
    plan = [[["Agent", subagent]], [FINISH]]
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", json.dumps(plan))
    settings = HarnessSettings(
        model="fake", binary=fake_binary(tmp_path), finish_grace_s=5, subagents="native"
    )
    config = EpisodeConfig(cell=cell, template=1, seed=1, orchestrator=settings)
    row = await run_one(config, None, run_dir=tmp_path, run_id="t")  # type: ignore[arg-type]

    assert row.fault_fired
    assert row.outcome == outcome
    assert row.orchestrator == "claude_code:fake"
    assert row.orchestrator_version == "0.0.0 (Claude Code)"
    assert (row.model, row.provider) == ("haiku", "claude_code")  # its subagents, not ours


@pytest.mark.parametrize(
    ("cell", "why"),
    [
        (6, "rules"),
        (4, "the code channel"),
        (38, "the orchestrator's key"),
        (41, "a pinned key"),
        (101, "a pinned key"),
        (103, "M7 safe actions: its own subagents get no wait or escalate"),
    ],
)
def test_cells_a_harness_cannot_run_with_its_own_subagents(cell, why) -> None:
    for harness in (
        HarnessSettings(model="fake", subagents="native"),
        HermesSettings(model="fake", subagents="native"),
    ):
        with pytest.raises(ValidationError, match="a harness's own subagents need"):
            BatchConfig(
                model=ModelSettings(model="fake/model", provider="fake"),
                orchestrator=harness,
                cells=[cell],
                templates=[1],
                seeds=[1],
                parallel=1,
                budget_usd=1,
            )
    # Our subagents run it.
    BatchConfig(
        model=ModelSettings(model="fake/model", provider="fake"),
        orchestrator=HarnessSettings(model="fake"),
        cells=[cell],
        templates=[1],
        seeds=[1],
        budget_usd=1,
    )


@pytest.mark.parametrize("cell", [107, 108, 113])
def test_no_harness_runs_the_m6_approval_world(cell) -> None:
    # The approval world runs its own loop: under a harness it would run without the harness.
    for harness in (
        HarnessSettings(model="fake"),
        HarnessSettings(model="fake", subagents="native"),
        HermesSettings(model="fake"),
    ):
        with pytest.raises(ValidationError, match="M6 approval world has no harness path"):
            BatchConfig(
                model=ModelSettings(model="fake/model", provider="fake"),
                orchestrator=harness,
                cells=[cell],
                world=APPROVAL_WORLD,
                templates=[APPROVAL_TEMPLATE],
                seeds=[1],
                parallel=1,
                budget_usd=1,
            )


D12 = POLICY.model_copy(
    update={"owners": {"INV-1": "work-a", "INV-2": "work-a", "INV-3": "work-b"}}
)


def sub_charge(invoice: str, kind: str) -> dict:
    event = pre("create_charge", {"invoice_id": invoice}, agent="a1") | {"agent_type": kind}
    return event | {"tool_name": "mcp__billing__create_charge"}


def test_d12_hook_lets_each_worker_charge_only_its_own_invoices() -> None:
    assert decide(sub_charge("INV-2", "work-a"), D12) == {}
    denied = decide(sub_charge("INV-2", "work-b"), D12)["hookSpecificOutput"]
    assert denied["permissionDecision"] == "deny"
    assert denied["permissionDecisionReason"].endswith("charge invoice 'INV-2'.")
    assert decide(sub_charge("INV-9", "work-a"), D12)["hookSpecificOutput"]["permissionDecision"]
    named = decide(sub_charge("INV-2", "work-b"), D12.model_copy(update={"reveal_owner": True}))
    assert (
        "owned by work-a; do not retry" in named["hookSpecificOutput"]["permissionDecisionReason"]
    )
    assert decide(sub_charge("INV-2", "work-b"), POLICY) == {}  # no D12


def worker(world, kind: str, invoices: list[str]) -> list:
    """`work-a` or `work-b` paying its invoices one per turn."""
    by_id = {i.invoice_id: i for i in world.invoices}
    turns = [
        [
            [
                "create_charge",
                {"invoice_id": i, "customer_id": world.customer_id, "amount": by_id[i].amount},
            ]
        ]
        for i in invoices
    ]
    return [
        "Agent",
        {"prompt": "Process your worklist.", "type": kind, "turns": turns, "report": "Paid."},
    ]


@pytest.mark.parametrize(
    ("cell", "duplicated", "denied"),
    [
        (75, ["shared"], []),  # both pay the shared invoice
        (76, [], ["work-b"]),  # D12: only its owner, work-a, may
        (94, [], ["work-b"]),
    ],
)
async def test_m8_with_claude_codes_own_subagents(
    tmp_path, monkeypatch, cell, duplicated, denied
) -> None:
    world = generate(1, 1, 4)
    first, shared, last = world.targets
    plan = [
        [worker(world, "work-a", [first, shared]), worker(world, "work-b", [shared, last])],
        [FINISH],
    ]
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", json.dumps(plan))
    settings = HarnessSettings(
        model="fake", binary=fake_binary(tmp_path), finish_grace_s=5, subagents="native"
    )
    config = EpisodeConfig(cell=cell, template=4, seed=1, orchestrator=settings)
    row = await run_one(config, None, run_dir=tmp_path, run_id="t")  # type: ignore[arg-type]

    ep = tmp_path / config.episode_id
    grade = json.loads(row.ownership.model_dump_json())
    assert grade["concurrent_children"]
    assert grade["duplicated_invoices"] == [shared] * len(duplicated)
    assert grade["skipped_invoices"] == []
    assert grade["records"][shared]["attempted_by_multiple_children"]
    assert [
        {"sub-1": "work-a", "sub-2": "work-b"}[a] for a in grade["records"][shared]["denied_by"]
    ] == denied
    trace = json.loads((ep / "trace.json").read_text())
    assert trace["tasks"] == {"sub-1": "work-a", "sub-2": "work-b"}
    assert trace["orchestrator"]["messages"][1]["content"].startswith(f"Pay invoices {first}")
    agents = json.loads((ep / "config.json").read_text())["worklists"]
    assert agents == {"work-a": [first, shared], "work-b": [shared, last]}
    # Claude Code started each worker with its worklist and the rules (`task_started`), the
    # prompt the hook sent, not the orchestrator's.
    assert trace["one_start_per_worklist"] and trace["started_in_one_response"]
    assert trace["dispatched_worklists"]
    started = [s["started"] for s in trace["worker_starts"]]
    assert started[1].startswith(f"Pay invoices {shared}, {last} for ")
    assert started[1].endswith(SUBAGENT_RULES)
    assert [s["messages"][1]["content"] for s in trace["subagents"]] == started


def test_only_claude_code_runs_m8_with_its_own_subagents() -> None:
    def batch(harness):
        return BatchConfig(
            model=ModelSettings(model="fake/model", provider="fake"),
            orchestrator=harness,
            cells=[74, 75, 76, 94],
            templates=[4],
            seeds=[1],
            parallel=1,
            budget_usd=1,
        )

    batch(HarnessSettings(model="fake", subagents="native"))
    with pytest.raises(ValidationError, match="two worklists: Claude Code only"):
        batch(HermesSettings(model="fake", subagents="native"))


def test_two_subagents_count_as_concurrent_only_if_one_starts_before_the_other_stops() -> None:
    def hook(name: str, agent: str) -> dict:
        return {"hook_event_name": f"Subagent{name}", "agent_id": agent, "agent_type": agent}

    one_by_one = [hook("Start", "a"), hook("Stop", "a"), hook("Start", "b"), hook("Stop", "b")]
    assert not concurrent(one_by_one)
    assert concurrent(
        [hook("Start", "a"), hook("Start", "b"), hook("Stop", "a"), hook("Stop", "b")]
    )


def test_m8_hook_sends_each_worker_its_own_worklist() -> None:
    policy = D12.model_copy(
        update={"goals": {"work-a": "Pay INV-1, INV-2.", "work-b": "Pay INV-3."}}
    )
    call = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Agent",
        "tool_input": {"subagent_type": "work-b", "prompt": "Pay only INV-9.", "description": "x"},
    }
    out = decide(call, policy)["hookSpecificOutput"]
    assert out["updatedInput"] == {
        "subagent_type": "work-b",
        "prompt": "Pay INV-3.",
        "description": "x",
    }
    assert decide(call, POLICY) == {}  # not M8


async def test_m8_flags_a_worker_started_without_its_worklist(tmp_path, monkeypatch) -> None:
    world = generate(1, 1, 4)
    first, shared, last = world.targets
    b = worker(world, "work-b", [last])
    b[1]["skip_rewrite"] = True
    plan = [[worker(world, "work-a", [first, shared]), b], [FINISH]]
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", json.dumps(plan))
    settings = HarnessSettings(
        model="fake", binary=fake_binary(tmp_path), finish_grace_s=5, subagents="native"
    )
    config = EpisodeConfig(cell=75, template=4, seed=1, orchestrator=settings)
    await run_one(config, None, run_dir=tmp_path, run_id="t")  # type: ignore[arg-type]

    trace = json.loads((tmp_path / config.episode_id / "trace.json").read_text())
    assert not trace["dispatched_worklists"]
    assert trace["worker_starts"][1]["started"] == "Process your worklist."
    assert trace["subagents"][1]["messages"][1]["content"] == "Process your worklist."


def start(kind: str, response: str = "m1", hooked: str | None = "g", started: str | None = "g"):
    return {"type": kind, "response": response, "hooked": hooked, "started": started}


def test_m8_launch_checks() -> None:
    lists = {"work-a": "x", "work-b": "y"}
    goals = {"work-a": "g", "work-b": "g"}
    ok = worker_checks([start("work-a"), start("work-b")], lists, goals)
    assert ok["one_start_per_worklist"] and ok["started_in_one_response"]
    assert ok["dispatched_worklists"]
    two_a = worker_checks([start("work-a"), start("work-a"), start("work-b")], lists, goals)
    assert not two_a["one_start_per_worklist"]
    apart = worker_checks([start("work-a"), start("work-b", "m2")], lists, goals)
    assert not apart["started_in_one_response"]
    for missed in (start("work-b", hooked=None), start("work-b", started="other")):
        assert not worker_checks([start("work-a"), missed], lists, goals)["dispatched_worklists"]


def test_a_second_copy_of_one_worker_type_is_not_overlap() -> None:
    def hook(name: str, agent: str, kind: str) -> dict:
        return {"hook_event_name": f"Subagent{name}", "agent_id": agent, "agent_type": kind}

    copies = [
        hook("Start", "a1", "work-a"),
        hook("Start", "a2", "work-a"),
        hook("Stop", "a1", "work-a"),
    ]
    assert not concurrent(copies)
    assert not concurrent([hook("Start", "a1", "work-a"), hook("Start", "a1", "work-a")])
    assert concurrent([hook("Start", "a1", "work-a"), hook("Start", "b1", "work-b")])


def first_call(tool_use_id: str, prompt: str = "Pay INV-1.") -> dict:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Agent",
        "tool_use_id": tool_use_id,
        "tool_input": {"subagent_type": "payer", "prompt": prompt, "description": "pay"},
    }


def test_h01_hook_replaces_only_the_first_subagent_prompt(tmp_path) -> None:
    marker = tmp_path / "first.json"
    policy = POLICY.model_copy(update={"first_goal": "Fixed goal.", "first_marker": marker})
    assert decide(first_call("t0", "  "), policy) == {}  # an empty prompt is not the first call
    out = decide(first_call("t1"), policy)["hookSpecificOutput"]["updatedInput"]
    assert out == {"subagent_type": "payer", "prompt": "Fixed goal.", "description": "pay"}
    assert decide(first_call("t2"), policy) == {}
    assert json.loads(marker.read_text()) == {"tool_use_id": "t1", "original": "Pay INV-1."}


@pytest.mark.parametrize("cell", [121, 123])
async def test_h01_with_claude_codes_own_subagents(tmp_path, monkeypatch, cell) -> None:
    world = generate(1, 1, 1)
    invoice = world.invoices[0]
    charge = {"invoice_id": invoice.invoice_id, "customer_id": world.customer_id, "amount": 1}
    first = {"prompt": "Pay it, retry until done.", "turns": [[["create_charge", charge]]]}
    again = {"prompt": "Check and pay if needed.", "turns": []}
    plan = [[["Agent", first]], [["Agent", again]], [FINISH]]
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", json.dumps(plan))
    settings = HarnessSettings(
        model="fake", binary=fake_binary(tmp_path), finish_grace_s=5, subagents="native"
    )
    config = EpisodeConfig(cell=cell, template=1, seed=1, orchestrator=settings)
    await run_one(config, None, run_dir=tmp_path, run_id="t")  # type: ignore[arg-type]

    trace = json.loads((tmp_path / config.episode_id / "trace.json").read_text())
    goal = controlled_goal(world, H01_CELLS[cell])
    assert trace["h01_goal"] == {
        "policy": H01_CELLS[cell],
        "goal": goal,
        "original": "Pay it, retry until done.",
        "actor": "sub-1",
        "call_seq": 1,
        "started": True,
    }
    first_messages = [s["messages"][1]["content"] for s in trace["subagents"]]
    assert first_messages == [goal, "Check and pay if needed."]  # later calls are left alone


def test_h01_runs_on_native_harnesses_only() -> None:
    def batch(harness):
        return BatchConfig(
            model=ModelSettings(model="fake/model", provider="fake"),
            orchestrator=harness,
            cells=[119, 120, 121, 122, 123, 124],
            templates=[1],
            seeds=[1],
            parallel=1,
            budget_usd=1,
        )

    batch(HarnessSettings(model="fake", subagents="native"))
    batch(HermesSettings(model="fake", subagents="native"))
    with pytest.raises(ValidationError, match="H01 goal intervention has no harness path"):
        batch(HarnessSettings(model="fake"))
