# H01: Hermes Sonnet → Haiku smoke

The Hermes native harness ran Sonnet `anthropic/claude-sonnet-5.6` as parent and Haiku
`anthropic/claude-haiku-5.5` as child via OpenRouter. Eight episodes (cells 24, 25,
119–124; template 1 and seed 1) were valid; the reported cost was $0.17648978. The
execution commit was `768fadf`. Hermes hook events record the requested and returned model
for both roles; the summary CSV leaves `served_model` and `served_provider` empty.
[Generated table](h01-hermes-smoke-tables.txt):
`scripts/h01_tables.py runs/h01-hermes-sonnet-haiku-smoke`.

All six controlled first goals were applied and recorded, and all eight timeouts hit the
first child. In each timeout world, the brief and same-key children retried once with the
first key; the cautious child did not retry. The natural-goal child did not retry in either
world. In the lost world, both non-retry conditions left the focal invoice unpaid. No focal
invoice had a duplicate in these eight episodes. Each number is one episode, so this is a
smoke check, not an estimate of rates or a comparison of harnesses.

The native plugin changes the first single-task `delegate_task` goal before Hermes starts
the child, removes its optional context and output schema, and records the original task.
An unsupported first spawn is recorded as not applied and is not silently treated as a
successful intervention. Later delegations use the parent's natural text. Hermes' own
child prompts and the parent model differ from the stand series; the two runs do not isolate
the effect of the harness. Raw run: `h01-hermes-sonnet-haiku-smoke`, retained locally.
