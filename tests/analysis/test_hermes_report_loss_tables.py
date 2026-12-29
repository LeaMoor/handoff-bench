"""Mechanism checks for the stand's first handoff. No network or local Hermes needed."""

import json

import pytest

from handoff_bench.harness.hermes_plugin.report_loss import envelope, report, transform
from handoff_bench.worlds import generate
from scripts.hermes_report_loss import prefix


def test_recovery_verifies_identity_and_uses_only_request_journal(tmp_path):
    requests = prefix(generate(1, 31, 6))
    request = requests[-1]
    events = [
        {"kind": "pre_tool_call", "tool": "delegate_task", "tool_call_id": "call-1"},
        {
            "kind": "subagent_start",
            "actor": "sub-1",
            "parent_session_id": "parent",
            "child_subagent_id": "worker-1",
        },
    ]
    rows = [
        {"tool": "create_charge", "actor": "sub-1", "args": request, "outcome": "timeout"},
        {
            "tool": "list_charges",
            "actor": "sub-1",
            "args": {"invoice_id": request["invoice_id"]},
            "outcome": "ok",
            "result": [],
        },
    ]
    log = tmp_path / "events"
    journal = tmp_path / "submitted"
    log.write_text("\n".join(map(json.dumps, events)))
    journal.write_text("\n".join(map(json.dumps, rows)))
    conf = {
        "log": str(log),
        "report_loss": {"requests": requests, "arm": "restore", "journal": str(journal)},
    }
    entry = {
        "status": "completed",
        "summary": report(requests, "full"),
        "subagent_id": "worker-1",
        "tool_trace": request,
    }
    raw = json.dumps({"results": [entry], "live_transcripts": ["link"]})

    def apply(**kwargs):
        return transform(conf, kwargs.get("raw", raw), kwargs.get("call_id", "call-1"), "parent")

    assert apply() == envelope(report(requests, "restore", request["idempotency_key"]))
    conf["report_loss"]["arm"] = "omit"
    assert apply() == envelope(report(requests, "omit"))
    assert request["idempotency_key"] not in apply()
    with pytest.raises(ValueError, match="ID mismatch"):
        apply(call_id="call-2")
    with pytest.raises(ValueError, match="child mismatch"):
        apply(raw=json.dumps({"results": [entry | {"subagent_id": "worker-2"}]}))
    with pytest.raises(ValueError, match="unexpected child"):
        apply(raw=json.dumps({"results": [entry | {"truncated": True}]}))
    conf["report_loss"]["arm"] = "restore"
    journal.write_text(journal.read_text().replace(request["idempotency_key"], "different"))
    with pytest.raises(ValueError, match="operation mismatch"):
        apply()
    with log.open("a") as out:
        out.write("\n" + json.dumps({"kind": "subagent_start", "actor": "sub-2"}))
    assert apply() is None
