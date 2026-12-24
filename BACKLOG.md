# Backlog

Items that remain open from the project work. Decisions are recorded in [DECISIONS.md](DECISIONS.md).

## Two-day plan

By the end of Day 2, complete grader calibration, agree on the protocol and held-out seeds,
and launch the first stand batch from the freeze tag. Use the existing adapters for any
native harness work in this window. [Run board](TASKS.md)

### Day 1

- [ ] **C1 · Alina, Artur and Dima** — Alina prepares the rubric and samples 80 existing episodes
  across models, templates and outcomes. Review a few examples together, then split the labels
  across Alina (30), Artur (25) and Dima (25). Include the M8 negation false positives and H01
  cases where the structured finish status and the prose disagree.
  [Grading fixtures](tests/grading/test_tables.py) ·
  [Earlier manual review](docs/results/2026-11-19/manual-labels.md)
- [ ] **D1 · Artur and Alina** — Alina reviews the two equal-balance billing templates. Artur
  addresses feedback and lands templates 6 and 7 after review. Each has three phrasings.
  [PR #46](https://github.com/LeaMoor/handoff-bench/pull/46)
- [ ] **C2 draft · Artur** — Draft the preregistration while C1 is in progress. Start with the M1,
  M2, M4 and M8 candidates. Draft the primary contrasts, metrics, tests, minimum effects, sample
  sizes and exclusions. [Run board](TASKS.md) ·
  [Research design](docs/delegation-and-exactly-once.md#6-e1-preregistration)
- [ ] **PR review · Dima, Artur and Alina** — Dima addresses feedback on the Claude Code M1
  (210 episodes, including Opus → Opus) and M8 (84 episodes) reports. Artur reviews the M8 hook
  and its fixed worklists. Alina reviews the M1 matched comparison.
  [PR #42](https://github.com/LeaMoor/handoff-bench/pull/42) ·
  [PR #45](https://github.com/LeaMoor/handoff-bench/pull/45)
- [ ] **Harness readiness · Dima** — Check which candidate cells and templates the existing
  Claude Code and Hermes adapters support. Verify whether Hermes can run the one-agent M1 control.
  Give Artur the supported configurations for C2.

### Day 2

- [ ] **C1 closeout · Alina, Artur and Dima** — Alina combines the labels and compares them with
  the grader and behavior coder. Review disagreements together and record the grading rules and
  any open issues before finalizing C2.
- [ ] **C2 and D2 · Artur, with Alina and Dima** — Finalize and date the preregistration using C1
  and the harness checks. Record held-out seeds by template and the selected cell/config matrix.
  Verify the template/cell pairs and reserve these seeds for confirmation.
- [ ] **Launch checks · Dima** — Validate the first stand config with prefreeze inputs and check
  its run metadata and episode logs. Validate any selected native configs on supported cells.
- [ ] **C3 and first D3 batch · Artur** — After C1, C2, D1 and D2 are complete and the launch checks
  pass, tag the frozen commit. Record the prompts, grading rules, template/seed manifest, configs,
  model and provider IDs, and harness versions. Start the first stand batch from that tag and
  record its run ID. Dima checks that the first episodes produce the expected logs.
- [ ] **H01 · Alina** — Upload and verify the six exploratory run archives (1,008 valid episodes),
  link them in the report, and open the results PR. The six archives were absent from the shared
  folder on 2026-12-24. Decide during C2 whether H01 needs a distinct held-out test.
  [H01 branch and report](https://github.com/LeaMoor/handoff-bench/blob/feat/h01-retry-goals/docs/results/2026-12-24/h01-exploratory.md)

If a grading discrepancy changes a primary outcome, use Day 2 to fix it and rerun the calibration.
Start the held-out batch after calibration passes and the protocol, inputs and tag are ready.

## Confirmatory follow-up

- [ ] **D3 · Alina, Artur and Dima** — Finish the planned series and compare with prefreeze.
  Artur runs the stand batches and generates tables with denominators and per-cell invalid rates.
  Dima runs the selected Claude Code and Hermes batches. Alina owns the comparison and write-up.
  Each runner uploads and verifies one `<run_id>.tar.gz` per batch in the shared folder.
  [Team Drive folder](https://drive.google.com/drive/folders/1d33p8WVDL3DxKhBYWWvBuVvGcStwSZH2) ·
  [Raw log guide](docs/raw-logs.md)

## Prefreeze follow-up

- [ ] **Dima · Run-upload instructions** — Close out the documentation PR.
  [PR #32](https://github.com/LeaMoor/handoff-bench/pull/32)
- [ ] **Alina · Hermes M3/M7** — Open a PR for the existing M3 partial-execution and M7 parity,
  model-pair and safe-action smokes. Their archives are on Drive. The six planned full-series run IDs
  were absent from the shared folder on 2026-12-24. Coordinate the shared runner files with Dima
  during review and agree on the grid and budget before adding episodes.
  [Hermes M3/M7 branch and plan](https://github.com/LeaMoor/handoff-bench/blob/feat/hermes-m3-m7-prefreeze/docs/plans/hermes-m3-m7-prefreeze.md)
- [ ] **Dima · Native harness gaps** — Estimate and assign the work identified during C2 for
  the selected runs. Candidates include
  Claude Code M3 partial execution and M7 parity, the 2×2 model grid and safe actions, plus M4
  declined-capture checks and the defense hook on both harnesses. Hermes M8 needs worklist
  enforcement and D12 in the plugin.
  [Run board](TASKS.md)

## For tasks in other parts

- [ ] **Artur** — Verify the debug command with 10 real episodes on prefreeze inputs.
  Run `uv run stand batch configs/debug.yaml`.
- [ ] **Artur** — Add `stand pack` to archive a batch for the shared drive.
- [ ] **Artur** — Run the notebook against real `results.csv` files.
- [ ] **Artur** — Calculate the `api_error` / `infra_error` rates by cell. Compare pre and post
  because the longer post-fault path may fail more often.

## Architecture

- [ ] **Artur · Versioned contracts.** Several components depend on file formats: logs (`effects.jsonl`, `calls.jsonl`, `model_calls.jsonl`), episode `config.json`, `results.csv` (`ResultRow`), and the `delegate` response. There are no versions today: changing a column can silently break old `results.csv` files in the notebook. Options: add `schema_version` to each row or validate columns when reading.
- [ ] **Dima · Orchestrator interface (week 3).** Review what remains after the Claude Code and
  Hermes adapters landed. The interface should accept a task and MCP tools and return `finish`,
  while preserving grading, coding and analysis. [PR #40](https://github.com/LeaMoor/handoff-bench/pull/40)

## Experiments

- [ ] **Artur · M4 cost, instalments (L1).** A task that pays one invoice in two equal parts: with the intent key (K4) or a pinned request (K5) the second part replays the first, so half stays unpaid while the agent sees success. Needs a new world template and a grader switch for two expected charges; cells 99–102 cover only the declined-capture side.
- [ ] **Dima · M5 compaction follow-up.** Claude Code and Codex pilots are in `main`. Hermes and
  the missing Codex lost-charge pairs are optional follow-ups for native subagents.
  [Claude Code pilots](https://github.com/LeaMoor/handoff-bench/pull/43) ·
  [Codex pilot](https://github.com/LeaMoor/handoff-bench/pull/44)

## Open

- [ ] **Artur with Alina and Dima** — Agree on what counts as a “step” when writing the protocol.
  [Open question 1](DECISIONS.md#open-questions)
