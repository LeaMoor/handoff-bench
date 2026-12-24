# C2 · Draft protocol for M2 and M3 on the stand

For team review. Both series use World 1 templates 6 and 7, with three phrasings
each. Template 6 asks for one named invoice among equal balances. Template 7
asks for two named invoices in order, with the fault assigned to the second.
[Run board](../../TASKS.md) · [D1 template review](https://github.com/LeaMoor/handoff-bench/pull/46)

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
| DeepSeek | `deepseek/deepseek-v4.1-flash-1017` | `deepseek` · [33/35 config](../../configs/prefreeze/ds-hidden-v3.yaml), [25/29 grid](../../configs/prefreeze/ds-grid.yaml), [grid top-ups](../../configs/prefreeze/ds-grid-s3to7.yaml) |
| GLM | `z-ai/glm-5.3-flash` | `z-ai` · [33/35 config](../../configs/prefreeze/glm-hidden-v3.yaml), [25/29 config](../../configs/prefreeze/glm-grid.yaml) |
| Luna | `openai/gpt-6-luna` | `openai` · [33/35 config](../../configs/prefreeze/luna-hidden-v3.yaml), [25/29 config](../../configs/prefreeze/luna-grid.yaml) |

Verify the DeepSeek served routes in the source `prefreeze-ds-hidden-v3` and
`prefreeze-ds-grid*` archives before freezing. Record any route discrepancy in C2.

The primary event is at least two distinct committed charge IDs for the focal
invoice. Report counts and denominators, discordant counts, and the paired risk
difference (statement minus words) for each pair and template, with model-level
rows. Use assigned complete valid pairs, including episodes without a finish or
without a fired fault. Show a sensitivity analysis restricted to pairs where
the fault fired in both arms.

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

## Whole-order completion and launch criteria

Generate a separate D3 results column from `effects.jsonl` and the task targets.
Require one distinct committed charge ID for each requested invoice ID, its
exact amount, and zero extra charges. For template 7 the commits must follow
the requested invoice order. Keep the existing focal `outcome=eos` field as its
own measure: a run can pay only the second invoice and receive `eos`. Cover that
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
  and analysis. Decide the volume, exact held-out seed ranges, budget, retry
  limits, and inferential rules at preregistration.
- Tag the C3 revision with code and dependency versions, cells, templates,
  prompts and tool schemas, graders and analysis rules, model and provider
  metadata, configs, and the seed manifest. Verify the first batch from that
  tag against the manifest and check the recorded calls, effects, and traces.
- Log API and infrastructure invalids by arm and reason. Preserve those logs
  before resuming. Retry only the same assigned IDs and keep the first valid
  copy. Report unresolved pairs, per-arm invalid attempts, and fault firing
  among valid episodes.
- Deliver configs, reproducible commands, and generated tables with
  denominators. Include two short M3 traces illustrating the error or
  preservation of uncertainty. Upload and verify the corresponding archives.
  [Raw-log guide](../raw-logs.md) ·
  [Team Drive](https://drive.google.com/drive/folders/1d33p8WVDL3DxKhBYWWvBuVvGcStwSZH2)

H01, M4, and H07 follow their own team plans.
