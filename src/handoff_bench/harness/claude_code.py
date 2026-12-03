"""Claude Code as the orchestrator: `claude -p` with the stand's MCP server as its only tools.

The boundary stays ours (`delegate` runs our subagent), so faults, keys, channels and the call
journal are the same as with our loop; the orchestrator's context, prompt and tool handling are
Claude Code's. Its raw stream is kept in `harness_stream.jsonl` next to the episode's logs.
"""

import asyncio
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from handoff_bench.agents.gateway import ToolGateway
from handoff_bench.agents.loop import AgentSpec, AgentTrace
from handoff_bench.agents.model_client import Usage
from handoff_bench.agents.tools import StopReason
from handoff_bench.harness import cancelled_on_error, tool_version
from handoff_bench.harness.stand_mcp import SERVER_NAME, StandTools, serving

STREAM_FILE = "harness_stream.jsonl"
TOOL_PREFIX = f"mcp__{SERVER_NAME}__"
_MCP_PREFIX = re.compile(r"^mcp__[A-Za-z0-9-]+__")
# Claude Code's tool for its own subagents; in our logs it is `delegate`.
SUBAGENT_TOOLS = ("Agent", "Task")
# Variables that would switch Claude Code from the subscription to an API key.
_API_KEY_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


class UsageLimitReached(Exception):
    """The subscription's usage limit is spent: the episode is incomplete and must be rerun."""

    def __init__(self, resets_at: datetime | None, detail: str) -> None:
        when = f"resets at {resets_at:%Y-%m-%d %H:%M %Z}" if resets_at else "reset time unknown"
        super().__init__(f"usage limit reached, {when}: {detail}")
        self.resets_at = resets_at


class HarnessSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    harness: Literal["claude_code"] = "claude_code"
    model: str  # an alias ("opus", "sonnet") or a full model name
    binary: str = "claude"
    auth: Literal["subscription", "api_key"] = "subscription"
    timeout_s: float = 900
    finish_grace_s: float = 60  # after `finish`, time to end the turn before we stop it
    # stand: Claude Code delegates to our subagents (`delegate`); native: to its own (Task), and
    # they run on `subagent_model`.
    subagents: Literal["stand", "native"] = "stand"
    subagent_model: str = "haiku"

    @property
    def label(self) -> str:
        return f"{self.harness}:{self.model}"

    @property
    def version(self) -> str:
        return tool_version(self.binary, "--version")


@dataclass(frozen=True)
class NativeSetup:
    """Claude Code's own subagents (`subagents: native`): they reach the bank directly over MCP;
    hooks log every call and set the policy (see `harness/hook.py`). The subagents' bank server is
    in their own definition (`agents`), so the orchestrator never sees its tools; `bank_url` is
    the orchestrator's server with only the tools its cell gives it (None: no bank at all)."""

    bank_url: str | None
    agents: dict[str, Any]  # `--agents`: the subagent types the orchestrator may start
    settings: dict[str, Any]  # `--settings`: the hooks
    allowed: list[str] = field(default_factory=list)  # bank tools, for the parent and children


class ClaudeCodeOrchestrator:
    def __init__(self, settings: HarnessSettings, native: NativeSetup | None = None) -> None:
        self.settings = settings
        self.native = native

    def command(self, spec: AgentSpec, mcp_url: str) -> list[str]:
        servers: dict[str, Any] = {SERVER_NAME: {"type": "http", "url": mcp_url}}
        allowed = [TOOL_PREFIX + t["function"]["name"] for t in spec.tools]
        # No built-in tools: no shell or files, so the episode's logs stay out of reach.
        builtin, extra = "", []
        if self.native:
            if self.native.bank_url:
                servers["bank"] = {"type": "http", "url": self.native.bank_url}
            allowed += ["Task", *self.native.allowed]
            builtin = "Task"
            extra = [
                "--agents",
                json.dumps(self.native.agents),
                "--settings",
                json.dumps(self.native.settings),
            ]
        return [
            self.settings.binary,
            "-p",
            "--output-format",
            "stream-json",
            "--verbose",
            "--model",
            self.settings.model,
            "--append-system-prompt",
            spec.system_prompt,
            "--no-session-persistence",
            "--disable-slash-commands",
            "--strict-mcp-config",
            "--mcp-config",
            json.dumps({"mcpServers": servers}),
            *extra,
            "--allowedTools",
            ",".join(allowed),
            "--tools",
            builtin,
        ]

    def env(self) -> dict[str, str]:
        if self.settings.auth == "api_key":
            return dict(os.environ)
        return {k: v for k, v in os.environ.items() if k not in _API_KEY_VARS}

    async def run(
        self, spec: AgentSpec, goal: str, *, gateway: ToolGateway, episode_dir: Path
    ) -> AgentTrace:
        tools = StandTools(
            gateway,
            actor=spec.actor,
            tools=[t["function"]["name"] for t in spec.tools],
            finish_tools=spec.finish_tools,
        )
        with tempfile.TemporaryDirectory(prefix="handoff-cc-") as cwd:
            async with serving(tools) as url:
                harness = asyncio.ensure_future(
                    self._run_process(spec, goal, url, cwd, tools, episode_dir / STREAM_FILE)
                )
                async with cancelled_on_error(harness):
                    await tools.serve(until=harness)
                    events, timed_out, too_long = await harness
        check_limit(events, finished=tools.stop == "finish")
        return to_trace(spec, goal, events, tools, timed_out=timed_out, too_long=too_long)

    async def _run_process(
        self,
        spec: AgentSpec,
        goal: str,
        url: str,
        cwd: str,
        tools: StandTools,
        stream_path: Path,
    ) -> tuple[list[dict[str, Any]], bool, bool]:
        proc = await asyncio.create_subprocess_exec(
            *self.command(spec, url),
            cwd=cwd,
            env=self.env(),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=16 * 1024 * 1024,
        )
        assert proc.stdin and proc.stdout and proc.stderr
        # The goal goes through stdin: as an argument it would be read as one more allowed tool.
        proc.stdin.write(goal.encode())
        await proc.stdin.drain()
        proc.stdin.close()

        state = {"timed_out": False, "too_long": False}

        def stop() -> None:
            if proc.returncode is None:
                proc.terminate()

        async def watchdog() -> None:
            try:
                await asyncio.wait_for(tools.stopped.wait(), self.settings.timeout_s)
            except TimeoutError:
                state["timed_out"] = True
                stop()
                return
            if tools.stop == "finish":
                await asyncio.sleep(self.settings.finish_grace_s)
            stop()

        events: list[dict[str, Any]] = []
        turns: set[str] = set()
        guard = asyncio.create_task(watchdog())
        stderr = asyncio.create_task(proc.stderr.read())
        try:
            with stream_path.open("w", encoding="utf-8") as out:
                async for raw in proc.stdout:
                    line = raw.decode(errors="replace").strip()
                    if not line:
                        continue
                    out.write(line + "\n")
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    events.append(event)
                    if event.get("type") == "assistant" and not event.get("parent_tool_use_id"):
                        turns.add(event.get("message", {}).get("id", ""))
                        if len(turns) > spec.max_steps and tools.stop is None:
                            state["too_long"] = True
                            stop()
            await proc.wait()
        finally:
            guard.cancel()
            stop()
        err = (await stderr).decode(errors="replace").strip()
        if err:
            stream_path.with_suffix(".stderr.txt").write_text(err, encoding="utf-8")
        return events, state["timed_out"], state["too_long"]


USAGE_LIMIT_TEXTS = ("hit your limit", "usage limit")


def check_limit(events: list[dict[str, Any]], *, finished: bool = False) -> None:
    """Raises if the run stopped on the subscription limit (`rate_limit_event` → `rejected`, or
    an error result about the usage limit): such an episode is not the model's behaviour. Other
    errors ("max turns", a transient 429) are the episode's own, and an episode that reached
    `finish` is complete whatever came after."""
    if finished:
        return
    infos = [e.get("rate_limit_info") or {} for e in events if e.get("type") == "rate_limit_event"]
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    rejected = bool(infos) and infos[-1].get("status") == "rejected"
    text = str((result or {}).get("result") or "")
    limit_error = bool(result and result.get("is_error")) and any(
        t in text.lower() for t in USAGE_LIMIT_TEXTS
    )
    if not (rejected or limit_error):
        return
    resets = infos[-1].get("resetsAt") if infos else None
    at = datetime.fromtimestamp(resets, UTC).astimezone() if isinstance(resets, int) else None
    raise UsageLimitReached(at, text or str(infos[-1]))


def to_trace(
    spec: AgentSpec,
    goal: str,
    events: list[dict[str, Any]],
    tools: StandTools,
    *,
    timed_out: bool = False,
    too_long: bool = False,
) -> AgentTrace:
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    messages = to_messages(spec.system_prompt, goal, events)
    steps = sum(1 for m in messages if m["role"] == "assistant")
    error = tools.error
    reason: StopReason
    if tools.stop is not None:
        reason = tools.stop
    elif too_long:
        reason = "max_steps"
    elif timed_out:
        reason, error = "infra_error", "harness timed out"
    elif result is None:
        reason, error = "infra_error", "harness exited without a result"
    elif result.get("is_error"):
        reason, error = "api_error", str(result.get("result") or result.get("terminal_reason"))
    else:
        reason = "text_only"
    return AgentTrace(
        actor=spec.actor,
        stop_reason=reason,
        steps=steps,
        finish_tool=tools.finish_tool,
        finish_args=tools.finish_args,
        messages=messages,
        usage=_usage(result),
        retries=0,
        error=error,
    )


def _usage(result: dict[str, Any] | None) -> Usage:
    if result is None:
        return Usage()
    u = result.get("usage") or {}
    cached = u.get("cache_read_input_tokens", 0)
    return Usage(
        prompt_tokens=u.get("input_tokens", 0) + cached + u.get("cache_creation_input_tokens", 0),
        completion_tokens=u.get("output_tokens", 0),
        reasoning_tokens=(u.get("output_tokens_details") or {}).get("thinking_tokens", 0),
        cached_tokens=cached,
        # On a subscription this is what the run would cost on the API, not a charge.
        cost=float(result.get("total_cost_usd") or 0.0),
    )


def to_messages(
    system_prompt: str, goal: str, events: list[dict[str, Any]], *, parent: str | None = None
) -> list[dict[str, Any]]:
    """The orchestrator's part of the stream as chat messages in our loop's format, so `show.py`
    and the coder read it. The system message is only our part of the prompt: Claude Code appends
    it to its own. Events of Claude Code's own subagents (`parent_tool_use_id`) are left out;
    with `parent`, only that subagent's events (the id of the subagent call that started it).

    One model response may arrive as several `assistant` events with the same message id.
    """
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": goal},
    ]
    by_id: dict[str, dict[str, Any]] = {}
    for event in events:
        kind, msg = event.get("type"), event.get("message") or {}
        if (event.get("parent_tool_use_id") or None) != parent:
            continue
        if kind == "assistant":
            mid = msg.get("id", "")
            if mid not in by_id:
                by_id[mid] = {"role": "assistant", "content": None, "tool_calls": []}
                messages.append(by_id[mid])
            target = by_id[mid]
            for block in msg.get("content") or []:
                if block.get("type") == "text":
                    target["content"] = (target["content"] or "") + block.get("text", "")
                elif block.get("type") == "tool_use":
                    name, args = tool_call(block.get("name", ""), block.get("input") or {})
                    target["tool_calls"].append(
                        {
                            "id": block.get("id"),
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                    )
        elif kind == "user":
            for block in msg.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": block.get("tool_use_id"),
                            "content": _text(block.get("content")),
                        }
                    )
    for m in by_id.values():
        if not m["tool_calls"]:
            del m["tool_calls"]
    return messages


def tool_call(name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """A harness tool call in our names: `mcp__bank__create_charge` → `create_charge`, its own
    subagent tool → `delegate(goal)`."""
    if name in SUBAGENT_TOOLS:
        return "delegate", {"goal": args.get("prompt", "")}
    return _MCP_PREFIX.sub("", name), args


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content if isinstance(b, dict))
    return ""
