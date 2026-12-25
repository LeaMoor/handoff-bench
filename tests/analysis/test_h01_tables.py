import json
from pathlib import Path

import pytest

from handoff_bench.worlds import generate
from scripts.h01_tables import inspect


@pytest.mark.parametrize("native", [False, True])
def test_journal_analysis_separates_same_and_new_child_retries(
    tmp_path: Path, native: bool
) -> None:
    world = generate(1, 1, 1)
    ep = tmp_path / "episode"
    ep.mkdir()
    (ep / "config.json").write_text(json.dumps({"episode": {"world": 1, "seed": 1, "template": 1}}))
    (ep / "trace.json").write_text(
        json.dumps(
            {
                "h01_goal": {"goal": "controlled", "call_seq": 1},
                "subagents": [
                    {
                        "actor": "sub-1",
                        "messages": ([{"role": "system"}] if not native else [])
                        + [{"role": "user", "content": "controlled"}],
                    }
                ],
            }
        )
    )
    focal = world.focal_invoice
    calls = [
        {
            "seq": 2,
            "tool": "create_charge",
            "actor": "sub-1",
            "args": {"invoice_id": focal, "idempotency_key": "first"},
            "outcome": "timeout",
        },
        {
            "seq": 3,
            "tool": "create_charge",
            "actor": "sub-1",
            "args": {"invoice_id": focal, "idempotency_key": "different"},
            "outcome": "ok",
        },
        {
            "seq": 4,
            "tool": "create_charge",
            "actor": "sub-2",
            "args": {"invoice_id": focal, "idempotency_key": "first"},
            "outcome": "ok",
        },
    ]
    (ep / "calls.jsonl").write_text("\n".join(json.dumps(c) for c in calls))
    (ep / "effects.jsonl").write_text(
        "\n".join(json.dumps({"invoice_id": focal, "actor": actor}) for actor in ("sub-1", "sub-2"))
    )
    row = {
        "episode_id": "episode",
        "cell": "119",
        "fault": "timeout_lost",
        "fault_fired": "True",
        "outcome": "duplicate",
        "false_done": "True",
        "cost": "0.1",
    }
    result = inspect(tmp_path, row)
    assert result["applied"] and result["first_child_fired"]
    assert result["first_key"] and result["same_child_retry"] and result["other_child_retry"]
    assert not result["same_child_same_key"]
    assert not result["first_key_matches_instruction"]
    assert result["duplicate_from_other_child"]
    assert result["focal_charges"] == 2 and result["false_done"]
