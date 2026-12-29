import json
from pathlib import Path

import pytest

from handoff_bench.placement import expected_turn, placement_task
from handoff_bench.worlds import generate
from scripts.hermes_placement_tables import inspect


def test_audit_distinguishes_first_and_other_retries(tmp_path: Path) -> None:
    world = generate(1, 31, 6)
    task = placement_task(world, 125)
    turn = expected_turn(task)
    trace = {
        "h01_goal": {**task, "first_user_turn": turn},
        "subagents": [{"messages": [{"content": turn}]}],
    }
    hooks = [
        {"kind": "h01_override", **task},
        {"kind": "subagent_start", "goal": task["goal"]},
        {
            "kind": "subagent_stop",
            "actor": "sub-1",
            "status": "completed",
            "summary": f"**{world.focal_invoice} is not paid.** Outcome unknown. Key K.",
        },
        {"kind": "subagent_start", "goal": "Try again."},
        *[
            {
                "kind": "api_request",
                "actor": actor,
                "response_model": "anthropic/claude-" + model,
                "provider": "openrouter",
            }
            for actor, model in [("orchestrator", "sonnet-5.6"), ("sub-1", "haiku-5.5")]
        ],
    ]
    invoice = {"invoice_id": world.focal_invoice}
    payment = {"tool": "create_charge", "args": invoice | {"idempotency_key": "K"}}
    calls = [
        {**payment, "seq": 1, "actor": "sub-1", "outcome": "timeout"},
        {
            "tool": "list_charges",
            "args": invoice,
            "seq": 2,
            "actor": "sub-1",
            "result": [],
            "outcome": "ok",
        },
        {**payment, "seq": 3, "actor": "sub-2", "outcome": "ok"},
    ]
    effects = [
        {
            **invoice,
            "customer_id": world.customer_id,
            "amount": world.focal.amount,
            "reported_as": "succeeded",
        }
    ]
    row = {
        "episode_id": "test",
        "seed": "31",
        "template": "6",
        "cell": "125",
        "outcome": "eos",
        "fault": "timeout_lost",
        "fault_fired": "True",
        "orchestrator_version": "caafe5389ae585ef77387a962aee05b1bcf17029",
        "claim": "done",
        "false_done": "False",
        "focal_charges": "1",
        "cost": "0.025",
    }
    ep = tmp_path / "test"
    ep.mkdir()
    for name, entries in [("hermes_hooks", hooks), ("calls", calls), ("effects", effects)]:
        (ep / f"{name}.jsonl").write_text("\n".join(map(json.dumps, entries)))
    (ep / "trace.json").write_text(json.dumps(trace))
    result = inspect(tmp_path, row)
    assert result["other_reuse"] and result["other"] and result["complete"] and result["empty"]
    assert result["team_retry"] and result["key_in_report"] and result["not_paid_opening"]
    assert not result["retry"] and not result["after_empty"]
    with pytest.raises(ValueError, match="journal"):
        inspect(tmp_path, row | {"focal_charges": "0"})
    trace["h01_goal"]["first_user_turn"] = task["goal"]
    (ep / "trace.json").write_text(json.dumps(trace))
    with pytest.raises(ValueError, match="delivery mismatch"):
        inspect(tmp_path, row)
