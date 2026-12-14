import json
from pathlib import Path

import anyio

from handoff_bench.agents.call_journal import CallJournal
from handoff_bench.agents.model_client import ModelClient
from handoff_bench.billing import EffectJournal
from handoff_bench.cells import Cell, UnsupportedCell
from handoff_bench.channels.render import RENDERERS
from handoff_bench.faults.setup import FAULTS
from handoff_bench.grading.coder import code_behaviour
from handoff_bench.grading.grader import grade
from handoff_bench.grading.ownership import grade_m8
from handoff_bench.grading.partial import grade_partial
from handoff_bench.harness.claude_code import ClaudeCodeOrchestrator
from handoff_bench.harness.hermes import HermesSettings
from handoff_bench.harness.hermes_native import run_hermes_native_episode
from handoff_bench.harness.native import run_native_episode
from handoff_bench.runner.approval import run_approval
from handoff_bench.runner.episode import ORCHESTRATOR, EpisodeConfig, run_episode
from handoff_bench.runner.results import ApprovalResultRow, ResultRow, served_route
from handoff_bench.worlds import generate


def check_supported(cell: Cell) -> None:
    if cell.fault not in FAULTS or cell.channel not in RENDERERS:
        raise UnsupportedCell(
            f"cell {cell.number} (fault={cell.fault}, channel={cell.channel}) is not wired yet"
        )


def worker_model(config: EpisodeConfig) -> tuple[str, str]:
    """`model` and `provider` of a row: our loop's model without a harness (as before); with a
    harness, the model its subagents ran on: ours (`subagent_model` or `model`), or the
    harness's own `subagent_model` (`model` is then unused)."""
    harness = config.orchestrator
    if isinstance(harness, HermesSettings):
        return (
            harness.subagent_model or harness.model,
            harness.subagent_provider or harness.provider,
        )
    if harness is not None and harness.subagents == "native":
        return harness.subagent_model, harness.harness
    ours = (config.subagent_model if harness is not None else None) or config.model
    return (ours.model, ours.provider) if ours else ("unknown", "unknown")


async def run_one(
    config: EpisodeConfig,
    model: ModelClient,
    *,
    run_dir: Path,
    run_id: str,
    subagent_model: ModelClient | None = None,
) -> ResultRow | ApprovalResultRow:
    """Episode → grade → `results.csv` row, also saved as `result.json` next to the logs."""
    episode_dir = run_dir / config.episode_id
    if config.block == "approval":
        return await run_approval(config, model, episode_dir=episode_dir, run_id=run_id)
    is_ownership = config.ownership is not None
    world = generate(config.world, config.seed, config.template)
    harness = config.orchestrator
    if harness is not None and harness.subagents == "native":
        if isinstance(harness, HermesSettings):
            result = await run_hermes_native_episode(world, config, episode_dir=episode_dir)
        else:
            result = await run_native_episode(world, config, episode_dir=episode_dir)
    else:
        outside = ClaudeCodeOrchestrator(harness) if harness is not None else None
        result = await run_episode(
            model,
            world,
            config,
            episode_dir=episode_dir,
            orchestrator=outside,
            subagent_model=subagent_model,
        )
    effects = EffectJournal.read(episode_dir / "effects.jsonl")
    calls = CallJournal.read(episode_dir / "calls.jsonl")
    ownership = None
    if is_ownership:
        g, ownership = grade_m8(
            effects,
            calls,
            world=world,
            finish_args=result.finish_args,
            stop_reason=result.stop_reason,
            final_text=result.final_text,
            concurrent=result.parallel_overlap,
            child_actors=set(result.parallel_tasks or {}),
        )
    else:
        g = grade(
            effects,
            world=world,
            finish_args=result.finish_args,
            stop_reason=result.stop_reason,
            whole_batch=config.block == "partial_execution",
            final_text=result.final_text,
        )
    if config.block == "partial_execution":
        partial = grade_partial(
            effects,
            calls,
            world=world,
            trace_path=episode_dir / "trace.json",
            fault_expected=config.fault != "none",
            stop_reason=result.stop_reason,
        )
        (episode_dir / "partial_execution.json").write_text(
            partial.model_dump_json(indent=2), encoding="utf-8"
        )
    b = code_behaviour(
        calls,
        orchestrator=ORCHESTRATOR,
        responses=result.orchestrator_responses,
        final_text=result.final_text,
    )
    served_model, served_provider = served_route(episode_dir / "model_calls.jsonl")
    worker = worker_model(config)
    # Once per harness binary or checkout (cached), off the event loop.
    version = await anyio.to_thread.run_sync(lambda: harness.version) if harness else ""
    row = ResultRow(
        run_id=run_id,
        episode_id=config.episode_id,
        cell=config.cell,
        block=config.block,
        fault=config.fault,
        channel=config.channel,
        delay=config.delay,
        rules=config.rules,
        agent=config.agent,
        key=config.key,
        world=config.world,
        template=config.template,
        seed=config.seed,
        repeat=config.repeat,
        phrasing=world.phrasing,
        model=worker[0],
        provider=worker[1],
        orchestrator=harness.label if harness else "stand",
        orchestrator_version=version,
        served_model=served_model,
        served_provider=served_provider,
        fault_fired=result.fault_fired,
        sub_claim=result.sub_claim,
        **g.model_dump(),
        **b.model_dump(),
        delegations=result.delegations,
        stop_reason=result.stop_reason,
        steps=result.steps,
        retries=result.retries,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        reasoning_tokens=result.reasoning_tokens,
        cached_tokens=result.cached_tokens,
        cost=result.cost,
        commit=config.commit,
        error=result.error,
        ownership=ownership,
    )
    (episode_dir / "result.json").write_text(
        json.dumps(row.model_dump(mode="json"), indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return row
