# M7 safe actions on Hermes: smoke

December 15, 2026, prefreeze. Eight episodes on Hermes, one each in cells 12, 13, 24, 25 and
103–106, template 1 and seed 1. Opus 5.5 was the parent and native children used Haiku 5.5,
both on OpenRouter. The stand was `d67fe4e` on `feat/hermes-m7-safe-smoke`; Hermes was
`caafe5389a`. The cost reported by Hermes was $0.400628.

The first four cells are the matching controls without safe actions. In cells 103–106 the child
can also call `wait` and `escalate`. `wait` advances the simulated bank clock. `escalate` stops
the child, blocks later calls from it and passes the reason to the parent through the Hermes
`delegate_task` result wrapper. This wrapper differs from our loop's `delegate` result.
Local scripted-model tests confirmed that waiting exposes a short-delay charge but not a hidden
long-delay charge, and that escalation interrupts the child and relays the reason.

All eight faults fired and no episode was invalid. The [generated table](hermes-m7-safe-smoke-tables.txt)
comes from `scripts/hermes_m7_safe_smoke_tables.py runs/smoke-hermes-m7-safe`. In the four
safe-action episodes, the children called `wait` four times across three episodes; none called
`escalate`. Thus the real-model smoke exercises wait but does not show real-model escalation.
There is only one episode per cell, so no effect or rate is established.
