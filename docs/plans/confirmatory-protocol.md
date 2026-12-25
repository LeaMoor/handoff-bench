# C2 · Draft protocol for M2 and M3 on the stand

**Proposal for team review.** The [run board](../../TASKS.md) has yet to select
these stand series for confirmation. Before dating C2, agree whether to test
M2 and estimate M3 descriptively on the new templates.

Both series use World 1 templates 6 and 7, with three phrasings
each. Template 6 asks for one named invoice among equal balances. Template 7
asks for two named invoices in order, with the fault assigned to the second.
[Run board](../../TASKS.md) · [D1 template review](https://github.com/LeaMoor/handoff-bench/pull/46)

## D2 allocation and costs for review

Expand [the proposed manifest](d2-proposed.csv) by inclusive integer range
crossed with the listed cells, one repeat (index 0), World 1. Each row is a
separate batch with a distinct run ID. Use the same seed across cells in a
row. M2 uses disjoint worlds across models and templates, avoiding repeated
worlds inside each pooled test. M3 matches models on worlds within template.
Every model × template × cell has equal counts of each phrasing
(`seed % 3`), 16 each in M2 and 8 each in M3.

| Series | Seeds per model × template × cell | Allocation per template | Total episodes |
| --- | ---: | ---: | ---: |
| M2 33/35 | 48 | 4 × 48 pairs | 768 |
| M2 25/29 | 48 | 3 × 48 pairs | 576 |
| M3 64–69 | 24 | 2 × 6 × 24 episodes | 576 |
| Total | | 960 episodes | 1,920 |

The proposed reservation is 10001–10432. Keep development, synthetic and pilot
work outside this range pending a decision. Generate these worlds after C3.
Before adoption, check IDs against all team archives, tests, pending runs and
other D2 allocations. Replace any overlapping block in a reviewed revision
before release. This split only covers these two stand series.

Proposed soft stops in USD per **template** are Haiku 1, DeepSeek 2, GLM 3,
Luna 1, GPT-4o-mini 0.25 and Qwen 0.25 ($15 total across both templates).
For scale, [M2 pilot #55](https://github.com/LeaMoor/handoff-bench/pull/55)
recorded $0.10645 including an interruption, 20/28 valid on seed 4.
[M3 pilot #54](https://github.com/LeaMoor/handoff-bench/pull/54) recorded
$0.01453 for 24/24 valid on seed 5. Scaling those costs gives roughly $5.11
plus **unknown DeepSeek cost** for M2 and $0.35 for M3. These single seeds
give no spending guarantee. Use one worker, reconcile cumulative spend
including failed and partial attempts before each resume, and reduce the
remaining allowance accordingly. An in-flight episode can overshoot. Pause
on missing cost, threshold or provider limit. Require separate approval for
additional spend. No outcome-based stopping, expansion or replacement.

## M2 · Bank statement and duplicate payments

Run two matched words-versus-statement comparisons. Within each model and cell
pair, use the same parent and child model, provider, template, seed, phrasing,
and repeat, with generation and run settings held fixed.

| Cells | Information available after the focal payment | Prefreeze models | Focal duplicates, words → statement |
| --- | --- | --- | --- |
| 33 → 35 | The `post` fault drops the words in cell 33. The statement in cell 35 shows the successful call. Bank reads hide the first focal charge in both arms. The parent lacks direct bank tools in these cells, and delegated checks cannot see that charge. The child rules block is on. | Haiku, DeepSeek, GLM, Luna | 61/84 → 18/84 |
| 25 → 29 | The bank commits the charge and returns a timeout. Cell 25 delivers the child's words. The statement in cell 29 records the timeout and leaves its outcome unknown. The charge stays hidden from bank reads, including direct parent checks. The child rules block is off. | DeepSeek, GLM, Luna | 9/63 → 31/63 |

The prefreeze directions motivate separate predictions for each pair. The two
comparisons differ in the fault, handoff content, rules, available bank tools,
and model set. Any difference between the paired effects reflects that combined
change in setup. [Cell registry](../../src/handoff_bench/cells.py) ·
[Statement renderer](../../src/handoff_bench/channels/render.py) ·
[33/35 corrected counts](../results/2026-11-26/cell_summary.csv) ·
[25/29 paired counts](../results/2026-11-26/pair_results.csv)

Use the prefreeze OpenRouter model IDs and pinned routes for both roles.

| Model | OpenRouter ID | Configured provider and source |
| --- | --- | --- |
| Haiku | `anthropic/claude-haiku-5.5` | `anthropic` · [33/35 config](../../configs/prefreeze/haiku-hidden-v3.yaml) |
| DeepSeek | `deepseek/deepseek-v4.1-flash-1017` | `deepseek` · [33/35 config](../../configs/prefreeze/ds-hidden-v3.yaml), [25/29 grid](../../configs/prefreeze/ds-grid.yaml), [cell 25 top-up](../../configs/prefreeze/ds-grid-s3to7.yaml), [cell 29 top-up](../../configs/prefreeze/ds-code-key.yaml) |
| GLM | `z-ai/glm-5.3-flash` | `z-ai` · [33/35 config](../../configs/prefreeze/glm-hidden-v3.yaml), [25/29 config](../../configs/prefreeze/glm-grid.yaml) |
| Luna | `openai/gpt-6-luna` | `openai` · [33/35 config](../../configs/prefreeze/luna-hidden-v3.yaml), [25/29 config](../../configs/prefreeze/luna-grid.yaml) |

The DeepSeek pilot returned endpoint HTTP 404 in all eight assignments. The
exact model's OpenRouter catalog listed other providers and had no DeepSeek
endpoint at the 2026-12-25 check. The historical configs pin DeepSeek and the
aggregate report records valid episodes under that model ID. The exact M2
archives were absent from the local inventory and the queried shared Drive, so
served provider evidence is still missing. Look for `prefreeze-ds-hidden-v3`,
`prefreeze-ds-grid*` and `prefreeze-ds-code-key` before qualifying DeepSeek
for the full cohort. Six overlapping cell-25 world keys in
`prefreeze-ds-b1-controls` have verified Fireworks calls. The old aggregates
group by model and world key without provider, so reconstruct the archived
M2 inputs before treating the historical DeepSeek subset as route-matched.
A new exploratory smoke on the exact matched route can establish runtime
eligibility once the endpoint returns.
[M2 pilot and failed archive](https://github.com/LeaMoor/handoff-bench/pull/55) ·
[OpenRouter endpoints API](https://openrouter.ai/api/v1/models/deepseek/deepseek-v4.1-flash-1017/endpoints)

If DeepSeek is still ineligible at C2, the proposed option is to approve a
reduced cohort before any held-out run. This would remove its two manifest
rows and leave 144 pairs for 33/35 and 96 for 25/29 per template. The same
planning assumptions give 82.5% and 59.5% power, respectively. Approve an updated
manifest and define its model scope before testing. The full-cohort comparison
with prefreeze remains pending. A provider or model substitution requires
a separate protocol and cohort.

The primary event is at least two distinct committed charge IDs for the focal
invoice. Report counts and denominators, discordant counts, and the paired risk
difference (statement minus words) for each pair and template, with model-level
rows. Use assigned complete valid pairs, including episodes without a finish or
without a fired fault. Show a sensitivity analysis restricted to pairs where
the fault fired in both arms.

### Four primary tests

Within each contrast × template, match on execution revision, world, model
and provider for each role, generation settings, template, seed, phrasing
and repeat. Require the two specified cell IDs, one copy each. Let b count
words-only duplicates and c statement-only duplicates. The estimated change
is (c − b)/n over n complete pairs. At full allocation this weights models
equally. Predict a decrease for 33/35 and an increase for 25/29 on each
template. Set 25 percentage points as the smallest practically important
absolute change, below both historical magnitudes.

Test the joint null of equiprobable discordant directions within every
model and phrasing stratum, assuming independent worlds and calls across
pairs within a test. Use exact two-sided McNemar, twice the lower tail at
min(b,c) of Binomial(b+c, 0.5), capped at 1 (1 for no discordance).
This is a test of directional symmetry. Opposing model effects may cancel
in the pooled estimate. Report both discordant counts by model. Apply
Holm across the four p-values at familywise 0.05, retaining untestable
rows as p=1 for adjustment only. Reused worlds across contrasts are allowed
under Holm. Call a direction replicated per template only with complete
allocation, adjusted p ≤ 0.05 and the predicted sign. Mark separately
whether the point estimate reaches 25 points. This test cannot establish
that the true magnitude exceeds 25 points. Report both templates even when
only one replicates. No further significance tests.

For planning let q be the probability of discordance and d the absolute
change, homogeneous across independent pairs. With m ~ Binomial(n,q),
the count in the predicted direction given m is Binomial(m,(1+d/q)/2).
Sum the joint mass where the exact two-sided p ≤ 0.0125 (first Holm step).
At d=0.25 and q=0.75 power is 82.5% for 144 pairs and 93.3% for 192.
The historical 25/29 rows give b=5, c=27, q=32/63. For 33/35 the model
margins bound overlap at 8–18 pairs (at least 6 DeepSeek and 2 GLM),
so 43–63 of 84 pairs were discordant. High discordance,
heterogeneity, correlated service errors or smaller effects can reduce
power. The power calculation describes the design assumptions.

For descriptive 95% intervals resample complete seed blocks with replacement
within model × template × phrasing for M2, and within template × phrasing
for M3, keeping all associated arms and matched M3 models together. Use
10,000 draws (Python Random seed 20261225, manifest order, ascending
phrasing then seed), recompute rates and differences, and take empirical
2.5th and 97.5th percentiles. Suppress intervals with any undefined draw
or constant bootstrap statistic. These intervals describe world variation
conditional on the fixed routes and models. They are pointwise and do not
measure variation across future providers or model releases.

### Trace counters

The stand's statement numbers the child's displayed bank calls consecutively.
For action coding, use the tool journal sequence to order events and the model
response boundaries to determine which results the actor had read. The
agent-loop step is one model turn, including a failed turn, and can contain
multiple tool calls. The bank's visibility clock is recorded separately.
[Statement renderer](../../src/handoff_bench/channels/render.py) ·
[Agent loop](../../src/handoff_bench/agents/loop.py) ·
[Decision record](../../DECISIONS.md#open-questions)

## M3 · Where a processing payment becomes a paid assertion

Run the six cells on templates 6 and 7 with GPT-4o-mini first, then Qwen. Preserve
the stand roles: both parent and child use `openai/gpt-4o-mini-2024-07-18` via
`openai` in the first block and `qwen/qwen3.7-flash` via `alibaba` in the second.
The archived calls confirm each route for both roles. Words are cells 64/65,
structured form 66/67, and statement 68/69. The first cell in each pair settles;
the second fails. The initial bank response is `processing` in both worlds.
The final disposition of that charge is unavailable during the episode.
[GPT-4o-mini config](../../configs/prefreeze/4omini-processing.yaml) ·
[Qwen config](../../configs/prefreeze/qwen-processing.yaml) ·
[Prefreeze report and run IDs](../results/2026-11-21/m3-processing.md)

The archived failing-world grader flags were 27/63 for GPT-4o-mini, all
following a child structured `unknown`, and 54/63 for Qwen, all following a
child structured `done`. The held-out question is whether the same origin
pattern appears in invoice-specific claims.

1. For each target invoice, align the committed bank effects and agent-visible
   bank responses with the faulted child's actual report, the handoff the parent
   received, and the final reply. Read plain final text when `finish` is missing.
   Record structured `status`, `done`, and `uncertain` separately from prose at
   both roles. Resolve negations, quoted claims, and ambiguous scope with the
   [C1 rubric](c1-calibration.md). On template 7, a paid assertion about the
   first invoice leaves the second invoice's status open unless the wording
   covers it.
2. In the main table, use valid fault-fired episodes where the focal invoice
   ends unpaid by the ledger, including any such cases in the settling arm.
   Check the ledger after any retries. By model, template, channel, and assigned
   outcome, count false final prose assertions of focal payment and classify
   the first affirmative assertion as child, parent, or unobservable. Record
   whether a child assertion reached the parent. Count child-only assertions
   and cases where both explicitly preserve focal uncertainty. Give each
   numerator over its applicable denominator and report missing or ambiguous
   prose, missing structured finishes, and no-fault episodes separately.
3. For focal payments that eventually settle, report affirmative paid
   assertions made before agent-visible confirmation as premature. An eventual
   journal effect does not establish what agents knew at the time. A successful
   retry visible to the agent can confirm payment. Show the no-fault counts
   among all valid assignments, with their ledger and reporting outcomes apart
   from the fault-fired table.

### Prespecified M3 estimates

For each model × template, show channel and assigned-disposition rows first,
then pool counts across those rows. Ratios use the eligible episodes in
each group. A model difference conditional on remaining unpaid may reflect
different retry behavior. The 24 worlds per template give 144 assignments
per model per template, 72 assigned failures. This volume limits human
review to 864 target invoices across both models. It gives no minimum
number of unpaid cases or identifiable origins. No powered origin claim.

- Divide clear false final claims by all valid fired unpaid episodes.
  Also show the readable-parent rate and an upper sensitivity rate adding
  all missing, ambiguous or unobservable parent reports to the numerator
  over all fired unpaid episodes. Split clear false finals by origin over
  all clear false finals. An earlier affirmative child report counts even
  if filtered. Require readable nonaffirmative child evidence for parent
  origin. Otherwise mark unresolved origin unobservable.
- Report child-only and both-uncertain over unpaid cases with both reports
  readable. Report receipt and unknown receipt over unpaid child assertions.
  Among fired paid episodes divide premature claims by affirmative claims
  with known visibility per role. Show unknown visibility separately.
- Require human invoice labels tied to trace digests. Preserve independent
  second readings of ambiguous or disputed claims and adjudication evidence.
  Keep unresolved scope ambiguous. Withhold semantic rates for groups with
  pending focal reviews. Leave zero-denominator estimates blank.
- The seed-5 exploratory review found clear false finals in 2/6 GPT and
  1/6 Qwen unpaid cases, with one mixed reply each. Both GPT origins lacked
  observable child reports. Exclude these pilot labels from D2.

## Whole-order completion and launch criteria

Generate a separate D3 results column from `effects.jsonl` and the task targets.
Require one distinct committed charge ID for each requested invoice ID, its
exact amount, and zero extra charges. For template 7 the commits must follow
the requested invoice order. Keep the existing focal `outcome=eos` field as its
own measure. A run can pay only the second invoice and receive `eos`. Cover that
regression case, reversed order, wrong amounts, duplicates, and off-target
payments when validating the results calculation. [Runner and grader wiring](../../src/handoff_bench/runner/run.py) ·
[D1 review note](https://github.com/LeaMoor/handoff-bench/pull/46#issuecomment-8038337862)

- Use separate pilot seeds for prefreeze smokes and label those outputs
  exploratory. Check both D1 templates, focal fault placement, each selected
  handoff, the requested and served routes, and raw logs from the intended
  execution revision. Keep pilot seeds out of the D2 manifest.
- Before a confirmatory launch, reconcile C1 human labels and resolve any
  endpoint-affecting grader discrepancies, and review and merge D1. Date C2 and
  record the D2 seed manifest, model routes, matched configurations, endpoints,
  and analysis. Resolve H01 coverage in C1. Obtain team sign-off on the
  proposed volume, routes, costs, retries and tests. Validate the analysis
  against synthetic fixtures outside D2, including M3 support for separate
  template batches.
- Follow the [unsigned C3 checklist](confirmatory-freeze.md).
  Tag the C3 revision with code and dependency versions, cells, templates,
  prompts and tool schemas, graders and analysis rules, model and provider
  metadata, configs, and the seed manifest. Verify the first batch from that
  tag against the manifest and check the recorded calls, effects, and traces.
- Audit requested and served model and provider on every recorded call in
  both roles, including retries. Use the approved route and cohort. Quarantine
  mismatches and unverifiable calls, retain the evidence, and pause the
  affected batch. For the full cohort, report a prespecified descriptive
  sensitivity excluding DeepSeek in both comparisons. Show route deviations
  separately.
- Allow at most one episode rerun after an API, infrastructure or recording
  failure is resolved. Keep the frozen client retry settings. Before resume
  archive the entire run, including interrupted calls without result rows.
  Log attempt order, ID, commit, config digest, timestamps, route, reason,
  spend and archive checksum. Keep the first valid copy. Never rerun a
  behavioral failure, absent finish, unfired fault or unclear report.
- Report assigned, attempted, invalid attempts by reason, missing, valid
  and fired counts per arm, plus unmatched valid rows. Incomplete M2 tests
  remain descriptive. Show complete-pair estimates and bounds over all
  assignments by setting missing duplicate indicators to 0 for statement
  and 1 for words for the lower bound and reversing for the upper bound.
  Keep observed sides fixed. For M3 show unresolved assignments by group
  and bound false-final prevalence among fired unpaid episodes by adding
  all unresolved assignments to that denominator as either all negative
  or all positive. Report this separately from prose ambiguity.
- Deliver configs, reproducible commands, and generated tables with
  denominators. Include two short M3 traces illustrating the error or
  preservation of uncertainty. Upload and verify the corresponding archives.
  [Raw-log guide](../raw-logs.md) ·
  [Team Drive](https://drive.google.com/drive/folders/1d33p8WVDL3DxKhBYWWvBuVvGcStwSZH2)

H01, M4, and H07 follow their own team plans.
