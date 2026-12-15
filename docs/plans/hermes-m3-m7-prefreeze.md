# Hermes M3 and M7 prefreeze plan

The goal is exploratory prefreeze on Hermes native subagents, not the held-out confirmation.
All series use Hermes `caafe53`, OpenRouter, parallelism 1, and pin the actual stand commit,
models, provider, world, seeds and tools in the run artifacts. The batch stops at its budget or
when token usage is reported without cost. Monitor infrastructure failures; rerun invalid episodes
separately rather than counting them as results.

## First: M3 partial execution

- Opus 5.5 parent and Haiku 5.5 child. Cells 77–81, template 4, seeds 1–7: 35 episodes.
- Cell 77 is the control; 78/79 interrupt after one/two target charges with visible history;
  80/81 use the same thresholds and hide the interrupted child's charges. Record cases where
  the stop was assigned but did not fire, separately from fired episodes.
- Planned budget threshold $5, checked between episodes; a running episode can overshoot. The
  five-episode smoke cost $0.428, so $3 is a rough extrapolation, not a price guarantee.
- Count real bank effects, duplicate and unpaid invoices, the parent's report and whether the
  stop and report mask were verified. Compare visible/hidden conditions by seed, and audit the
  claims against effect logs. The Hermes result wrapper and prompts differ from the stand.
- Write tables from archived artifacts, report limitations, upload raw runs to shared Drive and
  review before using the results as a comparison.

## Next: M7 role parity and models

- Audit the actual parent and child requests with `parity_audit: true`; sanitized payloads can
  be truncated, and incomplete payloads must be flagged rather than treated as complete.
- Candidate grid: Opus/Haiku parent × Opus/Haiku child, cells 12, 13, 24, 25, templates 1–3 ×
  seeds 1–7: 336 episodes. The eight short-delay smoke episodes cost $0.420, equivalent to
  ~$17.64 at the same per-cell rates; this is only an estimate, not a fixed price.
- Candidate configs are `configs/hermes/prefreeze-m7-{haiku-haiku,haiku-opus,opus-haiku,opus-opus}.yaml`.
  Budget thresholds are $1, $6, $6 and $11 respectively; a running episode may overshoot.
- Do not silently combine previous runs with different runtime code or key schema. Decide which
  matched controls are reusable before spending on the full grid.

## Next: M7 wait and escalate

- Candidate paired design: cells 12, 13, 24, 25 versus 103–106, templates 1–3 × seeds 1–7:
  168 episodes on Opus → Haiku. The eight-episode smoke cost $0.401, about $8.41 extrapolated;
  natural use of safe tools and longer turns can change cost. Reuse controls only after checking
  exact conditions, models, code, version and seeds.
- Candidate config `configs/hermes/prefreeze-m7-safe.yaml` has a $12 budget threshold, checked
  between episodes.
- Count `wait` and `escalate` separately from duplicates, skips and reported uncertainty; retain
  cases where the scheduled fault did not fire. Hermes returns its own delegation wrapper.
- The real-model smoke used `wait` but did not choose `escalate`; its stop and reason forwarding
  were verified with a scripted model. Do not claim real-model escalation coverage yet.

## Gate to confirmation

After the selected prefreeze series, calibrate the grader (C1), fix the hypothesis, metrics,
exclusions and sample size in preregistration (C2), then freeze code and versions (C3). New
billing templates and held-out seeds are confirmation work and are not part of these runs.
