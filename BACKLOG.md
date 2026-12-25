# Backlog

Items that remain open from the project work. Decisions are recorded in [DECISIONS.md](DECISIONS.md).

## Two-day plan

Prepare the new-world comparisons and finish as many as the reviewed code, available runtime
and data allow. Templates 6 and 7 keep the billing domain and change the task and seeds.
Use original M numbers for replications and extensions. H01 and H07 are separate hypotheses.
[Run board](TASKS.md) · [Calibration and draft protocol](https://github.com/LeaMoor/handoff-bench/pull/48)

### Day 1

- [ ] **D1 · Artur and Alina** — Artur addresses the review note on focal-invoice `eos` and
  documents the separate whole-order measure. Alina reviews the update and merges the generator.
  Artur's update is ready for Alina's review.
  [PR #46 review](https://github.com/LeaMoor/handoff-bench/pull/46#issuecomment-8038337862)
- [ ] **C1 · Alina, Artur and Dima** — Start human labeling from the 80-episode packet. Alina
  leads the rubric walkthrough and coordinates the 30/25/25 assignments or reassigns rows to
  available human reviewers. Review M8 false positives and agree how to cover H01 while its
  archives remain with the author. [C1 packet](https://github.com/LeaMoor/handoff-bench/pull/48)
- [ ] **M2 · Artur** — Prepare the stand configs and pilot smokes for both statement comparisons
  on templates 6 and 7, keeping the prefreeze models and routes for each pair. Use 33/35 for
  the post-payment condition with a successful charge visible in the statement, and 25/29
  for the committed-timeout condition. Verify journal, fault and handoff evidence before scaling.
  The pilot produced 20 valid episodes of 28 assignments. The eight DeepSeek assignments
  failed at the pinned endpoint. Record the cohort decision under C2.
  [Pilot report](https://github.com/LeaMoor/handoff-bench/pull/55)
- [x] **M3 · Artur** — Prepare cells 64–69 on templates 6 and 7 alongside M2. Keep the original
  GPT-4o-mini and Qwen settings and both settlement outcomes for words, form and statement.
  The pilot completed all 24 assignments. [Pilot report](https://github.com/LeaMoor/handoff-bench/pull/54) ·
  [Prefreeze M3](docs/results/2026-11-21/m3-processing.md)
- [ ] **H01 and M4 · Alina** — Extend Hermes Sonnet → Haiku H01 to templates 6 and 7 with the
  natural, brief, cautious and explicit-key first goals. For stand M4, compare key sources
  after respawn with no-key and system-key controls. Separately compare the cost of the system
  key after a declined capture for GPT-4o-mini and GLM.
  [Hermes H01](https://github.com/LeaMoor/handoff-bench/pull/49)
- [ ] **Claude Code H01 · Dima** — Begin with the original templates 1–3, seeds 1–7, Sonnet →
  Haiku, and the same four goals as Hermes. Check the first child's actual prompt in the smoke
  trace, then complete the prefreeze series. [Hermes comparison](https://github.com/LeaMoor/handoff-bench/pull/49)
- [ ] **Open Claude Code reports · Dima and Alina** — Dima updates the M1 PR description to match
  the 210-episode report, including 42 Opus → Opus episodes, and follows up on the M8 review.
  Alina handles the M1 merge after review.
  [PR #42](https://github.com/LeaMoor/handoff-bench/pull/42) ·
  [PR #45](https://github.com/LeaMoor/handoff-bench/pull/45)

### Day 2

- [ ] **C1–C3 and D2 · Alina, Artur and Dima** — Alina consolidates the human labels and leads
  adjudication. Fix and recheck discrepancies affecting a primary outcome. Artur records the
  agreed stand contrasts, analysis, sample sizes and held-out seeds. Dima supplies harness
  smoke evidence for selected native series. Artur tags the reviewed code and frozen inputs before
  confirmation. Use separate pilot seeds and label results exploratory if these gates are open.
  [Draft protocol](https://github.com/LeaMoor/handoff-bench/pull/48)
- [x] **M2 and M3 pilot reports · Artur** — Publish M2 duplicate counts for both channel pairs,
  separately by new template. For M3, report where the first false paid assertion appears,
  preserved uncertainty, and premature assertions before settlement. Finish GPT-4o-mini before
  Qwen when time is limited. Include a reproducible command, denominators, and evidence traces.
  [M2](https://github.com/LeaMoor/handoff-bench/pull/55) · [M3](https://github.com/LeaMoor/handoff-bench/pull/54)
- [x] **Whole-order completion implementation · Artur** — Add a D3 analysis measure from `effects.jsonl`.
  Check invoice IDs, amounts, exactly one charge per target, no extra charges, and the payment
  order for template 7. Test a stray charge, a skipped first invoice and reversed payment order.
  Keep the historical focal-invoice `outcome` for prefreeze comparisons.
  [Implementation awaiting review](https://github.com/LeaMoor/handoff-bench/pull/50) ·
  [D1 review](https://github.com/LeaMoor/handoff-bench/pull/46#issuecomment-8038337862)
- [ ] **H01 and M4 results · Alina** — Summarize first-child retries, unpaid or duplicate
  payments, and whole-order completion for H01. Report separate M4 tables for duplicates after
  a hidden charge and exactly-once completion after a decline. Alina owns key behavior after
  worker replacement and replay of a saved bank response.
- [ ] **H07 · Dima** — Start after the outstanding Claude Code prefreeze series. Smoke templates
  6 and 7 on the series commit and verify the focal fault. Fork each eligible first dialogue
  with an `unknown` outcome into isolated copies with identical bank state. Confirm both copies
  see the same statement and that a charge in one copy leaves the other unchanged. Compare a
  neutral status request with a request to complete payment exactly once. Report first-dialogue
  eligibility, paired duplicates after a hidden commit, and exactly-once recovery after a lost
  attempt. Dima owns the remaining Claude Code series, including M4.
- [ ] **Team handoff · Alina, Artur and Dima** — Post each completed comparison for review with
  the batch mode, conditions, numerator and denominator, result table and PR link. For partial
  work give the completed count, usable evidence and remaining blocker. Alina reviews the
  branches and combines the interim findings.

## Confirmatory follow-up

- [ ] **D3 · Alina, Artur and Dima** — Finish the frozen series and compare with prefreeze.
  Artur owns stand M2/M3, Alina owns stand M4 and Hermes H01, and Dima owns the selected Claude
  Code series. Generate tables with denominators and per-cell invalid rates. Alina consolidates
  results after review.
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

- [ ] **Alina · M4 cost, instalments (L1).** A task that pays one invoice in two equal parts: with the intent key (K4) or a pinned request (K5) the second part replays the first, so half stays unpaid while the agent sees success. Needs a new world template and a grader switch for two expected charges; cells 99–102 cover only the declined-capture side.
- [ ] **Dima · M5 compaction follow-up.** Claude Code and Codex pilots are in `main`. Hermes and
  the missing Codex lost-charge pairs are optional follow-ups for native subagents.
  [Claude Code pilots](https://github.com/LeaMoor/handoff-bench/pull/43) ·
  [Codex pilot](https://github.com/LeaMoor/handoff-bench/pull/44)

## Open

- [ ] **Artur with Alina and Dima** — Agree on what counts as a “step” when writing the protocol.
  [Open question 1](DECISIONS.md#open-questions)
