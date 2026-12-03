# Real harnesses: what each executor gets

A cell is the same condition for every executor (DECISIONS 2026-12-03). This page lists what
differs by executor: prompts, tools, limits, and what a run records. The texts live in
`src/handoff_bench/agents/delegation.py`; the adapters in `src/handoff_bench/harness/`.

## Executors

| Config | Orchestrator | Subagents |
|---|---|---|
| no `orchestrator` | our loop on `model` | ours, on `subagent_model` or `model` |
| `harness: claude_code` | Claude Code (`claude -p`) | ours, as above |
| `harness: claude_code`, `subagents: native` | Claude Code | Claude Code's own (Task tool) on `orchestrator.subagent_model` |
| `harness: hermes` | Hermes (in-process `AIAgent`) | Hermes' own (`delegate_task`) on `orchestrator.subagent_model` |

A harness over our subagents gets our orchestrator prompt and tools, through an MCP server of
the stand: everything else is as in our loop.

## A harness's own subagents

| | Claude Code | Hermes |
|---|---|---|
| Orchestrator prompt | `NATIVE_ORCHESTRATOR_PROMPT`, appended to Claude Code's own | `HERMES_NATIVE_ORCHESTRATOR_PROMPT`, after Hermes' own |
| Orchestrator tools | Task (subagent type `payer`), the cell's bank read tools, `finish` | `delegate_task`, the cell's bank read tools, `finish` |
| Orchestrator limit | 15 model turns (`ORCH_MAX_STEPS`), then stopped as `max_steps` | 15 iterations (`max_iterations`) |
| Subagent prompt | `NATIVE_SUBAGENT_PROMPT` | Hermes builds it from the goal |
| Subagent tools | `get_invoice`, `create_charge`, `list_charges` | the same |
| Subagent limit | none: Claude Code runs a Task to its end | 10 iterations (`SUB_MAX_STEPS`) |
| What returns | the subagent's text, verbatim | the child's summary, as Hermes returns it |
| Key | set by our hook (`harness/hook.py`) | set by the stand (`KeyHook`) |
| No built-in tools | `--tools Task`: no shell or files | only our toolsets and delegation |

The cell's bank read tools are `get_invoice` and `list_charges` in the main, processing and
capture blocks, none in calibration. The orchestrator can't pay: the stand refuses
`create_charge` from it.

With key none, `create_charge` has no `idempotency_key` in the subagents' schema. With the other
keys the subagents see the field, and the hook or the stand sets the value.

Only cells with one invoice, the words channel, no rules, no safe actions, and a key from none /
subagent / task / intent run with a harness's own subagents. The batch refuses the rest.
No harness runs the M6 approval world.

## What a run records

Each `results.csv` row records:

- `orchestrator`: the harness and its model, for example `claude_code:opus`;
- `orchestrator_version`: `claude --version`, or the commit of the Hermes checkout;
- `model` and `provider`: what the subagents ran on;
- `commit`: the stand's commit.

Episode logs:

- Claude Code: `harness_stream.jsonl`, the full stream, including the `init` event with its
  version and tools. With its own subagents, also `hooks.jsonl`.
- Hermes: `hermes_hooks.jsonl` (every model call with its model and usage) and
  `hermes_out.json`.
- Both: `calls.jsonl`, rebuilt in our loop's format, so the grader and the coder read it
  unchanged.

`stand batch --resume` continues a run only with the same setup. If a saved episode's config
or the installed harness version differs, it refuses, and the run needs a new `run_id`.
