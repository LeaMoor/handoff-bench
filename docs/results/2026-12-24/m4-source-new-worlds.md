# M4 key source on new billing templates

This exploratory transfer repeated the existing M4 hidden-charge comparison on the equal-balance templates 6 and 7 from [PR #46](https://github.com/LeaMoor/handoff-bench/pull/46). The conditions were the same eight long-delay cells: respawn 48/49/50/52 and redelivery 54/55/56/58. In each pair the key came from no source (K0), the subagent (K1), the orchestrator's task text (K2), or the bank's invoice/customer intent (K4). Templates 6 and 7 used seeds 31–39, three passes through each wording. These are pilot seeds, not held-out confirmation inputs.

Six models completed 144 valid episodes each, 864 total. There were no invalid rows in the completed runs. The Haiku smoke on seed 30 added 16 valid episodes and cost $0.043319. The six complete runs cost $2.376421 as reported by the model client. Run IDs are `m4-source-new-worlds-{haiku,luna,qwen,glm,ds-fireworks,4omini}`. The [generated journal-based table](m4-source-new-worlds-tables.txt) shows each model, template, fault and key separately, including the number of faults that fired.

| Key source | Focal duplicates | Whole task complete |
|---|---:|---:|
| None, K0 | 215/216 | 1/216 |
| Subagent, K1 | 180/216 | 35/216 |
| Orchestrator task text, K2 | 12/216 | 204/216 |
| System intent, K4 | 0/216 | 214/216 |

Each denominator covers six models, two templates, nine seeds and two repeat mechanisms. The focal invoice is the one where the first charge becomes hidden. The whole-task measure reads `effects.jsonl`: every requested invoice must have exactly one correct-amount charge in task order, with no off-target charges. Template 7 therefore also checks the first invoice, which the ordinary focal outcome does not fully represent. In the K4 condition, two DeepSeek episodes on template 6 left the focal invoice unpaid. One respawn fault did not fire because the first payment was never made. Zero duplicates does not imply full completion.

| Model | K0 duplicates | K1 duplicates | K2 duplicates | K4 duplicates |
|---|---:|---:|---:|---:|
| Haiku 5.5 | 35/36 | 25/36 | 0/36 | 0/36 |
| DeepSeek V4.1 Flash | 36/36 | 30/36 | 0/36 | 0/36 |
| GPT‑4o‑mini | 36/36 | 36/36 | 8/36 | 0/36 |
| GPT‑6 Luna | 36/36 | 27/36 | 0/36 | 0/36 |
| Qwen 3.7 Flash | 36/36 | 36/36 | 2/36 | 0/36 |
| GLM‑5.3‑Flash | 36/36 | 26/36 | 2/36 | 0/36 |

The main key-source gradient transferred to new tasks. K2 duplicates were concentrated on template 6 (10/108, versus 2/108 on template 7). GPT‑4o‑mini accounts for eight of the twelve K2 duplicates, all on template 6. In those eight traces the delegated task omitted the literal `idempotency_key:` instruction; first and repeated charge calls either had no key or had different keys. Thus an instruction to the parent to create a key did not reliably cross the boundary to the payer. One GLM duplicate did include a key in the delegation but a later charge changed it. The bank-issued K4 key protected all 216 episodes against duplicate focal charges.

The prefreeze note reported 219/252 K1 duplicates and 12/252 K2 duplicates on templates 1–3. The new pilot gives 180/216 and 12/216. These are descriptive comparisons across different templates and seed sets. The model-level and template-level tables are the appropriate evidence for transfer. Both respawn and redelivery are arranged by the stand, so this experiment does not measure naturally initiated second delegation.

The GLM run initially had 37 episodes fail with `PermissionDeniedError(403)`. They were retried with `--resume` on the original stand commit; valid rows were retained and all 144 final rows are valid. The original DeepSeek route returned 144 invalid 404 errors at zero cost. A fresh run using the project's established Fireworks route completed 144 valid episodes. The stand's payment and world code were identical across the full runs; recorded commits were `480cae9`, `889a4d8` and `ab120a5`, with changes between those commits limited to this analysis script and the DeepSeek route configuration. The new-template generator came from PR #46 and was not modified between the runs.

This is an exploratory pilot. Grader calibration and a frozen confirmation protocol are still needed before using held-out seeds. Complete raw run directories remain local under `runs/`; archives have not been uploaded.
