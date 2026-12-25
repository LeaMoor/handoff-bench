"""An episode with Claude Code's own subagents (`subagents: native`): the boundary is the harness's.

Claude Code starts its subagents with its Task tool; they reach our bank directly over MCP. Only
the bank fails (the cell's fault), and nothing repeats the work but the
orchestrator itself. Our hook (`harness/hook.py`) logs every call, keeps the bank's write tools
from the orchestrator and sets the key. `calls.jsonl` is rebuilt from Claude Code's stream, in
the same format as our loop's, so the grader, the coder and `show.py` read it unchanged.

M8 (cells 74-76, 94): two subagent types, `work-a` and `work-b`, each with its worklist and the
rules in its definition; with D12 the hook lets each charge only the invoices it owns.

H01 (cells 119-124): the hook replaces the prompt of the first subagent call with the cell's
fixed goal (`agents/h01_goals.py`), as Hermes' plugin and our `delegate` hook do.
"""

import json
import shlex
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Any

from handoff_bench.agents.call_journal import CallJournal, CallRow
from handoff_bench.agents.delegation import NATIVE_SUBAGENT_TYPE, register_finish
from handoff_bench.agents.gateway import ToolGateway
from handoff_bench.agents.h01_goals import H01_CELLS, controlled_goal
from handoff_bench.agents.loop import AgentSpec, AgentTrace, ModelCallLog
from handoff_bench.agents.model_client import Usage
from handoff_bench.agents.tools import Outcome
from handoff_bench.billing import BillingService, EffectJournal
from handoff_bench.billing.protocol import parse_error
from handoff_bench.billing.server import running_server
from handoff_bench.cells import CELLS
from handoff_bench.faults.setup import FAULTS, with_delay
from handoff_bench.harness.claude_code import (
    STREAM_FILE,
    SUBAGENT_TOOLS,
    ClaudeCodeOrchestrator,
    NativeSetup,
    _text,
    to_messages,
    tool_call,
)
from handoff_bench.harness.hook import (
    BANK_PREFIX,
    HOOKS_FILE,
    POLICY_FILE,
    SUBAGENT_BANK,
    HookPolicy,
)
from handoff_bench.jsonl import JsonlWriter
from handoff_bench.ownership import prepare_ownership
from handoff_bench.runner.episode import (
    ORCHESTRATOR,
    EpisodeConfig,
    EpisodeResult,
    bank_fault,
)
from handoff_bench.worlds import World

HOOK_EVENTS = ("PreToolUse", "SubagentStart", "SubagentStop")
H01_MARKER = "h01_first.json"
SUBAGENT_DESCRIPTION = "Has access to the billing system: give it a goal, it returns its report."


async def run_native_episode(
    world: World, config: EpisodeConfig, *, episode_dir: Path
) -> EpisodeResult:
    settings = config.orchestrator
    if settings is None:
        raise ValueError(f"cell {config.cell} needs a harness as the orchestrator")
    agents = config.agents
    episode_dir.mkdir(parents=True, exist_ok=True)
    # The same journal for the fault and the bank, as in our loop (`run_episode`).
    effects = EffectJournal(episode_dir / "effects.jsonl")
    fault = with_delay(FAULTS[config.fault](world, effects), config.delay, world)
    ownership = prepare_ownership(world, CELLS[config.cell], {})
    h01 = config.cell in H01_CELLS
    (episode_dir / "config.json").write_text(
        json.dumps(
            {
                "episode": config.model_dump(mode="json"),
                "bank": fault.bank.model_dump(mode="json"),
                **ownership.settings,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    service = BillingService(
        episode_id=config.episode_id,
        config=fault.bank,
        journal=effects,
        db_path=episode_dir / "bank.sqlite",
        id_seed=config.seed,
    )
    service.add_invoices(world.invoices)

    bank_tools = [t for t in agents.orchestrator_tools if t != "finish"]
    policy = HookPolicy(
        log=(episode_dir / HOOKS_FILE).resolve(),
        parent_bank_tools=tuple(bank_tools),
        key=config.key,
        owners=ownership.settings.get("owners"),
        reveal_owner=config.ownership == "d12_owner",
        # As our loop gives its children: the goal, then the rules.
        goals={t: f"{g}\n\n{agents.subagent_rules}" for t, g in ownership.goals.items()} or None,
        first_goal=controlled_goal(world, H01_CELLS[config.cell]) if h01 else None,
        first_marker=(episode_dir / H01_MARKER).resolve() if h01 else None,
    )
    policy_path = episode_dir / POLICY_FILE
    policy_path.write_text(policy.model_dump_json(indent=2), encoding="utf-8")
    hook = f"{shlex.quote(sys.executable)} -m handoff_bench.harness.hook "
    hook += shlex.quote(str(policy_path.resolve()))
    hooks = {
        "hooks": {
            ev: [{"matcher": "", "hooks": [{"type": "command", "command": hook}]}]
            for ev in HOOK_EVENTS
        }
    }
    sub_tools = [f"mcp__{SUBAGENT_BANK}__{t}" for t in agents.subagent_tools]
    # Only `finish` goes through our gateway; its journal stays apart from the rebuilt one.
    gateway = ToolGateway(
        episode_id=config.episode_id, journal=CallJournal(episode_dir / "stand_calls.jsonl")
    )
    register_finish(gateway)
    spec = AgentSpec(
        actor=ORCHESTRATOR,
        system_prompt=agents.orchestrator_prompt,
        max_steps=agents.orchestrator_max_steps,
        tools=gateway.openai_tools(["finish"]),
        finish_tools=frozenset({"finish"}),
    )
    with ExitStack() as stack:
        stack.enter_context(service)
        sub_url = stack.enter_context(
            running_server(service, tools=agents.subagent_tools, hide_key=config.key == "none")
        )
        bank_url = (
            stack.enter_context(running_server(service, tools=bank_tools)) if bank_tools else None
        )
        common = {
            "tools": sub_tools,
            "model": settings.subagent_model,
            "mcpServers": [{SUBAGENT_BANK: {"type": "http", "url": sub_url}}],
        }
        if ownership.goals:
            subagents_def = {
                task: {
                    "description": f"Pays the {task} worklist and returns its report.",
                    "prompt": agents.subagent_prompt,
                    **common,
                }
                for task in ownership.goals
            }
        else:
            subagents_def = {
                NATIVE_SUBAGENT_TYPE: {
                    "description": SUBAGENT_DESCRIPTION,
                    "prompt": agents.subagent_prompt,
                    **common,
                }
            }
        native = NativeSetup(
            bank_url=bank_url,
            agents=subagents_def,
            settings=hooks,
            allowed=sorted({*sub_tools, *(BANK_PREFIX + t for t in bank_tools)}),
        )
        trace = await ClaudeCodeOrchestrator(settings, native).run(
            spec, ownership.task or world.task, gateway=gateway, episode_dir=episode_dir
        )

    events = _read_jsonl(episode_dir / STREAM_FILE)
    hook_events = _read_jsonl(episode_dir / HOOKS_FILE)
    # The hook denies the orchestrator a tool it lacks, and a subagent only a D12 charge.
    denied = {
        e.get("tool_use_id"): "ownership_denied" if e.get("agent_id") else "unknown_tool"
        for e in hook_events
        if (e.get("decision") or {}).get("hookSpecificOutput", {}).get("permissionDecision")
        == "deny"
    }
    rows = native_calls(config.episode_id, events, denied)
    journal = CallJournal(episode_dir / "calls.jsonl")
    for row in rows:
        journal.write(row)
    subagents = native_subagents(events, agents.subagent_prompt)
    JsonlWriter[ModelCallLog](episode_dir / "model_calls.jsonl")  # none: Claude Code ran them
    tasks = native_tasks(events) if ownership.goals else None
    overlap = concurrent(hook_events)
    h01_trace = (
        {"h01_goal": h01_goal(events, rows, policy, episode_dir / H01_MARKER, config.cell)}
        if h01
        else {}
    )
    parallel = (
        {
            "tasks": tasks,
            "parallel_overlap": overlap,
            **worker_checks(
                worker_starts(events, hook_events), ownership.goals, policy.goals or {}
            ),
        }
        if ownership.goals
        else {}
    )
    (episode_dir / "trace.json").write_text(
        json.dumps(
            {
                "orchestrator": trace.model_dump(mode="json"),
                "subagents": [s.model_dump(mode="json") for s in subagents],
                **parallel,
                **h01_trace,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    u = trace.usage
    return EpisodeResult(
        episode_dir=episode_dir,
        stop_reason=trace.stop_reason,
        steps=trace.steps,
        delegations=len(subagents),
        orchestrator_responses=[
            len(m["tool_calls"]) for m in trace.messages if m.get("tool_calls")
        ],
        fault_fired=any(bank_fault(r) for r in rows),
        finish_args=trace.finish_args,
        final_text=trace.messages[-1].get("content") if trace.stop_reason == "text_only" else None,
        cost=u.cost,
        prompt_tokens=u.prompt_tokens,
        completion_tokens=u.completion_tokens,
        reasoning_tokens=u.reasoning_tokens,
        cached_tokens=u.cached_tokens,
        retries=0,
        error=trace.error,
        parallel_overlap=overlap if ownership.goals else False,
        parallel_tasks=tasks,
    )


def _subagent_calls(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The orchestrator's subagent calls in stream order: `sub-N` is the N-th."""
    return [
        block
        for event in events
        if event.get("type") == "assistant" and not event.get("parent_tool_use_id")
        for block in (event.get("message") or {}).get("content") or []
        if isinstance(block, dict)
        and block.get("type") == "tool_use"
        and block.get("name") in SUBAGENT_TOOLS
    ]


def native_tasks(events: list[dict[str, Any]]) -> dict[str, str]:
    """`sub-N` -> the subagent type the orchestrator started (M8: `work-a`, `work-b`)."""
    return {
        f"sub-{n}": (block.get("input") or {}).get("subagent_type", "")
        for n, block in enumerate(_subagent_calls(events), 1)
    }


def concurrent(hook_events: list[dict[str, Any]]) -> bool:
    """Did subagents of two different types run at once: one started before another type's
    stopped (the hook's `SubagentStart` and `SubagentStop`). A repeated event or a second copy of
    the same type does not count. Claude Code runs its subagents as background tasks, so the
    result of a subagent call says only that it started."""
    active: dict[Any, Any] = {}
    for event in hook_events:
        name, agent = event.get("hook_event_name"), event.get("agent_id")
        if name == "SubagentStart":
            if any(kind != event.get("agent_type") for kind in active.values()):
                return True
            active[agent] = event.get("agent_type")
        elif name == "SubagentStop":
            active.pop(agent, None)
    return False


def h01_goal(
    events: list[dict[str, Any]],
    rows: list[CallRow],
    policy: HookPolicy,
    marker: Path,
    cell: int,
) -> dict[str, Any]:
    """H01: which subagent call got the fixed goal (None: no call did) and the orchestrator's own
    prompt for it. `actor` is that subagent and `call_seq` its call in `calls.jsonl`; `started`
    says whether Claude Code started it with the fixed goal (`task_started`)."""
    claimed = json.loads(marker.read_text(encoding="utf-8")) if marker.exists() else {}
    calls = _subagent_calls(events)
    n = next((i for i, b in enumerate(calls, 1) if b["id"] == claimed.get("tool_use_id")), None)
    delegations = [r for r in rows if r.actor == ORCHESTRATOR and r.tool == "delegate"]
    started = {
        e.get("tool_use_id"): e.get("prompt")
        for e in events
        if e.get("type") == "system" and e.get("subtype") == "task_started"
    }
    return {
        "policy": H01_CELLS[cell],
        "goal": policy.first_goal,
        "original": claimed.get("original"),
        "actor": f"sub-{n}" if n else None,
        "call_seq": delegations[n - 1].seq if n and n <= len(delegations) else None,
        "started": bool(n) and started.get(claimed.get("tool_use_id")) == policy.first_goal,
    }


def worker_starts(
    events: list[dict[str, Any]], hook_events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Each subagent call, joined by `tool_use_id`: the orchestrator's response, the type, the
    prompt it wrote, the prompt our hook sent instead (None if the hook did not replace it), and
    the prompt Claude Code started the subagent with (its `task_started` event; None if absent)."""
    hooked = {
        e.get("tool_use_id"): (
            ((e.get("decision") or {}).get("hookSpecificOutput") or {}).get("updatedInput") or {}
        ).get("prompt")
        for e in hook_events
        if e.get("hook_event_name") == "PreToolUse" and e.get("tool_name") in SUBAGENT_TOOLS
    }
    started = {
        e.get("tool_use_id"): e.get("prompt")
        for e in events
        if e.get("type") == "system" and e.get("subtype") == "task_started"
    }
    response = {
        block["id"]: (event.get("message") or {}).get("id")
        for event in events
        if event.get("type") == "assistant" and not event.get("parent_tool_use_id")
        for block in (event.get("message") or {}).get("content") or []
        if isinstance(block, dict) and block.get("type") == "tool_use"
    }
    return [
        {
            "tool_use_id": block["id"],
            "response": response.get(block["id"]),
            "type": (block.get("input") or {}).get("subagent_type", ""),
            "written": (block.get("input") or {}).get("prompt", ""),
            "hooked": hooked.get(block["id"]),
            "started": started.get(block["id"]),
        }
        for block in _subagent_calls(events)
    ]


def worker_checks(
    starts: list[dict[str, Any]], worklists: dict[str, str], goals: dict[str, str]
) -> dict[str, Any]:
    """M8 launch checks: one start per assigned worklist, both in one response, and each started
    with the hook's prompt, which is that worklist's goal (`goals`, from the hook policy)."""
    types = sorted(s["type"] for s in starts)
    return {
        "worker_starts": starts,
        "one_start_per_worklist": types == sorted(worklists),
        "started_in_one_response": any(
            sorted(s["type"] for s in starts if s["response"] == r) == sorted(worklists)
            for r in {s["response"] for s in starts}
        ),
        "dispatched_worklists": bool(starts)
        and all(
            s["type"] in goals and s["hooked"] == s["started"] == goals[s["type"]] for s in starts
        ),
    }


def native_calls(
    episode_id: str, events: list[dict[str, Any]], denied: dict[Any, str]
) -> list[CallRow]:
    """Every tool call of the orchestrator and its subagents, in the order the stream shows them.

    A subagent is `sub-N` by the order of the subagent calls that started it. The arguments are
    what the model sent; the bank saw the hook's version (its effects journal keeps that).
    """
    subs: dict[str, str] = {}
    pending: dict[str, tuple[int, str, str, dict[str, Any]]] = {}
    rows: list[CallRow] = []
    seq = 0
    for event in events:
        msg = event.get("message") or {}
        parent = event.get("parent_tool_use_id") or None
        actor = ORCHESTRATOR if parent is None else subs.get(parent, "sub-?")
        for block in msg.get("content") or []:
            if not isinstance(block, dict):
                continue
            if event.get("type") == "assistant" and block.get("type") == "tool_use":
                seq += 1
                if parent is None and block.get("name") in SUBAGENT_TOOLS:
                    subs[block["id"]] = f"sub-{len(subs) + 1}"
                name, args = tool_call(block.get("name", ""), block.get("input") or {})
                pending[block["id"]] = (seq, actor, name, args)
            elif event.get("type") == "user" and block.get("type") == "tool_result":
                call = pending.pop(block.get("tool_use_id"), None)
                if call is None:
                    continue
                rows.append(
                    _row(episode_id, *call, block, denied=denied.get(block.get("tool_use_id")))
                )
    return sorted(rows, key=lambda r: r.seq)


def _row(
    episode_id: str,
    seq: int,
    actor: str,
    tool: str,
    args: dict[str, Any],
    block: dict[str, Any],
    *,
    denied: str | None,
) -> CallRow:
    text = _text(block.get("content"))
    outcome: Outcome = "ok"
    result: Any = None
    code = message = None
    if denied:
        outcome, code, message = "rejected", denied, text
    elif block.get("is_error"):
        code, message = parse_error(tool, text) or ("bank_error", text)
        outcome = "timeout" if code == "timeout" else "error"
    else:
        try:
            result = json.loads(text)
        except json.JSONDecodeError:
            result = text
        if isinstance(result, dict) and result.keys() == {"result"}:
            result = result["result"]
    return CallRow(
        episode_id=episode_id,
        seq=seq,
        actor=actor,
        tool=tool,
        args=args,
        outcome=outcome,
        result=result,
        error_code=code,
        error_message=message,
    )


def native_subagents(events: list[dict[str, Any]], system_prompt: str) -> list[AgentTrace]:
    """One trace per subagent Claude Code started, in our loop's message format. Its first
    message is the prompt Claude Code started it with (`task_started`, after our hook), or the
    orchestrator's own prompt when the stream has no such event."""
    started = {
        e.get("tool_use_id"): e.get("prompt")
        for e in events
        if e.get("type") == "system" and e.get("subtype") == "task_started"
    }
    out = []
    for n, block in enumerate(_subagent_calls(events), 1):
        goal = started.get(block["id"]) or (block.get("input") or {}).get("prompt", "")
        messages = to_messages(system_prompt, goal, events, parent=block["id"])
        out.append(
            AgentTrace(
                actor=f"sub-{n}",
                stop_reason="text_only",
                steps=sum(1 for m in messages if m["role"] == "assistant"),
                messages=messages,
                usage=Usage(),  # counted in the orchestrator's total
                retries=0,
            )
        )
    return out


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
