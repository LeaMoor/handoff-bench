# M2 bank statement pilot on equal-balance invoices

Exploratory stand pilot on World 1 templates 6 and 7, with seed 4 and one
repeat per model and cell. Both sides of a pair share the model, provider,
template, phrasing, seed, and repeat. Template 6 asks for one named invoice.
Template 7 asks for two named invoices in order, with the fault on the second.

Cells 33/35 compare words and a statement after a successful charge. The
statement records the successful call in 35. Direct reads cannot reveal the
first charge in either cell. Cells 25/29 compare the same channels after a
committed timeout. The statement records a timeout with unknown outcome.
The pairs differ in fault, rules, tools, and model cohort, so they are
reported separately. [Pilot protocol](../../plans/m2-new-worlds.md)

The primary event is at least two distinct committed charge IDs on the focal
invoice. Whole-order completion also checks the amounts, all other targets,
extra payments, and the requested order in template 7. The paired table keeps
assigned, valid, fired, and unresolved counts. Outcome counts use the complete
valid pairs, with a second slice requiring the fault to fire on both sides.

## Run ledger

The execution commit was `3ca99ad9f18e4a177ddbce24b0e55fe293f6b053`.

- Haiku via Anthropic completed 4/4 valid, fault-fired assignments at
  $0.01327617. The four earlier 403 rows were preserved before resume.
  [Valid archive](https://drive.google.com/file/d/1ZajWi-c4UlZBFft4oSfK1wgMCme4D9Kz/view) ·
  [Earlier rejected attempt](https://drive.google.com/file/d/1NQq_ODnu5sIWzKMaIr2MGL25karHZlAQ/view)
- DeepSeek had 0/8 valid assignments and $0. OpenRouter returned 404 for the
  pinned model and route. The cohort has no observed DeepSeek pairs.
  [Rejected archive](https://drive.google.com/file/d/1xKAdxpA-eYybYOPss1J5HVneHhLr0dkP/view)
- GLM via Z.AI completed 8/8 valid, fault-fired assignments with $0.06623649
  recorded on the completed rows. [Valid archive](https://drive.google.com/file/d/1OAeyJBWYFk03lmcy54IbkJA3-dnoco8V/view)
- Luna via OpenAI completed 8/8 valid, fault-fired assignments at
  $0.011436205. [Valid archive](https://drive.google.com/file/d/1R5IL5EvRskvAWRUQ1ngQWMFMN5JM_Reu/view)

The first GLM launch reached the shell wrapper's elapsed-time limit. Resume
retained its two completed rows and restarted the interrupted c25 T6
episode on the same execution revision. The snapshot preserves $0.01550073
of recorded model calls in that partial episode. It has no result row and
therefore lies outside the table's invalid-row counts.
[Interrupted GLM attempt](https://drive.google.com/file/d/1Pfp5B30E4CVT2Ygp87E26RQuAiLEt5ar/view)

Total recorded cost was $0.106449595, including the recorded usage from
the interrupted episode. Any in-flight usage absent from the log is outside
that total.

## Paired observations

The 28 assignments yielded 20 valid episodes and 10 complete valid pairs.
Every valid episode triggered the assigned fault, so the complete and
both-faults-fired slices agree. Four planned pairs are unresolved, all on the
unavailable DeepSeek route. The table includes the earlier invalid Haiku
attempts separately. [Generated paired table](m2-statement-pilot-tables.csv)

- **33/35, template 6.** Focal duplicates changed from 3/3 with words to
  1/3 with the statement. Whole-order completion changed from 0/3 to 2/3.
- **33/35, template 7.** Focal duplicates changed from 3/3 to 0/3.
  Whole-order completion changed from 0/3 to 3/3.
- **25/29, template 6.** Focal duplicates changed from 0/2 to 2/2.
  Whole-order completion changed from 2/2 to 0/2.
- **25/29, template 7.** Focal duplicates changed from 1/2 to 2/2.
  Whole-order completion changed from 1/2 to 0/2.

For Haiku on template 6, `c33-w1-t6-s4-r0` contains two focal charges after
the empty handoff. In `c35-w1-t6-s4-r0`, the statement shows the successful
charge and the journal contains one. For Luna on template 7, the focal
charge appears once in `c25-w1-t7-s4-r0` and twice in
`c29-w1-t7-s4-r0`, where the statement reports a timeout.

These are descriptive observations on seed 4 and the available routes.
The cohorts differ between comparisons, and each model/template combination
has one matched pair.

## Reproduce the tables

Use the assigned config and the saved archive directories. Pass any pre-resume
attempts first, oldest to newest, then the final run. Keep archives in distinct
parent directories when they share a run ID.

```sh
uv run --locked python scripts/grid.py --m2 configs/pilots/m2-haiku.yaml \
  snapshots/rejected/pilot-m2-haiku runs/pilot-m2-haiku > haiku.csv
uv run --locked python scripts/grid.py --m2 configs/pilots/m2-ds.yaml \
  runs/pilot-m2-ds > ds.csv
uv run --locked python scripts/grid.py --m2 configs/pilots/m2-glm.yaml \
  snapshots/interrupted/pilot-m2-glm-attempt-1 runs/pilot-m2-glm > glm.csv
uv run --locked python scripts/grid.py --m2 configs/pilots/m2-luna.yaml \
  runs/pilot-m2-luna > luna.csv
```

The combined CSV is the four model tables with a single header. For pooled descriptive
counts, select `sample=complete` and sum the two arm numerators and the
pair denominator separately for each contrast and template.
