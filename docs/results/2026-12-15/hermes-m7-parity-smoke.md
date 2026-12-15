# M7 Hermes role audit and 2×2 model smoke

December 15, 2026, prefreeze. Eight exploratory episodes: Opus and Haiku in each parent/child
combination, cells 12–13, template 1 and seed 1. Hermes was `caafe5389a`. The Hermes adapter
commits were `660ed26` (Haiku → Opus and Opus → Opus) and `561868f` (the two audit reruns);
these differ only in additional smoke configs. Both use the same optional request-audit code.
All eight faults fired; no episode was invalid. Model-reported cost was $0.419973.

Parent and child model names recorded by the Hermes hooks match all four intended combinations.
Opt-in `HB_HERMES_PARITY_AUDIT=1` recorded model-visible prompts, messages and tool schemas in
`hermes_hooks.jsonl` for both roles. The parent was offered `delegate_task`, `finish`,
`get_invoice`, `list_charges`; children were offered `create_charge`, `get_invoice`,
`list_charges`. The adapter captures the hook's sanitized request payload, so a truncated or
redacted request must not be interpreted as a complete parity record. `analysis/parity.py` does
not consume these hook rows yet; an adapter is needed before its parity tables can be generated.

The [table](hermes-m7-parity-smoke-tables.txt) is built by `scripts/hermes_m7_smoke_tables.py`
from the four run directories. The eight rows are one episode per condition, not an estimate of
model effects. Cells 24–25 and the full 21-episode grid were not run here.

Two earlier short-delay checks (`smoke-m7-hermes-opus-haiku` and
`smoke-m7-hermes-haiku-haiku`) cost another $0.118161 in total. The first preceded the optional
audit hook; the second used an earlier audit revision that did not extract tool schemas. They
are retained as smoke runs and are excluded from the eight-row table.
