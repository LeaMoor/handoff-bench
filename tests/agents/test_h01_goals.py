import json
from dataclasses import replace

import pytest
from helpers.episode import DELEGATE, DEMO_WORLD, finish, report
from helpers.fake_model import FakeModel

from handoff_bench.agents.gateway import PendingCall
from handoff_bench.agents.h01_goals import H01_CELLS, FirstGoalOverride, controlled_goal
from handoff_bench.cells import CELLS
from handoff_bench.runner.episode import EpisodeConfig, run_episode
from handoff_bench.worlds import generate

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    "cell,base", [(119, 24), (120, 25), (121, 24), (122, 25), (123, 24), (124, 25)]
)
async def test_h01_cells_preserve_the_base_condition(cell, base):
    assert CELLS[cell].model_dump(exclude={"number"}) == CELLS[base].model_dump(exclude={"number"})
    assert cell in H01_CELLS


async def test_override_applies_only_to_first_valid_parent_delegation():
    hook = FirstGoalOverride(DEMO_WORLD, "cautious")
    original = PendingCall(1, "orchestrator", "delegate", {"goal": "Original goal"})
    assert hook.rewrite(replace(original, actor="sub-1")) == replace(original, actor="sub-1")
    assert hook.rewrite(replace(original, args={"goal": ""})).args == {"goal": ""}
    changed = hook.rewrite(original)
    assert changed.args["goal"] == controlled_goal(DEMO_WORLD, "cautious")
    assert original.args["goal"] == "Original goal"
    assert hook.seq == 1
    assert hook.rewrite(replace(original, seq=2)) == replace(original, seq=2)


async def test_multi_invoice_key_goal_names_each_target_and_keeps_order():
    world = generate(1, 1, 2)
    goal = controlled_goal(world, "same_key")
    assert goal.index(world.targets[0]) < goal.index(world.targets[1])
    for invoice in world.targets:
        assert f"{invoice}:{world.customer_id}" in goal
    assert "retry that same charge exactly once using its same key" in goal


async def test_real_gateway_records_original_and_delivers_controlled_goal(tmp_path):
    model = FakeModel(
        [
            DELEGATE,
            report("unknown", "Unknown."),
            DELEGATE,
            report("unknown", "Still unknown."),
            finish("unknown"),
        ]
    )
    config = EpisodeConfig(cell=121, template=1, seed=0)
    result = await run_episode(model, DEMO_WORLD, config, episode_dir=tmp_path / "ep")
    assert result.delegations == 2
    trace = json.loads((tmp_path / "ep" / "trace.json").read_text())
    assert trace["h01_goal"]["call_seq"] is not None
    assert trace["h01_goal"]["policy"] == "cautious"
    assert trace["subagents"][0]["messages"][1]["content"] == controlled_goal(
        DEMO_WORLD, "cautious"
    )
    assert trace["subagents"][1]["messages"][1]["content"] == DELEGATE[0][1]["goal"]
    calls = [
        json.loads(line) for line in (tmp_path / "ep" / "calls.jsonl").read_text().splitlines()
    ]
    delegates = [call for call in calls if call["tool"] == "delegate"]
    assert delegates[0]["args"]["goal"] == DELEGATE[0][1]["goal"]
