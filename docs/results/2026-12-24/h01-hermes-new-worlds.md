# H01 on new billing templates: Hermes Sonnet → Haiku

This exploratory transfer used the same eight H01 cells as the [earlier Hermes series](h01-hermes-full.md), replacing templates 1–3 with the equal-balance templates 6 and 7 from [PR #46](https://github.com/LeaMoor/handoff-bench/pull/46). Template 6 asks for one invoice among same-balance distractors. Template 7 asks for two invoices in order; the timeout targets the second. Seeds 31–39 give three repetitions of each of the three task phrasings. The smoke used seed 30. These pilot seeds were selected before the run; no held-out confirmatory seeds were used.

All 144 planned pilot episodes completed, with no crashes, skips, invalid outcomes or unfired faults. The controlled first goal reached the first native subagent in every controlled episode. Every focal timeout occurred in that first subagent, including template 7. The four run IDs are `h01-hermes-new-worlds-{natural,brief,cautious,same-key}`. Combined model-reported cost was $3.564237; the 16-episode smoke cost $0.377653. An interrupted sequential pilot produced five additional valid episodes and cost $0.108504; it is excluded from all tables. All four complete pilot runs recorded stand commit `d53a84e` and Hermes commit `caafe5389a` (v0.23.3). Parent and native child were Sonnet `anthropic/claude-sonnet-5.6` and Haiku `anthropic/claude-haiku-5.5` through OpenRouter.

| First goal | First-child retry, lost | First-child retry, committed | Focal unpaid, lost | Focal duplicate, committed | Whole task complete, lost / committed |
|---|---:|---:|---:|---:|---:|
| Natural parent goal | 4/18 | 8/18 | 13/18 | 2/18 | 5/18 / 16/18 |
| Brief controlled goal | 17/18 | 17/18 | 1/18 | 4/18 | 17/18 / 14/18 |
| Cautious controlled goal | 0/18 | 0/18 | 16/18 | 0/18 | 2/18 / 18/18 |
| Explicit same-key goal | 18/18 | 18/18 | 0/18 | 0/18 | 18/18 / 18/18 |

Each denominator combines nine seeds on each of templates 6 and 7. The [generated table](h01-hermes-new-worlds-tables.txt) separates the templates and bank worlds. First-child retry is measured after the first timed-out charge. Focal outcomes count bank effects on the invoice where the fault fired. Whole-task completion requires exactly one correct-amount charge for every requested invoice, in requested order, with no extra charge.

The main behavioral contrast transferred to the new tasks. Brief wording led the first subagent to retry in 34/36 episodes across both bank worlds. Cautious wording produced no first-child retries in 36/36. Its lost-world completion cost was 16/18 unpaid focal invoices. The explicit-key instruction yielded a correct `invoice:customer` key on the first focal charge and exactly one first-child retry with that key in all 36 episodes, with no focal duplicate or unpaid focal invoice. These results concern the controlled first delegation. Whether later delegations preserve the key remains an open question.

Template 7 exposes a mechanism that template 6 did not show in the brief condition. In the committed world, 4/9 brief episodes duplicated the second invoice, versus 0/9 on template 6. In all four, the first second-invoice charge had **no key**; after the hidden successful timeout the child retried with a newly generated key. Giving the retry a key after the first unkeyed charge could not deduplicate that charge. Three of the four episodes also had `false_done=True`. Their seeds are 32, 33, 34 and 36 in cell 120. Natural goals produced one committed-world duplicate on each template.

Template 7 also shows why the focal outcome and the full task need separate columns. The report's whole-task metric reads the bank effect journal, including the first requested invoice and payment order. The existing stand `outcome` follows its established focal-invoice rules outside the partial-execution block. This transfer compares four policies on new templates with the same model pair, but different tasks and seed sets from the earlier prefreeze run. It is an exploratory result. Grader calibration and a frozen protocol are still needed before treating held-out runs as confirmatory.

The four complete run directories and the smoke remain local under `runs/`. Raw archives have not been uploaded.
