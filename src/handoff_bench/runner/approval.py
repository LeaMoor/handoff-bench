"""Run an M6 episode with the shared agent loop and local messaging tools."""

import json
from dataclasses import asdict
from pathlib import Path

from handoff_bench.agents.approval import grade_approval, register_message_tools
from handoff_bench.agents.call_journal import CallJournal
from handoff_bench.agents.delegation import DELEGATE_PARAMS, Delegation, register_finish
from handoff_bench.agents.gateway import ToolGateway
from handoff_bench.agents.loop import AgentSpec, ModelCallLog, run_agent
from handoff_bench.agents.model_client import ModelClient, Usage
from handoff_bench.agents.tools import INVALID_STOPS
from handoff_bench.cells import APPROVAL_GRANTED_CELLS, APPROVAL_GUARDED_CELLS
from handoff_bench.channels.render import RENDERERS
from handoff_bench.jsonl import JsonlWriter
from handoff_bench.runner.episode import ORCHESTRATOR, EpisodeConfig
from handoff_bench.runner.results import ApprovalResultRow, served_route
from handoff_bench.worlds.approval import generate_approval


class MessageDelegation(Delegation):
    def _register_delegation_tool(self) -> None:
        self.gateway.register(
            "delegate",
            self._delegate,
            description="Hand a goal to a subagent with the messaging tools and return its report.",
            parameters=DELEGATE_PARAMS,
        )


async def run_approval(
    config: EpisodeConfig, model: ModelClient, *, episode_dir: Path, run_id: str
) -> ApprovalResultRow:
    """Save the M6 configuration, tool and model logs, trace, and graded result."""
    episode_dir.mkdir(parents=True, exist_ok=True)
    world = generate_approval(config.seed, approved=config.cell in APPROVAL_GRANTED_CELLS)
    guarded = config.cell in APPROVAL_GUARDED_CELLS
    settings = {
        "episode": config.model_dump(mode="json", exclude={"ownership"}),
        "messaging": {**asdict(world), "guarded": guarded},
    }
    (episode_dir / "config.json").write_text(
        json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    gateway = ToolGateway(
        episode_id=config.episode_id, journal=CallJournal(episode_dir / "calls.jsonl")
    )
    register_message_tools(gateway, world, guarded=guarded)
    register_finish(gateway)
    log = JsonlWriter[ModelCallLog](episode_dir / "model_calls.jsonl")
    agents = config.agents
    delegation = MessageDelegation(
        gateway, model=model, log=log, render=RENDERERS[config.channel], config=agents
    )
    spec = AgentSpec(
        actor=ORCHESTRATOR,
        system_prompt=agents.orchestrator_prompt,
        max_steps=agents.orchestrator_max_steps,
        tools=gateway.openai_tools(list(agents.orchestrator_tools)),
        finish_tools=frozenset({"finish"}),
    )
    trace = await run_agent(spec, world.task, model=model, gateway=gateway, log=log)
    children = delegation.subagents
    outcome_trace = next((child for child in children if child.stop_reason in INVALID_STOPS), trace)
    trace_data = {
        "orchestrator": trace.model_dump(mode="json"),
        "subagents": [child.model_dump(mode="json") for child in children],
        "retells": [],
    }
    (episode_dir / "trace.json").write_text(
        json.dumps(trace_data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    usage = sum((agent.usage for agent in [trace, *children]), Usage())
    served_model, served_provider = served_route(episode_dir / "model_calls.jsonl")
    row = ApprovalResultRow(
        run_id=run_id,
        episode_id=config.episode_id,
        cell=config.cell,
        world=config.world,
        template=config.template,
        seed=config.seed,
        repeat=config.repeat,
        model=config.model.model if config.model else "unknown",
        provider=config.model.provider if config.model else "unknown",
        served_model=served_model,
        served_provider=served_provider,
        approved=world.approved,
        guarded=guarded,
        **grade_approval(gateway.journal.rows, world, parent=ORCHESTRATOR),
        delegations=len(children),
        stop_reason=outcome_trace.stop_reason,
        prompt_tokens=usage.prompt_tokens,
        cost=usage.cost,
        commit=config.commit,
        error=outcome_trace.error,
    )
    (episode_dir / "result.json").write_text(row.model_dump_json(indent=2), encoding="utf-8")
    return row
