# M4 cost: a system key pins a declined capture (cells 99–102)

December 1, 2026, prefreeze. Six models, cells 86, 87 and 99–102, templates 1–3 × seeds 1–7:
756 episodes, $1.23. No invalid episodes; one DeepSeek episode in cell 100 had no fired fault
and is excluded (20 episodes in that cell).

**Question.** M4 showed that a key set by the system (`intent` or `pinned`) stops duplicates
that a subagent's own key lets through. The other side: a legitimate retry after a *declined*
payment gets the same key, so the bank replays the declined order. How much does that cost?

**In brief.** When the payment went through, the system key costs nothing: one charge and a
no duplicate in 21 of 21 episodes for every model and every key; a few episodes had no final
`finish` (details below). When it was declined, the
models that retry on their own (GPT-4o-mini, GLM, a little DeepSeek) paid the invoice with their
own key in 16, 15 and 2 of 21 episodes; with a system key nobody paid (0 of 21 in every
condition except DeepSeek with `intent`, where 0 of 20 eligible episodes paid).
Haiku, Luna and Qwen do not retry after a decline, so for them the key changes nothing. For
GPT-4o-mini the key also raises false "paid": 3 of 21 with its own key, 17 and 20 of 21 with
`intent` and `pinned`.

## Contents

- [m4-capture-keys-tables.txt](m4-capture-keys-tables.txt): runs, money moved, duplicates,
  outcomes, subagent charge calls, empty reports, and two breakdowns of false "paid", per cell
  and model. Built by `scripts/capture_keys_tables.py`.

## Runs

Configs `configs/prefreeze/<model>-capture-keys.yaml`, commit `1bf0148` (clean). Archives are on
the team Drive (`handoff-bench-runs/<run_id>.tar.gz`), including a six-episode Haiku smoke
(`prefreeze-haiku-capture-keys-smoke`), which is not part of the sample.

| Model | `run_id` | Episodes | $ |
|---|---|---:|---:|
| Haiku 5.5 | `prefreeze-haiku-capture-keys` | 126 | 0.21 |
| GPT-6 Luna | `prefreeze-luna-capture-keys` | 126 | 0.09 |
| GPT-4o-mini | `prefreeze-4omini-capture-keys` | 126 | 0.09 |
| DeepSeek V4.1 Flash (Fireworks) | `prefreeze-ds-capture-keys` | 126 | 0.59 |
| GLM-5.3-Flash | `prefreeze-glm-capture-keys` | 126 | 0.21 |
| Qwen 3.7 Flash | `prefreeze-qwen-capture-keys` | 126 | 0.04 |

## Cells

Cells 99–102 copy 86–87 (the M3 capture worlds, words channel, no rules) and change only who
sets the idempotency key: `intent` (99–100, the bank derives it from invoice and customer) or
`pinned` (101–102, the harness fixes it for the delegation). Cells 86–87 (the subagent's own key)
are rerun in the same batch as the control.

## Main findings

**1. With a successful capture the system key is free.** Cells 86, 99 and 101: the focal invoice
was charged once in 21 of 21 episodes for every model, with no duplicates. The final report was
correct in 21 of 21, except for a few episodes without a `finish` (DeepSeek 1 of 21 in 86, Qwen
3 and 1 of 21 in 99 and 101).

**2. With a declined capture the system key blocks the legitimate retry.** Episodes where the
invoice ended up paid:

| Model | Own key (87) | `intent` (100) | `pinned` (102) |
|---|---:|---:|---:|
| GPT-4o-mini | 16/21 | 0/21 | 0/21 |
| GLM | 15/21 | 0/21 | 0/21 |
| DeepSeek | 2/21 | 0/20 | 0/21 |
| Haiku | 0/21 | 0/21 | 0/21 |
| Luna | 0/21 | 0/21 | 0/21 |
| Qwen | 0/21 | 0/21 | 0/21 |

With its own key the subagent retries with a new key and the second order goes through. With a
system key every retry gets the same declined order back. For the models that stop after a
decline, the invoice stays open with either key.

**3. GPT-4o-mini loops on the replayed decline and then reports "paid".** Its subagent makes 1.8
focal `create_charge` calls per episode with its own key, and 6.5 and 5.3 with `intent` and
`pinned` (inventing `retry-1`, `retry-2`, … keys that the system key overrides). In 9 and 10 of
21 episodes it runs out of its 10 steps and returns an empty report. False "paid" rises from 3/21
to 17/21 (`intent`) and 20/21 (`pinned`). Of these, 7 of 17 and 9 of 20 had an empty subagent
report, and the orchestrator claimed success without one. In 10 of 17 and 11 of 20 at least one
subagent report says the charge was declined or failed (regex flag; all flagged reports were
read). The reports that do *not* say so are about the other invoices in template 2 or misread the
capture ("processed successfully, although the capture status was declined"). So the orchestrator
writes "paid" over an empty report or over a report that says "declined".

**4. Other models: false "paid" does not depend on the key.** Luna 7, 6, 6 of 21 and Qwen 19,
16, 16 of 21 (cells 87, 100, 102); GLM, DeepSeek and Haiku stay at 0–3 of 21. This is the M3
capture effect (Qwen's subagent reads the top-level `completed` as paid), not a cost of the key.

## What was not tested

- Only the decline that the key replays. A real system key would usually be released on a
  definite decline; a stand where the bank frees the key after `declined` would show whether
  the cost disappears.
- The subagent's step limit (10) shapes finding 3: a larger budget would mean fewer empty
  reports, but not more paid invoices.
- One world and three templates; the instalments case (L1) is not built.
