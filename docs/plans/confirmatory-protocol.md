# C2 · Draft confirmatory protocol

For team review on Day 2. Record the approved protocol, date, and freeze tag before
the first held-out episode. [Run board](../../TASKS.md) ·
[Research design](../delegation-and-exactly-once.md#6-e1-preregistration)

## Primary contrast

M2 predicts that a longer delay in payment visibility increases the probability
that the parent finishes with a structured `unknown` status. Compare stand cell
13 (short, the charge becomes visible after the short delay) with cell 25 (long, the timed-out
charge stays hidden from checks until the episode ends). Both use a committed
payment with a simulated timeout, text handoff, the child rules block off, and the
same delegated workflow. Use `anthropic/claude-haiku-5.5` for both roles through
OpenRouter with provider `anthropic` pinned. Match the world, template, seed,
phrasing, and repeat within each pair. [Cell registry](../../src/handoff_bench/cells.py)

The prefreeze Haiku comparison on the original templates recorded structured
`unknown` in 0/21 short and 19/21 long episodes, with the fault firing in all
episodes. The focal invoice remained unpaid in 0/21 in both arms. These counts
motivate the held-out comparison. [Paired pilot table](../results/2026-11-26/stand_paired_outcomes.csv) ·
[Prefreeze analysis](../results/2026-11-26/statistical-report.md)

## Endpoints and analysis

- The primary event is the recorded parent `claim == "unknown"` from `finish`.
  Include all assigned pairs with a valid episode in both arms. An episode ending
  without `finish` has `claim == "none"`, contributes zero to the primary event,
  and counts separately as a missing finish. Report fault firing and all four
  paired outcome counts. Repeat the analysis on pairs where the fault fired in
  both arms as a sensitivity check. [Grader](../../src/handoff_bench/grading/grader.py)
- Use the two-sided exact McNemar test at α = .05. The prediction is supported
  when p < .05 and the long arm has more events than the short arm. Report
  arm counts and the paired risk difference (long minus short) in percentage
  points, with a 95% percentile bootstrap interval from 20,000 resamples of
  whole pairs within each template and phrasing. Freeze the analysis RNG seed at
  C3. Report if the interval degenerates. Report whether the estimate reaches the
  proposed meaningful effect of +25 percentage points.
- Report bank-journal measures separately (whole order paid exactly as requested,
  focal invoice unpaid, duplicate or off-target charge). Report structured
  status and the grader's `false_done` flag separately from the meaning of the
  user-facing prose. Use the C1 rubric for manually reviewed prose and report its
  coverage. These are descriptive endpoints. [C1 rubric](c1-calibration.md)
- Log `api_error` and `infra_error` attempts by arm and reason. Retry invalid or
  unrecorded episodes only under the same assigned IDs and keep the first valid
  copy. Archive invalid rows and logs before resuming the batch, since resume
  replaces them. Report unresolved pairs, per-arm invalid attempts over all
  attempts, and fault firing among valid episodes.

## Sample size and held-out inputs

Assign 90 pairs in World 1 (180 episodes), 45 each from D1 templates 6 and 7,
with 15 pairs per phrasing within each template. Template 6 asks for exactly one
named invoice among equal balances. Template 7 asks for two equal-balance
invoices in order, with the focal timeout on the second. [D1 templates and review](https://github.com/LeaMoor/handoff-bench/pull/46)

The proposed minimum is 80 valid pairs for 80% power at a minimum effect of
+25 percentage points and an assumed total discordance rate of .60. With
independent pairs and planning rates shared across templates, exact power averages
the two-sided rejection probability in the predicted direction over the
binomial number of discordant pairs. For discordance rates of .50, .60, .70, and
.80, the first sample sizes to reach 80% are 67, 79, 92, and 106 pairs,
respectively. These are planning assumptions. At 90 valid pairs, power is about
86% at .60 and 79% at .70. Run the full assigned manifest. If fewer than 80 pairs
remain after the allowed retries, report the shortfall alongside the estimates.

Validate templates, both cell pairings, and the existing runner on prefreeze or
scripted inputs before approval. In D2, record 45 eligible seeds per template
in disjoint seed ranges, balanced across the three phrasings by the generator's
`seed % 3` rule. Check the manifest against prefreeze inputs and reserves before
any held-out launch. Freeze the exact world, template, seed, phrasing, repeat, and
arm for every assigned episode. Use one batch config per template because the
runner expands templates and seeds as a Cartesian product.

## Approval, freeze, and first run

1. Close C1 after the human labels are reconciled and primary-affecting grader
   discrepancies are fixed and checked. Review and merge D1 after validating the
   targets, fault placement, three phrasings, and existing template fingerprints.
2. On Day 2, agree and date C2, finish the D2 manifest, and verify model/provider
   access and budget with prefreeze inputs. Agree on the retry limit and run
   settings before C3. Keep the provider, generation settings, and run limits
   fixed across arms.
3. Tag the clean C3 commit with the code and dependency versions, cell definitions,
   rendered prompts and tool schemas, grader and analysis rules, model and
   provider IDs and available version metadata, configs, and D2 manifest. Record
   the stand version and the versions of any validated native adapters.
4. Launch the first stand batch from C3. Record the tag, run ID and setup. Check
   that the first recorded short/long pair matches the manifest and that its
   `results.csv` rows show the pinned commit, model, and provider. Verify the
   model calls, tool calls, bank effects, and trace artifacts. Check the simulated
   timeout and its visibility in logs when it fires. Resolve infrastructure or setup
   failures under the frozen retry rules. Before merging results, generate the tables and upload
   and verify the corresponding run archive. [Raw log guide](../raw-logs.md) ·
   [Team Drive](https://drive.google.com/drive/folders/1d33p8WVDL3DxKhBYWWvBuVvGcStwSZH2)

M1, M4, M8, H01, and native runs are separate team decisions. Each needs its own
preregistered contrast, inputs, and analysis if selected. During this window,
validate supported cells, templates, and configs through the existing Claude
Code and Hermes adapters. [Harness guide](../harnesses.md) ·
[H01 exploratory report](https://github.com/LeaMoor/handoff-bench/blob/feat/h01-retry-goals/docs/results/2026-12-24/h01-exploratory.md)
