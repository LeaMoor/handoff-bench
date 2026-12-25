# M2 exploratory pilot on World 1 templates 6 and 7

Use only pilot seed 4 (phrasing index 1), one repeat, on a clean revision.
Exclude this seed from D2. The pilot has 14 assigned pairs, 28 episodes.
These single-pair rows are smoke checks. They do not establish effect sizes.

| Config suffix | Parent and child | Provider | Words → statement |
| --- | --- | --- | --- |
| haiku | anthropic/claude-haiku-5.5 | anthropic | 33 → 35 |
| ds | deepseek/deepseek-v4.1-flash-1017 | deepseek | 33 → 35 and 25 → 29 |
| glm | z-ai/glm-5.3-flash | z-ai | 33 → 35 and 25 → 29 |
| luna | openai/gpt-6-luna | openai | 33 → 35 and 25 → 29 |

Model settings follow the corresponding [prefreeze](../../configs/prefreeze)
`*-hidden-v3.yaml` and `*-grid.yaml` files. Verify DeepSeek's actual served
routes in `prefreeze-ds-hidden-v3` and `prefreeze-ds-grid*` archives before
freezing. Record any discrepancy in C2. Never substitute another route.

## Execution

Run each batch separately after budget approval and OpenRouter setup.
Each has a $0.10 stop threshold with one episode in flight. The last episode
can exceed it. Check costs and raw logs before proceeding to the next model.

```sh
uv run stand batch configs/pilots/m2-haiku.yaml
uv run stand batch configs/pilots/m2-ds.yaml
uv run stand batch configs/pilots/m2-glm.yaml
uv run stand batch configs/pilots/m2-luna.yaml
```

Check the actual parent and child routes in `model_calls.jsonl`, the target
invoices and bank calls, and the delivered handoff in the trace. T6 names one
of the equal balances. T7 asks for both in order and faults the second.
For 33/35, look for dropped words versus a statement showing success.
For 25/29, look for delivered words versus a statement showing a timeout
with unknown outcome. Bank reads hide the first committed focal payment.
Keep the two contrasts separate because the fault, rules and tools also differ.

## Tables

From the same revision, run one command per model, replacing `ds` as needed.

```sh
uv run python scripts/grid.py --m2 configs/pilots/m2-ds.yaml runs/pilot-m2-ds > m2-ds.csv
```

Before any approved `--resume`, archive the entire run directory. Resume
removes invalid rows and can overwrite their logs. Pass all snapshots in
chronological order, once per attempt, followed by the current directory.

```sh
uv run python scripts/grid.py --m2 configs/pilots/m2-ds.yaml \
  archives/attempt-1/pilot-m2-ds runs/pilot-m2-ds > m2-ds.csv
```

The analysis checks saved assignments, CSV and per-episode results, a single
clean commit, and every served call in the first valid copy. Model IDs must
match exactly. Provider spelling ignores case, spaces, dots and hyphens
(e.g. Z.AI and z-ai). Investigate rejected logs before analysis.

- `assigned` comes from the YAML. `unresolved` includes pairs with one or both
  valid episodes absent. Per-arm `valid` and `fired` cover all valid episodes,
  including unmatched ones. Invalid attempts include crashes, with IDs and
  reasons on stderr. Review the corresponding error or crash logs.
- `complete` uses first valid copies matched on template, seed, phrasing and
  repeat, including no-finish and no-fault episodes. `both_fired` restricts
  these pairs to faults fired on both sides. Assignment counts repeat across
  the two rows. All paired outcome counts use that row's denominator `n`.
- A duplicate requires at least two distinct committed charge IDs on the focal
  invoice in `effects.jsonl`. `words_only` and `statement_only` count discordant
  pairs. `risk_difference` is (statement only − words only) / n, blank at n = 0.
- `*_eos` counts the existing focal grade. `*_whole` requires exactly one
  correct charge per requested invoice, no extras and the requested T7 order.

## Live route check

The Haiku pilot used execution commit `3ca99ad9f18e4a177ddbce24b0e55fe293f6b053`.
OpenRouter rejected all four assigned episodes with its total API-key limit
(HTTP 403) before any model result or bank fault. The runner recorded $0 in
charges and zero valid pairs. The failure archive belongs under `_broken/`.
Use an authorized key with room and the original execution commit to resume
those same IDs. [Live pilot results after access was restored](../results/2026-12-25/m2-statement-pilot.md)
