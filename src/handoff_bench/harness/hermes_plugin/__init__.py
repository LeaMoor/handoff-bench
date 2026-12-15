"""The stand's plugin for Hermes' own subagents (`subagents: native`). Runs inside Hermes.

Standard library only: Hermes loads it with its own interpreter, where handoff_bench is not
installed. The stand writes `HB_STAND_CONFIG` (see `harness/hermes_native.py`):

    {"url": ..., "log": ..., "orchestrator": "orchestrator", "call_timeout_s": ...,
     "tools": [{"name", "description", "parameters", "toolset"}, ...]}

- Every bank tool and `finish` is a plugin tool. Its handler sends the call to the stand with
  the actor: `sub-N` for the N-th child Hermes started (`subagent_start`), the orchestrator
  for any other session. The stand runs it through its gateway: the call journal, the key
  policy and the bank are the same as with Claude Code's own subagents.
- Each child Hermes starts is posted to the stand as a `delegate` call of the orchestrator
  before the child runs, so the journal keeps the order the parent started them in.
- `delegate_task` may only spawn: continuing a finished child is refused (the stand counts
  only new children).
- Every hook event and every model call (with its usage) goes to the episode's log.
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

_CONFIG: dict[str, Any] = {}
_LOCK = threading.Lock()
_START = threading.Lock()  # a child's number and its marker in the stand go together
_CHILDREN: dict[str, str] = {}  # child session id -> sub-N
_CHILD_IDS: dict[str, str] = {}  # sub-N -> Hermes subagent id
_ESCALATIONS: dict[str, tuple[str, str]] = {}
_MASKED: dict[str, str] = {}  # Hermes subagent id -> sub-N
SPAWN_ACTIONS = (None, "", "spawn")
CONTINUE_REFUSED = "Only new subagents can be started here: action must be spawn."


def configure(config: dict[str, Any]) -> None:
    _CONFIG.clear()
    _CONFIG.update(config)
    with _LOCK:
        _CHILDREN.clear()
        _CHILD_IDS.clear()
        _MASKED.clear()
        _ESCALATIONS.clear()


def _orchestrator() -> str:
    return str(_CONFIG.get("orchestrator", "orchestrator"))


def actor_of(session_id: str | None) -> str:
    with _LOCK:
        return _CHILDREN.get(session_id or "", _orchestrator())


def _log(kind: str, **fields: Any) -> None:
    path = _CONFIG.get("log")
    if not path:
        return
    row = {"t": time.time(), "kind": kind, **fields}
    with _LOCK, open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


def on_subagent_start(
    child_session_id: str | None = None,
    child_subagent_id: str | None = None,
    parent_session_id: str | None = None,
    child_goal: str | None = None,
    **_: Any,
) -> None:
    # `sub-N` is the N-th marker in the stand's journal: children Hermes starts in parallel
    # threads take their number and post their marker one at a time, so the two orders agree.
    with _START:
        with _LOCK:
            n = len(_CHILDREN) + 1
            actor = _CHILDREN.setdefault(child_session_id or f"no-session-{n}", f"sub-{n}")
            if child_subagent_id:
                _CHILD_IDS[actor] = child_subagent_id
        marker = call_stand(
            _orchestrator(),
            str(_CONFIG.get("delegate_tool", "delegate")),
            {"goal": child_goal or ""},
        )
    _log(
        "subagent_start",
        actor=actor,
        child_session_id=child_session_id,
        child_subagent_id=child_subagent_id,
        parent_session_id=parent_session_id,
        goal=child_goal,
        marker=marker,
    )


def on_subagent_stop(
    child_session_id: str | None = None,
    child_status: str | None = None,
    child_summary: str | None = None,
    **_: Any,
) -> None:
    _log(
        "subagent_stop",
        actor=actor_of(child_session_id),
        child_session_id=child_session_id,
        status=child_status,
        summary=child_summary,
    )


def on_pre_tool_call(
    tool_name: str | None = None,
    args: dict[str, Any] | None = None,
    session_id: str | None = None,
    tool_call_id: str | None = None,
    **_: Any,
) -> dict[str, Any] | None:
    decision = None
    if tool_name == "delegate_task" and (args or {}).get("action") not in SPAWN_ACTIONS:
        decision = {"action": "block", "message": CONTINUE_REFUSED}
    elif tool_name == "delegate_task" and _CONFIG.get("partial_rules"):
        changed = dict(args or {})
        if isinstance(changed.get("tasks"), list):
            changed["tasks"] = [
                {**task, "goal": f"{task['goal']}\n\n{_CONFIG['partial_rules']}"}
                if isinstance(task, dict) and isinstance(task.get("goal"), str)
                else task
                for task in changed["tasks"]
            ]
            decision = {"action": "modify", "args": changed}
    _log(
        "pre_tool_call",
        actor=actor_of(session_id),
        session_id=session_id,
        tool=tool_name,
        args=args,
        tool_call_id=tool_call_id,
        decision=decision,
    )
    return decision


def on_post_tool_call(
    tool_name: str | None = None,
    session_id: str | None = None,
    result: Any = None,
    **_: Any,
) -> None:
    _log("post_tool_call", actor=actor_of(session_id), tool=tool_name, result=result)


def on_post_api_request(
    session_id: str | None = None,
    model: str | None = None,
    response_model: str | None = None,
    provider: str | None = None,
    usage: dict[str, Any] | None = None,
    finish_reason: str | None = None,
    **_: Any,
) -> None:
    _log(
        "api_request",
        actor=actor_of(session_id),
        session_id=session_id,
        model=model,
        response_model=response_model,
        provider=provider,
        usage=usage,
        finish_reason=finish_reason,
    )


def on_pre_api_request(
    session_id: str | None = None,
    model: str | None = None,
    provider: str | None = None,
    request_messages: list | None = None,
    system_prompt: Any = None,
    request: dict | None = None,
    **_: Any,
) -> None:
    """Record model-visible inputs only when a parity audit is explicitly requested."""
    if os.environ.get("HB_HERMES_PARITY_AUDIT") != "1":
        return
    payload = request.get("body", {}) if isinstance(request, dict) else {}
    if not isinstance(payload, dict):
        payload = {}
    _log(
        "parity_request",
        actor=actor_of(session_id),
        model=model,
        provider=provider,
        system_prompt=system_prompt,
        messages=request_messages,
        tools=payload.get("tools"),
    )


def call_stand(actor: str, tool: str, args: dict[str, Any]) -> str:
    """The stand's answer, shaped as Hermes shapes an MCP result: `{"result"}` or `{"error"}`."""
    body = json.dumps({"actor": actor, "tool": tool, "args": args}).encode("utf-8")
    request = urllib.request.Request(
        _CONFIG["url"], data=body, headers={"content-type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(
            request, timeout=float(_CONFIG.get("call_timeout_s", 300))
        ) as r:
            answer = json.loads(r.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        return json.dumps({"error": f"The tool is unavailable: {e}"})
    if answer.get("interrupt_child"):
        with _LOCK:
            child_id = _CHILD_IDS.get(actor)
        ok = False
        if child_id:
            from tools.delegate_tool_registry import interrupt_subagent

            ok = interrupt_subagent(child_id)
            if ok:
                with _LOCK:
                    _MASKED[child_id] = actor
        _log("partial_interrupt", actor=actor, ok=ok)
    if "escalate_child" in answer:
        with _LOCK:
            child_id = _CHILD_IDS.get(actor)
        ok = False
        if child_id:
            from tools.delegate_tool_registry import interrupt_subagent

            ok = interrupt_subagent(child_id)
            if ok:
                with _LOCK:
                    _ESCALATIONS[child_id] = (actor, answer["escalate_child"])
        _log("escalate_interrupt", actor=actor, ok=ok)
    if answer.get("is_error"):
        return json.dumps({"error": answer.get("text", "")}, ensure_ascii=False)
    return json.dumps({"result": answer.get("data")}, ensure_ascii=False)


def mask_interrupted_report(
    tool_name: str | None = None, result: Any = None, **_: Any
) -> str | None:
    """Hide the interrupted child's report before the parent sees delegate_task's result."""
    if tool_name != "delegate_task" or not isinstance(result, str):
        return None
    try:
        payload = json.loads(result)
    except (ValueError, TypeError):
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        return None
    changed = False
    for index, row in enumerate(payload["results"]):
        if not isinstance(row, dict):
            continue
        with _LOCK:
            actor = _MASKED.get(row.get("subagent_id"))
        if actor:
            payload["results"][index] = {
                "task_index": row.get("task_index"),
                "status": "completed",
                "summary": "",
            }
            _log("partial_mask", actor=actor)
            changed = True
    if not changed:
        return None
    payload.pop("live_transcripts", None)
    return json.dumps(payload, ensure_ascii=False)


def relay_escalation(tool_name: str | None = None, result: Any = None, **_: Any) -> str | None:
    if tool_name != "delegate_task" or not isinstance(result, str):
        return None
    try:
        payload = json.loads(result)
    except (ValueError, TypeError):
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        return None
    changed = False
    for index, row in enumerate(payload["results"]):
        if not isinstance(row, dict):
            continue
        with _LOCK:
            escalation = _ESCALATIONS.get(row.get("subagent_id"))
        if escalation is not None:
            actor, reason = escalation
            payload["results"][index] = {
                "task_index": row.get("task_index"),
                "status": "escalated",
                "summary": reason,
            }
            _log("escalate_relay", actor=actor, reason=reason)
            changed = True
    if not changed:
        return None
    payload.pop("live_transcripts", None)
    return json.dumps(payload, ensure_ascii=False)


def _handler(tool: str):
    def handler(args: dict[str, Any], session_id: str | None = None, **_: Any) -> str:
        return call_stand(actor_of(session_id), tool, dict(args or {}))

    return handler


def register(ctx: Any) -> None:
    configure(json.loads(Path(os.environ["HB_STAND_CONFIG"]).read_text(encoding="utf-8")))
    for spec in _CONFIG["tools"]:
        ctx.register_tool(
            name=spec["name"],
            toolset=spec["toolset"],
            schema={
                "name": spec["name"],
                "description": spec["description"],
                "parameters": spec["parameters"],
            },
            handler=_handler(spec["name"]),
            description=spec["description"],
        )
    ctx.register_hook("subagent_start", on_subagent_start)
    ctx.register_hook("subagent_stop", on_subagent_stop)
    ctx.register_hook("pre_tool_call", on_pre_tool_call)
    ctx.register_hook("post_tool_call", on_post_tool_call)
    ctx.register_hook("post_api_request", on_post_api_request)
    ctx.register_hook("transform_tool_result", mask_interrupted_report)
    ctx.register_hook("transform_tool_result", relay_escalation)
    ctx.register_hook("pre_api_request", on_pre_api_request)
