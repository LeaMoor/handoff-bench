from pathlib import Path

import pytest

from handoff_bench.cells import CELLS
from handoff_bench.harness import hermes_plugin as plugin
from handoff_bench.placement import PLACEMENT, RULES, expected_turn, placement_task
from handoff_bench.runner.batch import BatchConfig
from handoff_bench.worlds import generate


@pytest.mark.parametrize("seed", [31, 32, 33])
def test_complete_block(seed: int) -> None:
    config = BatchConfig.load(Path(f"configs/hermes/hermes-placement-s{seed}.yaml"))
    assert set(config.cells) == set(PLACEMENT)
    episodes = config.episodes("dry")
    assert len(episodes) == 8
    for ep in episodes:
        rule, field, base = PLACEMENT[ep.cell]
        assert ep.seed == seed and ep.template == 6
        assert CELLS[ep.cell] == CELLS[base].model_copy(update={"number": ep.cell})
        task = placement_task(generate(1, seed, 6), ep.cell)
        assert RULES[rule] in task[field]
        assert expected_turn(task).count(RULES[rule]) == 1
    for bad in ({"orchestrator": None}, {"templates": [1]}):
        with pytest.raises(ValueError, match="placement requires"):
            BatchConfig.model_validate(config.model_dump() | bad)


def test_plugin_overrides_both_fields_once(tmp_path: Path) -> None:
    plugin.configure(
        {"h01_goal": "pay", "placement_context": "check", "log": str(tmp_path / "log")}
    )
    args = {"tasks": [{"goal": "old", "context": "retry", "output_schema": {"type": "object"}}]}
    try:
        assert plugin.on_pre_tool_call("delegate_task", args, "parent") == {
            "action": "modify",
            "args": {"tasks": [{"goal": "pay", "context": "check"}]},
        }
        assert plugin.on_pre_tool_call("delegate_task", args, "parent") is None
        assert args["tasks"][0]["context"] == "retry"
    finally:
        plugin.configure({})
