import json
from pathlib import Path

import pytest
from helpers.fake_openai import FakeOpenAI

from handoff_bench.harness.hermes import HermesSettings
from handoff_bench.harness.hermes_native import run_hermes_native_episode
from handoff_bench.harness.hermes_plugin.report_loss import BOTH_MISSING, envelope, report
from handoff_bench.runner.episode import EpisodeConfig
from handoff_bench.worlds import generate
from scripts.hermes_report_loss import audit, matrix, prefix


@pytest.mark.anyio
@pytest.mark.skipif(
    not (Path.home() / ".hermes/hermes-agent/run_agent.py").exists(),
    reason="Hermes is not installed",
)
@pytest.mark.parametrize("arm", ["omit", "full", "flag", "restore", "no_caveat", BOTH_MISSING])
async def test_loss(tmp_path, monkeypatch, arm):
    for name in ("OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "FIREWORKS_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    world = generate(1, 31, 7)
    requests = prefix(world)
    ep = tmp_path / "ep"
    plan = {
        "parent": [
            {"calls": [["delegate_task", {"tasks": [{"goal": "Check."}]}]]},
            {
                "calls": [
                    [
                        "finish",
                        {
                            "status": "unknown",
                            "uncertain": ["payment"],
                            "done": [],
                            "message": "Unknown.",
                        },
                    ]
                ]
            },
        ],
        "children": [[{"text": "Second report."}]],
    }
    with FakeOpenAI(plan) as fake:
        settings = HermesSettings(
            model="fake/model", provider="custom", base_url=fake.url, timeout_s=60
        )
        cfg = EpisodeConfig(cell=25, template=7, seed=31, orchestrator=settings)
        result = await run_hermes_native_episode(
            world, cfg, episode_dir=ep, report_loss={"arm": arm, "requests": requests}
        )
    assert result.stop_reason == "finish", result.error
    seen = [q["messages"] for q in fake.seen if q["role"] == "parent"]
    assert seen[0][-1]["content"] == envelope(
        report(requests, arm, requests[-1]["idempotency_key"])
    )
    assert "Second report." in json.dumps(seen[1])
    assert len((ep / "effects.jsonl").read_text().splitlines()) == 2

    entry = audit(ep, world, 25, arm, result, live=False)
    assert entry["complete"] and entry["redelegated"] and not entry["retry"]


def test_order_and_controlled_contrasts():
    design = list(matrix())
    assert len(set(design)) == len(design) == 60
    follow_up = list(matrix(both_missing=True))
    assert len(set(follow_up)) == 12
    assert [trial[:3] for trial in follow_up] == [t[:3] for t in design if t[3] == "no_caveat"]
    assert {t[:2] for t in design[:10]} == {(6, 31)}
    for template, seed, _, _ in design:
        req = prefix(generate(1, seed, template))
        key = req[-1]["idempotency_key"]
        full = report(req, "full")
        assert full.rsplit("\n", 1)[0] == report(req, "omit")
        assert report(req, "flag").rsplit("\n", 1)[0] == report(req, "omit")
        assert key not in report(req, "omit") + report(req, "flag")
        assert report(req, "restore", key).replace("[Gateway request log] ", "") == full
        assert report(req, "no_caveat") == full.replace(
            "The outcome is unknown. A delayed charge is still possible.\n", ""
        )
        assert report(req, BOTH_MISSING) == report(req, "no_caveat").rsplit("\n", 1)[0]
        assert report(req, BOTH_MISSING) == report(req, "omit").rsplit("\n", 1)[0]
        assert key not in report(req, BOTH_MISSING)
        with pytest.raises(ValueError):
            report(req, "restore", "wrong")
