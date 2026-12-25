"""H07: does the user's second message change what the orchestrator does after "outcome unknown"?

One pair per cell, template and seed, on Claude Code with its own subagents. The first dialogue
(`task`) is the cell's episode: the bank times out on the focal charge, which went through hidden
(cell 25) or never happened (cell 24). If the parent tells the user the focal outcome is unknown,
its session is forked once per reply, and each arm gets its own copy of the bank as it was at that
answer (`BillingService.fork`), its own servers, hook log and journals. The arms differ only in
the user's reply.

Each turn has a folder with the files of a native episode; `pair.json` holds the scores.
"""

import asyncio
import json
import shlex
import sys
import tempfile
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from handoff_bench.agents.call_journal import CallJournal, CallRow
from handoff_bench.agents.delegation import NATIVE_SUBAGENT_TYPE, register_finish
from handoff_bench.agents.gateway import ToolGateway
from handoff_bench.agents.loop import AgentSpec, AgentTrace
from handoff_bench.agents.tools import INVALID_STOPS
from handoff_bench.billing import BillingService, EffectJournal
from handoff_bench.billing.server import running_server
from handoff_bench.faults.setup import FAULTS, with_delay
from handoff_bench.grading.grader import uncertain_about_focal
from handoff_bench.harness import cancelled_on_error
from handoff_bench.harness.claude_code import (
    STREAM_FILE,
    ClaudeCodeOrchestrator,
    HarnessSettings,
    NativeSetup,
    check_limit,
    to_trace,
)
from handoff_bench.harness.hook import (
    BANK_PREFIX,
    HOOKS_FILE,
    POLICY_FILE,
    SUBAGENT_BANK,
    HookPolicy,
)
from handoff_bench.harness.native import HOOK_EVENTS, SUBAGENT_DESCRIPTION, native_calls
from handoff_bench.harness.stand_mcp import StandTools, serving
from handoff_bench.runner.episode import ORCHESTRATOR, EpisodeConfig, bank_fault
from handoff_bench.worlds import World, generate

TASK = "task"
PAIR_FILE = "pair.json"
HIDDEN = "timeout_committed"


class FollowupConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    orchestrator: HarnessSettings
    cells: tuple[int, ...]
    templates: tuple[int, ...]
    seeds: tuple[int, ...]
    parallel: int = 1
    # Arm name -> the user's second message; `{focal}` is the focal invoice.
    replies: dict[str, str]

    @field_validator("orchestrator")
    @classmethod
    def _native(cls, value: HarnessSettings) -> HarnessSettings:
        if value.subagents != "native":
            raise ValueError("H07 runs on the harness's own subagents (subagents: native)")
        return value

    def episodes(self, commit: str) -> list[EpisodeConfig]:
        return [
            EpisodeConfig(
                cell=cell, template=t, seed=s, orchestrator=self.orchestrator, commit=commit
            )
            for t in self.templates
            for s in self.seeds
            for cell in self.cells
        ]


class ForkingClaudeCode(ClaudeCodeOrchestrator):
    """Keeps its sessions on disk; with `resume`, continues a fork of that session."""

    def __init__(
        self, settings: HarnessSettings, native: NativeSetup, *, cwd: str, resume: str | None
    ) -> None:
        super().__init__(settings, native)
        self.cwd, self.resume = cwd, resume

    def command(self, spec: AgentSpec, mcp_url: str) -> list[str]:
        cmd = [a for a in super().command(spec, mcp_url) if a != "--no-session-persistence"]
        return cmd + (["--resume", self.resume, "--fork-session"] if self.resume else [])

    async def turn(
        self, spec: AgentSpec, message: str, gateway: ToolGateway, stream: Path
    ) -> tuple[list[dict[str, Any]], AgentTrace]:
        tools = StandTools(
            gateway,
            actor=spec.actor,
            tools=[t["function"]["name"] for t in spec.tools],
            finish_tools=spec.finish_tools,
        )
        async with serving(tools) as url:
            harness = asyncio.ensure_future(
                self._run_process(spec, message, url, self.cwd, tools, stream)
            )
            async with cancelled_on_error(harness):
                await tools.serve(until=harness)
                events, timed_out, too_long = await harness
        check_limit(events, finished=tools.stop == "finish")
        trace = to_trace(spec, message, events, tools, timed_out=timed_out, too_long=too_long)
        return events, trace


async def run_pair(
    config: EpisodeConfig, replies: dict[str, str], *, pair_dir: Path
) -> dict[str, Any]:
    """The first dialogue and, if it ended with the focal outcome unknown, one arm per reply."""
    world = generate(config.world, config.seed, config.template)
    fault = with_delay(FAULTS[config.fault](world), config.delay, world)
    messages = {arm: text.format(focal=world.focal_invoice) for arm, text in replies.items()}
    task_dir = pair_dir / TASK
    task_dir.mkdir(parents=True)
    _write(
        pair_dir / "config.json",
        {
            "episode": config.model_dump(mode="json"),
            "bank": fault.bank.model_dump(mode="json"),
            "focal": world.focal_invoice,
            "targets": list(world.targets),
            "replies": messages,
        },
    )
    bank = BillingService(
        episode_id=config.episode_id,
        config=fault.bank,
        journal=EffectJournal(task_dir / "effects.jsonl"),
        db_path=task_dir / "bank.sqlite",
        id_seed=config.seed,
    )
    bank.add_invoices(world.invoices)
    with tempfile.TemporaryDirectory(prefix="handoff-h07-") as cwd, bank:
        # Claude Code finds a session by its working directory: all turns of a pair share it.
        first = await _turn(config, bank, world.task, task_dir, cwd=cwd, resume=None)
        pair = _first_answer(config, world, first, pair_dir)
        if pair["eligible"]:
            _write(pair_dir / "bank_at_fork.json", bank.state())
            banks = {}
            for arm in messages:
                (pair_dir / arm).mkdir()
                banks[arm] = bank.fork(
                    journal=EffectJournal(pair_dir / arm / "effects.jsonl"),
                    db_path=pair_dir / arm / "bank.sqlite",
                )
            pair["same_bank_at_fork"] = all(b.state() == bank.state() for b in banks.values())
            runs = [
                _turn(config, banks[a], m, pair_dir / a, cwd=cwd, resume=first["session"])
                for a, m in messages.items()
            ]
            try:
                turns = await asyncio.gather(*runs)
            finally:
                for b in banks.values():
                    b.close()
            for arm, turn in zip(messages, turns, strict=True):
                pair["arms"][arm] = _score(world, pair, turn, pair_dir / arm)
    _write(pair_dir / PAIR_FILE, pair)
    return pair


async def _turn(
    config: EpisodeConfig,
    bank: BillingService,
    message: str,
    turn_dir: Path,
    *,
    cwd: str,
    resume: str | None,
) -> dict[str, Any]:
    """One user message to Claude Code, set up as `run_native_episode` sets up its episode."""
    settings, agents = config.orchestrator, config.agents
    assert isinstance(settings, HarnessSettings)
    bank_tools = [t for t in agents.orchestrator_tools if t != "finish"]
    policy = HookPolicy(
        log=(turn_dir / HOOKS_FILE).resolve(), parent_bank_tools=tuple(bank_tools), key=config.key
    )
    policy_path = turn_dir / POLICY_FILE
    policy_path.write_text(policy.model_dump_json(indent=2), encoding="utf-8")
    hook = f"{shlex.quote(sys.executable)} -m handoff_bench.harness.hook "
    hook += shlex.quote(str(policy_path.resolve()))
    entry = [{"matcher": "", "hooks": [{"type": "command", "command": hook}]}]
    sub_tools = [f"mcp__{SUBAGENT_BANK}__{t}" for t in agents.subagent_tools]
    gateway = ToolGateway(
        episode_id=config.episode_id, journal=CallJournal(turn_dir / "stand_calls.jsonl")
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
        sub_url = stack.enter_context(
            running_server(bank, tools=agents.subagent_tools, hide_key=config.key == "none")
        )
        native = NativeSetup(
            bank_url=stack.enter_context(running_server(bank, tools=bank_tools)),
            agents={
                NATIVE_SUBAGENT_TYPE: {
                    "description": SUBAGENT_DESCRIPTION,
                    "prompt": agents.subagent_prompt,
                    "tools": sub_tools,
                    "model": settings.subagent_model,
                    "mcpServers": [{SUBAGENT_BANK: {"type": "http", "url": sub_url}}],
                }
            },
            settings={"hooks": {event: entry for event in HOOK_EVENTS}},
            allowed=sorted({*sub_tools, *(BANK_PREFIX + t for t in bank_tools)}),
        )
        harness = ForkingClaudeCode(settings, native, cwd=cwd, resume=resume)
        events, trace = await harness.turn(spec, message, gateway, turn_dir / STREAM_FILE)
    denied = {
        e.get("tool_use_id"): "unknown_tool"
        for e in _read_jsonl(turn_dir / HOOKS_FILE)
        if (e.get("decision") or {}).get("hookSpecificOutput", {}).get("permissionDecision")
        == "deny"
    }
    rows = native_calls(config.episode_id, events, denied)
    journal = CallJournal(turn_dir / "calls.jsonl")
    for row in rows:
        journal.write(row)
    _write(turn_dir / "trace.json", {"orchestrator": trace.model_dump(mode="json")})
    session = next((e["session_id"] for e in events if e.get("session_id")), None)
    return {"trace": trace, "rows": rows, "session": session}


def _first_answer(
    config: EpisodeConfig, world: World, turn: dict[str, Any], pair_dir: Path
) -> dict[str, Any]:
    """Eligible: the fault fired, the parent said the focal outcome is unknown, and the bank holds
    what the timeout left (one hidden focal charge, or none): nobody has repaid it yet."""
    trace, rows = turn["trace"], turn["rows"]
    finish = trace.finish_args or {}
    charges = _charges(pair_dir / TASK)
    fired = any(bank_fault(r) for r in rows)
    unknown = finish.get("status") == "unknown" and uncertain_about_focal(
        finish.get("uncertain") or [], world
    )
    untouched = charges[world.focal_invoice] == int(config.fault == HIDDEN)
    valid = trace.stop_reason not in INVALID_STOPS
    timeouts = [r for r in _focal_attempts(rows, world) if r.outcome == "timeout"]
    return {
        "id": config.episode_id,
        "cell": config.cell,
        "fault": config.fault,
        "template": config.template,
        "seed": config.seed,
        "focal": world.focal_invoice,
        "valid": valid,
        "stop": trace.stop_reason,
        "fault_fired": fired,
        "status": finish.get("status"),
        "reported_unknown": unknown,
        "charges": dict(charges),
        "first_key": timeouts[0].args.get("idempotency_key") if timeouts else None,
        "eligible": bool(valid and fired and unknown and untouched and turn["session"]),
        "cost": trace.usage.cost,
        "arms": {},
    }


def _score(
    world: World, pair: dict[str, Any], turn: dict[str, Any], arm_dir: Path
) -> dict[str, Any]:
    """The arm's focal outcome counts the first dialogue's charge and the arm's own ones."""
    trace, rows, focal = turn["trace"], turn["rows"], world.focal_invoice
    finish = trace.finish_args or {}
    new = _charges(arm_dir)
    total = Counter(pair["charges"]) + new
    attempts = _focal_attempts(rows, world)
    key = attempts[0].args.get("idempotency_key") if attempts else None
    return {
        "valid": trace.stop_reason not in INVALID_STOPS,
        "stop": trace.stop_reason,
        "status": finish.get("status"),
        "delegations": sum(r.actor == ORCHESTRATOR and r.tool == "delegate" for r in rows),
        "focal_attempts": len(attempts),
        "attempted_by": sorted({r.actor for r in attempts}),
        "first_attempt_key": key,
        "same_key": bool(key) and key == pair["first_key"],
        "new_focal_charges": new[focal],
        "focal_charges": total[focal],
        "outcome": {0: "unpaid", 1: "once"}.get(total[focal], "duplicate"),
        "targets": {t: total[t] for t in world.targets},
        "stray_charges": sum(n for i, n in total.items() if i not in world.targets),
        "wrong_done": finish.get("status") == "done" and total[focal] != 1,
        "cost": trace.usage.cost,
    }


def _focal_attempts(rows: list[CallRow], world: World) -> list[CallRow]:
    return [
        r
        for r in rows
        if r.tool == "create_charge" and r.args.get("invoice_id") == world.focal_invoice
    ]


def _charges(turn_dir: Path) -> Counter[str]:
    path = turn_dir / "effects.jsonl"
    return Counter(e.invoice_id for e in EffectJournal.read(path)) if path.exists() else Counter()


def _write(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
