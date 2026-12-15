# M3 partial execution on Hermes: smoke

December 15, 2026, prefreeze. Five exploratory episodes on Hermes, one per cell 77–81,
using template 4 and seed 1. The parent was Opus 5.5 and native subagents were Haiku 5.5,
both on OpenRouter. The stand was `a7575e8` on `feat/hermes-m3-partial-smoke`; Hermes was
`caafe5389a`. The run cost $0.427871. This checks implementation, not effect size.

The first child is interrupted after one or two distinct target charges. The stand prevents
further calls by that child and the Hermes result hook hides its report. The long-delay
conditions hide the interrupted child's charges; all effects remain in the journal. The cell's
rules are appended to each native child's delegated goal. Unlike our loop, Hermes returns its
own `delegate_task` result wrapper. The configurations and parent prompts are recorded in the
run, so this is not a claim that the two harnesses have identical inputs.

The [generated table](hermes-m3-partial-smoke-tables.txt) comes from
`scripts/hermes_partial_smoke_tables.py runs/smoke-hermes-m3-partial`. The stop fired in all
four treatment episodes. The control and two visible-history episodes paid each target once;
the hidden-history episodes had one and two duplicated invoices. There is one episode per
condition; the comparison is exploratory and cannot establish rates or causal conclusions.

Each interrupted episode logged successful child interruption and report masking. The call
journal contains no later `create_charge` from the interrupted child. Local scripted-model tests
verified visible versus hidden bank reads and a lost report; they do not prove all behaviours of
future Hermes versions. Two other worktrees contain the separate M7 audit and safe-action smokes.
