# AGENTS.md

Rules for any coding agent (Claude Code, Codex, …) and for people working on handoff-bench:
how to add an experiment without breaking the old ones, how to run it, and how to write up the
result. Coding principles are in [CLAUDE.md](CLAUDE.md); they apply here too.

## Read first

- [DECISIONS.md](DECISIONS.md): what was decided and why. It overrides the plan. If your change
  contradicts an entry, say so in the PR, don't override it silently.
- [docs/tasks-2026-11-20.md](docs/tasks-2026-11-20.md): hypotheses (M1–M8), cells, axes.
- [docs/agents/domain.md](docs/agents/domain.md) and [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md).
- The latest `docs/results/<date>/README.md` for the experiment you extend.

## Language

- Repository documentation, READMEs, commit messages, PR titles and descriptions: English.
- Code, comments and docstrings: English.
- Run artifacts and generated/raw data are not translated.

## Adding an experiment

**Old cells must not change.** Every number in `docs/results/` rests on cells 1–73 behaving as
they did when they ran. A new experiment adds cells; it does not change the prompts, tools, tool
schemas, bank behaviour, faults, worlds or grading of existing ones.

- **New cells get explicit numbers**, not `len(_cells) + 1`. Before picking them, check `main` and
  every open PR (`gh pr list`), then add yours to the table below in the same PR.
- **New behaviour goes behind the new cell**: a new `Fault` in `faults/setup.py`, a new `Channel`
  in `channels/render.py`, a new block, or a new class (as `ParallelDelegation` subclasses
  `Delegation`). Shared code (`Delegation`, `run_episode`, `grade`) gets at most a switch that is
  off for old cells.
- **Worlds of templates 1–3 are frozen.** `tests/worlds/test_generator.py::test_grid_fingerprint`
  must keep its hash. A new kind of task is a new template; say which cells may use it and
  validate the pair (`validate_cell_template` in #20).
- **Prove the old cells are untouched.** Run `main`'s test suite against your `src/`: every
  failure must come from something you added on purpose (for example a new template in
  `TEMPLATES`), and the PR says which. For changes to shared code, also run the same scripted
  episodes of cells 1–73 on `main` and on your branch and compare `model_calls.jsonl`,
  `calls.jsonl`, `effects.jsonl` and `result.json`; regrade existing `runs/` with your grader.
- **One implementation per concept.** If another PR already grades a multi-invoice task or builds
  a three-invoice world, reuse or merge with it, don't add a second one.

### Cell numbers

| Cells | What | Where |
|---|---|---|
| 1–73 | control, calibration, main block, B0, M4 keys, statement with key, M3 processing, hedged statement | `main` |
| 74–76, 94 | M8 overlapping worklists and D12 ownership, including an owner-aware denial | #15 |
| 77–81 | M3 partial execution, visible and hidden charges | #20 |
| 82–85 | M2 retell channel | #21 |
| 86–91 | M3 declined capture | #24 |
| 95–98 | M1 B1-clean and B1-dirty | #25 |
| 99–102 | M4 cost: a system key after a declined capture | `feat/m4-capture-keys` |
| 103–106 | M7 safe actions: cells 12, 13, 24, 25 plus subagent `wait` and `escalate` | #31 |
| 107–112 | M6 simulated messaging, D6 pinning, and D13 approval | M6 |
| 113–118 | M6 parent send after the child report, with and without D13 | M6 |

Take the next free number after the highest one here. Update the table when a PR merges or closes.

**Harnesses run `main`'s cells.** Who runs a cell is in the config, not in its number:
`orchestrator` for Claude Code or Hermes, with `subagents: native` for the harness's own
subagents (Hermes runs only with its own; DECISIONS 2026-12-03, `docs/harnesses.md`). Configs go to `configs/claude-code/` and `configs/hermes/`.
The frozen branches `main-for-harness*` keep their own numbers for the earlier runs (Claude Code
native 86–93, Hermes 94–101, Codex 102–109): name those with the series, for example "Claude
Code native cell 90", never a bare "cell 90".

## Running

- **Config**: `configs/prefreeze/<model>-<experiment>.yaml`, with `run_id: prefreeze-<model>-<experiment>`.
  Pin the provider (`model.provider`). DeepSeek runs on Fireworks: OpenRouter filters the
  `deepseek` provider out by the account's privacy settings (`docs/results/2026-11-21/m3-processing.md`).
- **Clean commit.** `stand batch` refuses a `-dirty` tree (tracked files only). Don't set
  `allow_dirty` outside `configs/debug.yaml`. The commit goes into every `results.csv` row; the
  README names it.
- **Size.** Smoke (a few episodes) → pilot → full: 21 episodes per cell (templates 1–3 × seeds
  1–7), the size of every other block. A different design (one template, other seeds) is stated
  in the README and DECISIONS.
- **Budget**: `budget_usd` per config; the batch stops after it, overshooting by up to `parallel`
  episodes.
- **Invalid episodes** (`api_error`, `infra_error`) are not results: rerun them, don't count
  them. A rerun of the same episode keeps one valid copy.
- **API keys** live only in `.env`, never in configs, logs pasted into PRs, or commits.

## Results

Every finished run gets a folder `docs/results/<YYYY-MM-DD>/` (the day the results were written),
in the same PR as the code or right after it.

- **Tables are built by a script, never typed by hand.** The script lives in `scripts/`, reads
  only `runs/<run_id>/` (`results.csv` and episode files), and its output is committed next to the
  README as `<name>-tables.txt`. Every number in the README must be findable in a tables file. For
  cells shaped like the main block (condition × channel), extend `scripts/grid.py` instead of
  writing a new script.
- **Keyword and regex checks are filters, not verdicts.** When a number depends on what a text
  says (a report keeps a caveat, a message claims a payment), flag with the rule, then read the
  flagged cases and a random sample of the rest, and report the reading.
- **Denominators always**: "7 of 21", not "33%". Say which episodes are excluded (fault did not
  fire, invalid) and how many.
- **Compare like with like**: same templates, seeds, prompts, delay and rules. A baseline from
  another run names that run and its commit.

### README of a results folder

Follow the existing ones (`docs/results/2026-11-20/README.md`, `2026-11-23/README.md`):

1. Title with the date; one paragraph: models, cells, episodes, invalid, cost, `prefreeze`.
2. **Contents**: each tables file, what it shows, and the script that builds it.
3. **Runs**: `run_id`, model, cells, episodes, and commit.
4. **Cells** (if new): what each cell changes, in one or two sentences.
5. **Main findings**: each finding with its numbers and denominators.
6. What was not tested and what could change the conclusion.

### DECISIONS entry

Add an entry at the top: `## <date> · <title>`, then **Decision** (what is built and how),
**Rationale**, and, once there are results, **Results** with a link to the results README. Record
the design choices a reader could not guess: what the stand fixes and what the model decides,
prompt differences from other blocks, grading rules, renumbered cells.

### Upload every run, without being asked

`runs/` is not in git. Raw logs live in the team Google Drive folder `handoff-bench-runs`
(rclone remote `gdrive:`; one-time setup in [docs/raw-logs.md](docs/raw-logs.md)). Always pass
the shared folder ID explicitly: an existing `gdrive:` may point at a personal Drive root. A batch
is not done until the archive is uploaded and checked in the shared folder:

1. After a batch whose numbers go into a report, upload it as one archive per run:

   ```bash
   tar -czf "${TMPDIR:-/tmp}/<run_id>.tar.gz" -C runs <run_id>
   rclone copy "${TMPDIR:-/tmp}/<run_id>.tar.gz" gdrive: --drive-root-folder-id 1d33p8WVDL3DxKhBYWWvBuVvGcStwSZH2
   test -f "${TMPDIR:-/tmp}/<run_id>.tar.gz" && rclone check "${TMPDIR:-/tmp}" gdrive: --drive-root-folder-id 1d33p8WVDL3DxKhBYWWvBuVvGcStwSZH2 --one-way --include "<run_id>.tar.gz"  # 0 differences
   ```

2. Broken runs (all episodes invalid, wrong provider, key limit) go to `gdrive:_broken/` with
   the same `--drive-root-folder-id` flag.
   A run stopped early (budget, stalled provider) is still a valid run: upload it as usual and
   say in the report how many episodes per cell it has.
3. List every uploaded `run_id` in the report's runs table, and upload before the PR is reviewed.
4. Never commit `runs/` or `~/.config/rclone/rclone.conf` (it holds a Drive token); never paste
   the token anywhere.

### What a run contains

`runs/<run_id>/`:

- `results.csv`: one row per finished episode. Cell factors (`cell`, `block`, `fault`, `channel`,
  `delay`, `rules`, `agent`, `key`), the world (`template`, `seed`, `repeat`), the configured and
  served model and provider, the grade (`outcome`, `correct`, `effect`, `claim`, `sub_claim`,
  `false_done`, `focal_charges`, …), behaviour (`first_action`, `self_checked`, `delegations`,
  `stop_reason`, `steps`), tokens, `cost` and `commit`.
- `<episode_id>/`, named `c<cell>-w<world>-t<template>-s<seed>-r<repeat>`:
  - `config.json`: the episode config (cell factors; prompts, tools, rules and step limits per
    role; `model`, `subagent_model`; `commit`) and the bank's fault settings.
  - `calls.jsonl`: every tool call by every actor (`orchestrator`, `sub-N`): `seq`, `tool`,
    `args`, `outcome`, `result` or error. The statement channel is built from it.
  - `effects.jsonl`: the charges that really happened in the bank. The grader's source of truth.
  - `model_calls.jsonl`: every model request: actor, step, new messages, tools offered, the raw
    API response (served model and provider), usage and cost. `agents.loop.rebuild_requests`
    rebuilds the full prompt of each step.
  - `trace.json`: `orchestrator`, `subagents`, `retells`: messages, finish tool and arguments,
    `stop_reason`.
  - `result.json`: the episode's `results.csv` row. Missing if the episode did not finish.
  - `bank.sqlite`: the bank's final state. `crash.txt`: only if the episode crashed.

To read one episode: `uv run python scripts/show.py runs/<run_id>/<episode_id>`.

## Pull requests

- Rebase on `main` before review; list the files that will conflict with other open PRs and
  propose a merge order.
- The description says what the experiment measures, the result in two or three sentences, the
  checks run (`uv run pytest`, `ruff check`, `ruff format --check`, the old-cells check), and the
  merge risk.
- Merge only after review.
