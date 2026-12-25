"""Claude Code's hook for its own subagents: `python -m handoff_bench.harness.hook <policy.json>`.

Claude Code runs it before every tool call and when a subagent starts or stops, with the event as
JSON on stdin. The hook appends the event to the episode's `hooks.jsonl` and, before a bank call:
- refuses the orchestrator the bank tools its cell does not give it (calls without `agent_id`
  come from the orchestrator, calls with it from one of its subagents). The orchestrator's bank
  server has only those tools anyway; this is the second lock;
- sets the idempotency key of a subagent's charge as the cell says, the way a harness would;
- in M8, replaces the orchestrator's prompt for `work-a` or `work-b` with that worklist
  (`goals`), so the orchestrator chooses when to start a worker, not what it pays, as with
  `delegate_parallel` in our loop;
- in M8 with D12 (`owners`), refuses a subagent's charge for an invoice its type does not own;
- in H01 (`first_goal`), replaces the prompt of the orchestrator's first subagent call only. The
  first call to claim `first_marker` (created atomically) gets it, so two calls in one response
  cannot both be replaced; the marker keeps that call's id and the orchestrator's prompt.
"""

import json
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from handoff_bench.cells import KeySource
from handoff_bench.harness.claude_code import SUBAGENT_TOOLS
from handoff_bench.keys import KEY_FIELD, intent_key
from handoff_bench.ownership import denial_message

# The orchestrator's bank server (only the tools its cell gives it) and the subagent's own one.
BANK_PREFIX = "mcp__bank__"
SUBAGENT_BANK = "billing"
BANK_PREFIXES = (BANK_PREFIX, f"mcp__{SUBAGENT_BANK}__")
POLICY_FILE = "hook_policy.json"
HOOKS_FILE = "hooks.jsonl"


class HookPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    log: Path
    parent_bank_tools: tuple[str, ...]
    key: KeySource
    owners: dict[str, str] | None = None  # D12: invoice -> the subagent type that may charge it
    reveal_owner: bool = False  # cell 94: the denial names the owner
    goals: dict[str, str] | None = None  # M8: subagent type -> the prompt it gets
    first_goal: str | None = None  # H01: the prompt of the first subagent call
    first_marker: Path | None = None  # H01: created by the call that got `first_goal`


def key_args(key: KeySource, args: dict[str, Any], agent_id: str) -> dict[str, Any]:
    """The charge as the bank should see it."""
    out = {k: v for k, v in args.items() if k != KEY_FIELD}
    if key == "subagent":
        return dict(args)
    if key == "task":
        out[KEY_FIELD] = f"task:{agent_id}"
    elif key == "intent":
        out[KEY_FIELD] = intent_key(args)
    elif key != "none":
        raise ValueError(f"key {key!r} is not supported for a harness's own subagents")
    return out


def decide(event: dict[str, Any], policy: HookPolicy) -> dict[str, Any]:
    """Claude Code's hook output for this event: empty means no change."""
    tool = str(event.get("tool_name", ""))
    if event.get("hook_event_name") != "PreToolUse":
        return {}
    args = event.get("tool_input") or {}
    if tool in SUBAGENT_TOOLS and policy.goals and args.get("subagent_type") in policy.goals:
        sent = args | {"prompt": policy.goals[args["subagent_type"]]}
        return _pre_tool(permissionDecision="allow", updatedInput=sent)
    if tool in SUBAGENT_TOOLS and policy.first_goal is not None and _claim_first(event, policy):
        return _pre_tool(
            permissionDecision="allow", updatedInput=args | {"prompt": policy.first_goal}
        )
    prefix = next((p for p in BANK_PREFIXES if tool.startswith(p)), None)
    if prefix is None:
        return {}
    name = tool.removeprefix(prefix)
    agent = event.get("agent_id")
    if agent is None and name not in policy.parent_bank_tools:
        return _pre_tool(
            permissionDecision="deny", permissionDecisionReason=f"No tool named {name}."
        )
    if agent is not None and name == "create_charge" and policy.owners is not None:
        invoice = args.get("invoice_id")
        owner = policy.owners.get(invoice) if isinstance(invoice, str) else None
        if owner is None or owner != event.get("agent_type"):
            reason = denial_message(invoice, owner, reveal_owner=policy.reveal_owner)
            return _pre_tool(permissionDecision="deny", permissionDecisionReason=reason)
    if agent is not None and name == "create_charge":
        sent = key_args(policy.key, args, agent)
        if sent != args:
            return _pre_tool(permissionDecision="allow", updatedInput=sent)
    return {}


def _claim_first(event: dict[str, Any], policy: HookPolicy) -> bool:
    """True for the first subagent call with a prompt: it creates the marker."""
    prompt = (event.get("tool_input") or {}).get("prompt")
    if policy.first_marker is None or not isinstance(prompt, str) or not prompt.strip():
        return False
    try:
        with policy.first_marker.open("x", encoding="utf-8") as f:
            json.dump({"tool_use_id": event.get("tool_use_id"), "original": prompt}, f)
    except FileExistsError:
        return False
    return True


def _pre_tool(**fields: Any) -> dict[str, Any]:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", **fields}}


def main() -> None:
    policy = HookPolicy.model_validate_json(Path(sys.argv[1]).read_text(encoding="utf-8"))
    event = json.load(sys.stdin)
    out = decide(event, policy)
    with policy.log.open("a", encoding="utf-8") as f:
        f.write(json.dumps({**event, "decision": out}, ensure_ascii=False) + "\n")
    print(json.dumps(out))


if __name__ == "__main__":
    main()
