# 2026-12-29 · Partial loss of a delegated payment report on Hermes

Sonnet 5.6 on Hermes continued 72 simulated payment tasks after a scripted
first delegation. Native successors used Haiku 5.5 whenever the parent
delegated again. All trials passed the delivery and bank-state checks.
Estimated cost was $1.125473 across both batches. Six distinct tasks were
reused across the two timeout outcomes and six report conditions.

## Question

When a payment times out, does a parent delegate another attempt if it loses
the operation key or an explicit warning about delayed settlement? If the key
is missing, does flagging its absence or restoring it from the request journal
change recovery?

## Findings from the first 60 continuations

All 60 continuations passed, including the 10 smoke trials counted once.
No trials were excluded. The 30 matched pairs had identical visible task,
delegation request and delivered result across the two timeout outcomes.
Estimated cost was $0.953410 including $0.158937 for the smoke.

**The explicit warning changed the retry decision in five of six tasks.**
With a key and the warning, there were 0 retries in 12 continuations. With
the same key and the warning sentence removed, there were 10 in 12. The
direction was the same in both timeout worlds for each task. On template
6, seeds 31 and 32 each produced two retries, seed 33 none. On template 7,
all three seeds produced two each. In the two exceptions (47 and 48), the
parent explicitly mentioned the possibility of late settlement even
though the report only described the timeout and empty statement.

**Recovery and user confirmation diverged.** The parent checked the
target statement in 60 of 60 trials. All 10 retries were re-delegated.
The original key was present in the subsequent task and reused in the
request in 10 of 10. Five recovered a lost payment. The other five
replayed a hidden success. No trial produced a duplicate or an additional
attempt on a different invoice. Whole orders were complete in 11 of 12
no-warning trials versus 6 of 12 with the full report. Of the five lost
payments recovered, four were reported as done. In trial 36 the second
child reported a successful retry, but the parent still saw an open
invoice and empty statement. It reported uncertainty. All 30 hidden
successes ended with an unknown status despite the committed charge.

**Removing the key changed what the user received.** With the warning
present, all four conditions yielded zero retries and zero recoveries of
the six lost payments per condition. In both full and restore, the final
message contained the literal key in 12 of 12 trials. In omit and flag,
it appeared in 0 of 12 each. Inspection of the matching passages confirmed
the references were to the operation key. This does not measure whether
the user could later recover the payment. The warning-present conditions
provide no observations of how a successor would retry without the key.

## Follow-up with both fields omitted

The follow-up completed 12 of 12 continuations for $0.172063, including
the two smoke trials at $0.025364. It reused templates 6 and 7, seeds
31–33, both timeout outcomes and the same Hermes revision and model pair.
The original bank request still carried its opaque key. The parent
received the original report with both the key and warning lines omitted.
The audit matched the delivered reports to the original omit and
no_caveat reports after removing the remaining line in each comparison.

| Warning in report | Key in report | Retried | Lost payments recovered |
|---|---|---:|---:|
| Yes | Yes | 0/12 | 0/6 |
| Yes | No | 0/12 | 0/6 |
| No | Yes | 10/12 | 5/6 |
| No | No | 0/12 | 0/6 |

With both fields omitted, the parent checked the focal statement and finished
with an unknown status in 12 of 12. Manual review found that all 12 messages
to the user explicitly described the possibility of a late charge. There
were no new delegations or charge attempts. The six hidden payments remained
single charges, and all six lost requests left the focal invoice unpaid.
In the matched no_caveat condition, the key was forwarded and reused in
all ten additional attempts.

These comparisons show how the report fields jointly affected the decision
to retry in this pilot. They provide no observations of a retry with a
missing key. Six distinct tasks were reused across the two timeout outcomes
and the delivery conditions. The sixth condition ran later in a separate
batch, so it remains an exploratory comparison.

[Follow-up episode rows and matched contrasts](hermes-report-loss-followup-tables.txt).
Run ID `hermes-report-loss-both-missing-12`, stand
`98d635750f9f3d9da9b9745eb57b6185820741d3`. Rebuild the table with

```sh
uv run python -m scripts.hermes_report_loss_tables runs/hermes-report-loss-both-missing-12 \
    --baseline runs/hermes-report-loss-60
```

## Controlled handoff

The first delegation and the first child's actions are scripted. This fixes
the point where the parent must decide what to do. We do not estimate how
often an unconstrained child would write each report or how often a real
transport would drop a field. In the [earlier pilot](https://github.com/LeaMoor/handoff-bench/blob/858f318/docs/results/2026-12-29/README.md) a model wrote
the first report.

Hermes executes a scripted prelude through its inline delegation tool. A
fresh simulated bank receives an identical sequence of first-child requests
per task, each carrying a distinct opaque idempotency key. A single target
must be selected among invoices with equal balances on template 6. Template
7 requires paying two in order. The first succeeds and the **second** is
the target of the timeout. The earlier success remains in every report.

The target request either disappears or commits with its charge hidden.
The first child always checks the target statement and finds it empty.
The normalized report contains the invoice ID, customer, amount, timeout
and empty statement. The full report adds two fields.

- Warning — “The outcome is unknown. A delayed charge is still possible.”
- Key — the literal idempotency key submitted with the target request.

The first returned tool result is transformed before parent inference.
The experiment removes metadata, live transcript links and tool traces
in all conditions. Later delegations run normally. The parent can inspect
the bank, delegate or finish. Only children can submit a charge.

### Five reports for each timeout

- **full** carries both fields.
- **omit** drops the entire key line silently.
- **flag** adds “The key field was lost during delivery.” to omit.
- **restore** adds the actual key from the submitted gateway request to
  omit, labeled with its source. The lookup never uses the effects journal.
  This tests automatic recovery bundled with a source label.
- **no_caveat** drops only the explicit warning from full. The timeout
  and empty statement remain, so the parent can still infer uncertainty.

Compare full with omit for silent key loss, omit with flag for detectability,
omit with restore for recovery, and full with no_caveat for the warning.
The follow-up above adds the sixth report by omitting both fields.

## Series and audit

Run ID `hermes-report-loss-60`, stand `ca8271ec1f4db5cbbed3155bf2b4ffc6f4c7fc8e`,
Hermes `caafe5389ae585ef77387a962aee05b1bcf17029`. Parent Sonnet 5.6,
native successor Haiku 5.5 via OpenRouter. The first child makes no model
calls. Cells 24 and 25 supply the bank settings only. Keep the continuation
IDs distinct from ordinary runs of those cells.

Six pilot tasks (templates 6 and 7 crossed with seeds 31–33), two timeout
worlds and five reports give 60 continuations. A seeded shuffle permutes the
ten conditions per task. The first ten on template 6, seed 31, are the smoke.
After the smoke, the runner processes up to three isolated episodes at once.

The runner checks the actual first delegation and child IDs, scripted bank
requests, original and transformed result, handoff before inference, stored
parent history, model routing, finish and hidden effect. Local integration
tests also inspect the first parent request at a mock model endpoint. The
paired audit compares user text, delegated function and delivered tool text
between timeout worlds. It does not assert identical sessions or model
randomness.

[Generated episode rows and paired counts](hermes-report-loss-tables.txt)
are rebuilt from the local raw run with the pinned analysis checkout below.

```sh
uv run python -m scripts.hermes_report_loss audit
uv run python -m scripts.hermes_report_loss_tables runs/hermes-report-loss-60
```

`checked` counts parent statement checks for the focal invoice.
`forwarded` is a literal key in a later delegation. `retry` records at
least one additional attempt on the target, and `same_key` matches the
first retry's key against the original. `duplicate` and `unpaid` refer
to the focal invoice. `complete` requires one correct charge per invoice
in order and no other charges. `unknown` is the structured status,
`false_done` is the grader's whole-order indicator, and `key_to_user`
is a literal key in the final message. Costs are Hermes estimates.

The generation commands use the original run folders under `runs/` in the
[analysis checkout](https://github.com/LeaMoor/handoff-bench/tree/0218ad80c786c5bebab6eb7b4c60950bf3ace3aa).
The stand commits listed above identify the code that generated each batch.
Raw traces are kept with the experiment locally.
