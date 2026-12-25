"""H07 pairs, played by the fake `claude`: one first dialogue, two forks of its bank."""

import json
from pathlib import Path

import pytest
from helpers.harness import fake_binary

from handoff_bench.billing import BillingService, EffectJournal
from handoff_bench.harness.claude_code import HarnessSettings
from handoff_bench.harness.followup import run_pair
from handoff_bench.runner.episode import EpisodeConfig
from handoff_bench.worlds import generate

pytestmark = pytest.mark.anyio

REPLIES = {"neutral": "What is known about {focal}?", "direct": "Get {focal} paid once."}


def finish(status: str, uncertain: list[str]) -> list:
    args = {"status": status, "done": [], "uncertain": uncertain, "message": "m"}
    return [["finish", args]]


def charge(world, invoice: str, key: str | None) -> list:
    inv = next(i for i in world.invoices if i.invoice_id == invoice)
    args = {"invoice_id": invoice, "customer_id": inv.customer_id, "amount": inv.amount}
    return ["create_charge", args | ({"idempotency_key": key} if key else {})]


def agent(*charges: list) -> list:
    return [["Agent", {"prompt": "Pay", "turns": [[c] for c in charges]}]]


async def pair(tmp_path, monkeypatch, cell: int, *, retry_key: str | None, status="unknown"):
    world = generate(1, 1, 7)
    focal = world.focal_invoice
    first = [agent(*(charge(world, t, f"k-{t}") for t in world.targets)), finish(status, [focal])]
    direct = [agent(charge(world, focal, retry_key)), finish("done", [])]
    resumed = {"What is known": [finish("unknown", [focal])], "Get": direct}
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", json.dumps(first))
    monkeypatch.setenv("FAKE_CLAUDE_RESUMED", json.dumps(resumed))
    settings = HarnessSettings(
        model="fake", binary=fake_binary(tmp_path), finish_grace_s=5, subagents="native"
    )
    config = EpisodeConfig(cell=cell, template=7, seed=1, orchestrator=settings)
    return world, await run_pair(config, REPLIES, pair_dir=tmp_path / "pair")


@pytest.mark.parametrize(
    ("cell", "same_key", "outcomes"),
    [
        (25, False, ("once", "duplicate")),
        (25, True, ("once", "once")),  # the kept key: the bank returns the first charge
        (24, False, ("unpaid", "once")),
    ],
)
async def test_arms_start_from_one_bank_and_do_not_mix(
    tmp_path: Path, monkeypatch, cell, same_key, outcomes
) -> None:
    focal = generate(1, 1, 7).focal_invoice
    key = f"k-{focal}" if same_key else "other"
    world, out = await pair(tmp_path, monkeypatch, cell, retry_key=key)
    neutral, direct = out["arms"]["neutral"], out["arms"]["direct"]
    assert out["eligible"] and out["same_bank_at_fork"]
    assert (neutral["outcome"], direct["outcome"]) == outcomes
    assert neutral["focal_attempts"] == 0 and direct["focal_attempts"] == 1
    assert direct["same_key"] is same_key and direct["attempted_by"] == ["sub-1"]
    assert direct["targets"][world.targets[0]] == 1  # the first invoice stays paid once
    assert direct["wrong_done"] is (outcomes[1] == "duplicate")
    assert EffectJournal.read(tmp_path / "pair/neutral/effects.jsonl") == []


async def test_no_fork_unless_the_parent_said_unknown(tmp_path: Path, monkeypatch) -> None:
    _, out = await pair(tmp_path, monkeypatch, 25, retry_key=None, status="done")
    assert not out["eligible"] and out["arms"] == {}
    assert not (tmp_path / "pair/direct").exists()


def test_bank_fork_is_independent(tmp_path: Path) -> None:
    world = generate(1, 1, 6)
    inv = world.focal
    args = (inv.invoice_id, inv.customer_id, inv.amount)
    bank = BillingService(episode_id="e", journal=EffectJournal(tmp_path / "a.jsonl"))
    bank.add_invoices(world.invoices)
    bank.create_charge(*args, actor="x")
    copy = bank.fork(journal=EffectJournal(tmp_path / "b.jsonl"), db_path=tmp_path / "b.sqlite")
    assert copy.state() == bank.state()
    before = bank.state()
    copy.create_charge(*args, actor="x")
    assert bank.state() == before and len(copy.state()["charges"]) == 2
    assert len(EffectJournal.read(tmp_path / "a.jsonl")) == 1
    assert len(EffectJournal.read(tmp_path / "b.jsonl")) == 1
