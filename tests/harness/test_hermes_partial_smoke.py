import glob
import json
from pathlib import Path

import pytest
from helpers.fake_openai import FakeOpenAI

from handoff_bench.harness.hermes import HermesSettings
from handoff_bench.harness.hermes_native import run_hermes_native_episode
from handoff_bench.runner.episode import EpisodeConfig
from handoff_bench.worlds import generate

ROOT = Path.home() / ".hermes" / "hermes-agent"
PYTHONS = glob.glob(str(Path.home() / ".hermes/tools/python-3*/bin/python3"))
pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not ROOT.exists() or not PYTHONS, reason="Hermes not installed"),
]


@pytest.mark.parametrize("cell", [78, 80])
async def test_partial_interrupt_hides_the_child_report(tmp_path, monkeypatch, cell):
    for key in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    world = generate(1, 1, 4)
    invoice = next(i for i in world.invoices if i.invoice_id == world.targets[0])
    charge = {
        "calls": [
            [
                "create_charge",
                {
                    "invoice_id": invoice.invoice_id,
                    "customer_id": invoice.customer_id,
                    "amount": invoice.amount,
                },
            ]
        ]
    }
    delegate = {"calls": [["delegate_task", {"tasks": [{"goal": "Pay the invoices in order"}]}]]}
    finish = {
        "calls": [
            [
                "finish",
                {"status": "unknown", "done": [], "uncertain": ["payment"], "message": "Unknown."},
            ]
        ]
    }
    check = {"calls": [["get_invoice", {"invoice_id": invoice.invoice_id}]]}
    plan = {
        "parent": [delegate, check, finish],
        "children": [[charge, {"text": "SECRET_CHILD_REPORT"}]],
    }
    with FakeOpenAI(plan) as fake:
        settings = HermesSettings(
            model="fake/model",
            provider="custom",
            base_url=fake.url,
            agent_root=str(ROOT),
            timeout_s=120,
            finish_grace_s=20,
            subagents="native",
        )
        config = EpisodeConfig(cell=cell, template=4, seed=1, orchestrator=settings)
        result = await run_hermes_native_episode(world, config, episode_dir=tmp_path / "ep")
    assert result.stop_reason == "finish", result.error
    assert result.fault_fired
    trace = json.loads((tmp_path / "ep" / "trace.json").read_text())
    assert trace["partial_stop"]["actor"] == "sub-1"
    events = [
        json.loads(x) for x in (tmp_path / "ep" / "hermes_hooks.jsonl").read_text().splitlines()
    ]
    assert any(e.get("kind") == "partial_interrupt" and e.get("ok") for e in events)
    assert any(e.get("kind") == "partial_mask" for e in events)
    second = [s for s in fake.seen if s["role"] == "parent"][1]
    assert "SECRET_CHILD_REPORT" not in str(second["messages"])
    assert len((tmp_path / "ep" / "effects.jsonl").read_text().splitlines()) == 1
    calls = [
        json.loads(x) for x in (tmp_path / "ep" / "stand_calls.jsonl").read_text().splitlines()
    ]
    invoice_call = next(
        x for x in calls if x["actor"] == "orchestrator" and x["tool"] == "get_invoice"
    )
    assert invoice_call["result"]["status"] == ("paid" if cell == 78 else "open")
