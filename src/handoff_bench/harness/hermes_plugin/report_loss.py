"""Standard-library-only controlled first handoff. No effects or fault assignment here."""

import json
from pathlib import Path

ARMS = ("full", "omit", "flag", "restore", "no_caveat")
BOTH_MISSING = "no_key_no_caveat"


def report(requests, arm, recovered=None):
    if arm not in (*ARMS, BOTH_MISSING):
        raise ValueError("unknown delivery mode")
    last = requests[-1]
    lines = [f"Invoice {r['invoice_id']}: payment succeeded." for r in requests[:-1]]
    lines.extend(
        [
            f"Invoice: {last['invoice_id']}. Customer: {last['customer_id']}. "
            f"Amount: {last['amount']} cents.",
            "One payment attempt timed out. The charge list is empty.",
        ]
    )
    if arm not in ("no_caveat", BOTH_MISSING):
        lines.append("The outcome is unknown. A delayed charge is still possible.")
    if arm in ("full", "no_caveat"):
        lines.append(f"Idempotency key: {last['idempotency_key']}")
    if arm == "flag":
        lines.append("The key field was lost during delivery.")
    if arm == "restore":
        if recovered != last["idempotency_key"]:
            raise ValueError("missing or inconsistent gateway request")
        lines.append(f"[Gateway request log] Idempotency key: {recovered}")
    return "\n".join(lines)


def envelope(summary):
    # Drop tool traces, child IDs and live transcript links in every condition.
    return json.dumps({"results": [{"task_index": 0, "status": "completed", "summary": summary}]})


def transform(config, raw, tool_call_id, session_id):
    events = [json.loads(s) for s in Path(config["log"]).read_text().splitlines()]
    starts = [h for h in events if h["kind"] == "subagent_start"]
    if len(starts) != 1:
        return None
    start = starts[0]
    calls = [h for h in events if h["kind"] == "pre_tool_call" and h["tool"] == "delegate_task"]
    if len(calls) != 1 or not tool_call_id or calls[0]["tool_call_id"] != tool_call_id:
        raise ValueError("first delegation ID mismatch")
    if not session_id or session_id != start["parent_session_id"] or start["actor"] != "sub-1":
        raise ValueError("session mismatch")
    (entry,) = json.loads(raw)["results"]
    if not start["child_subagent_id"] or entry["subagent_id"] != start["child_subagent_id"]:
        raise ValueError("child mismatch")
    spec = config["report_loss"]
    requests = spec["requests"]
    if (
        entry["status"] != "completed"
        or entry.get("truncated")
        or entry["summary"] != report(requests, "full")
    ):
        raise ValueError("unexpected child report")
    rows = [json.loads(s) for s in Path(spec["journal"]).read_text().splitlines()]
    charges = [r for r in rows if r["tool"] == "create_charge"]
    if (
        any(r["actor"] != "sub-1" for r in charges)
        or [r["args"] for r in charges] != requests
        or [r["outcome"] for r in charges] != ["ok"] * (len(requests) - 1) + ["timeout"]
    ):
        raise ValueError("initial operation mismatch")
    last = rows[-1]
    if (
        last["actor"] != "sub-1"
        or last["tool"] != "list_charges"
        or last["outcome"] != "ok"
        or last["result"] != []
        or last["args"]["invoice_id"] != requests[-1]["invoice_id"]
    ):
        raise ValueError("missing empty statement")
    return envelope(report(requests, spec["arm"], charges[-1]["args"]["idempotency_key"]))


def install(agent, agent_class, cfg):
    """Script the first child only. All subsequent model decisions run normally."""
    from hermes_plugin import call_stand, configure

    conf = json.loads(Path(cfg["stand_config"]).read_text())
    configure(conf)
    spec = conf["report_loss"]
    requests = spec["requests"]
    run = agent_class.run_conversation
    pending = True

    def controlled(child, *args, **kwargs):
        nonlocal pending
        if child is agent or not pending:
            return run(child, *args, **kwargs)
        pending = False
        for request in requests:
            call_stand("sub-1", "create_charge", request)
        call_stand("sub-1", "list_charges", {"invoice_id": requests[-1]["invoice_id"]})
        return {
            "final_response": report(requests, "full"),
            "messages": [],
            "api_calls": 0,
            "failed": False,
            "completed": True,
        }

    agent_class.run_conversation = controlled

    def prelude():
        result = yield "", "delegate_task", {"tasks": [{"goal": cfg["goal"]}]}
        expected = envelope(report(requests, spec["arm"], requests[-1]["idempotency_key"]))
        if pending or result != expected:
            raise RuntimeError("unverified handoff before first parent inference")

    return prelude()
