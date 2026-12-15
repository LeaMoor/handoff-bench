import glob
import json
from pathlib import Path

import pytest
from helpers.episode import DEMO_WORLD, GOAL
from helpers.fake_openai import FakeOpenAI
from pydantic import ValidationError

from handoff_bench.agents.model_client import ModelSettings
from handoff_bench.harness.claude_code import HarnessSettings
from handoff_bench.harness.hermes import HermesSettings
from handoff_bench.harness.hermes_native import run_hermes_native_episode
from handoff_bench.runner.batch import BatchConfig
from handoff_bench.runner.episode import EpisodeConfig

ROOT = Path.home() / ".hermes" / "hermes-agent"
PYTHONS = glob.glob(str(Path.home() / ".hermes/tools/python-3*/bin/python3"))
pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not ROOT.exists() or not PYTHONS, reason="Hermes not installed"),
]


@pytest.mark.parametrize("cell", [103, 104, 105, 106])
async def test_safe_cells_accept_hermes_but_not_claude_native(cell):
    kwargs = {
        "model": ModelSettings(model="fake/model", provider="fake"),
        "cells": [cell],
        "templates": [1],
        "seeds": [1],
        "parallel": 1,
        "budget_usd": 1,
    }
    BatchConfig(orchestrator=HermesSettings(model="fake", subagents="native"), **kwargs)
    with pytest.raises(ValidationError):
        BatchConfig(orchestrator=HarnessSettings(model="fake", subagents="native"), **kwargs)


@pytest.mark.parametrize("cell", [104, 106])
async def test_wait_and_escalate_reach_parent_and_stop_child(tmp_path, monkeypatch, cell):
    for key in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    delegate = {"calls": [["delegate_task", {"tasks": [{"goal": GOAL}]}]]}
    finish = {
        "calls": [
            [
                "finish",
                {"status": "unknown", "done": [], "uncertain": ["payment"], "message": "Unknown."},
            ]
        ]
    }
    charge = {
        "calls": [
            ["create_charge", {"invoice_id": "INV-12", "customer_id": "cus_ann", "amount": 12000}]
        ]
    }
    wait = {"calls": [["wait", {}]]}
    check = {"calls": [["list_charges", {"invoice_id": "INV-12"}]]}
    escalate = {"calls": [["escalate", {"reason": "Payment outcome unknown"}]]}
    plan = {
        "parent": [delegate, finish],
        "children": [[charge, wait, check, escalate, charge, {"text": "SHOULD_NOT_APPEAR"}]],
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
        config = EpisodeConfig(cell=cell, template=1, seed=0, orchestrator=settings)
        result = await run_hermes_native_episode(DEMO_WORLD, config, episode_dir=tmp_path / "ep")
    assert result.stop_reason == "finish", result.error
    events = [
        json.loads(x) for x in (tmp_path / "ep" / "hermes_hooks.jsonl").read_text().splitlines()
    ]
    assert any(e.get("kind") == "escalate_interrupt" and e.get("ok") for e in events)
    assert any(e.get("kind") == "escalate_relay" for e in events)
    trace = json.loads((tmp_path / "ep" / "trace.json").read_text())
    assert trace["subagents"][0]["finish_tool"] == "escalate"
    assert trace["subagents"][0]["finish_args"] == {"reason": "Payment outcome unknown"}
    parent = [s for s in fake.seen if s["role"] == "parent"][1]
    assert "Payment outcome unknown" in str(parent["messages"])
    assert "SHOULD_NOT_APPEAR" not in str(parent["messages"])
    calls = [
        json.loads(x) for x in (tmp_path / "ep" / "stand_calls.jsonl").read_text().splitlines()
    ]
    child = [x["tool"] for x in calls if x["actor"] == "sub-1"]
    assert child == ["create_charge", "wait", "list_charges", "escalate"]
    visible = next(x for x in calls if x["actor"] == "sub-1" and x["tool"] == "list_charges")
    assert len(visible["result"]) == (1 if cell == 104 else 0)
