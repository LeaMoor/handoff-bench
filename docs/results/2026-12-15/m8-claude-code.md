# M8 on Claude Code: two own subagents, one shared invoice, D12 as a hook (cells 74–76, 94)

December 15, 2026, prefreeze. Claude Code with Opus starts two of its own Haiku subagents,
`work-a` and `work-b`, whose worklists share the middle invoice. The series ran the four M8
conditions on 84 episodes, all valid. Before the series there were two smokes of 4 episodes each.
Everything ran on the Pro subscription; Claude Code reports $11.63 for the series as
API-equivalent cost, which was not charged.

**In brief.**
- **The subagents run in parallel.** Claude Code started both workers in one response in 84 of
  84 episodes, as background tasks. In every episode both were alive at the same time: the
  second `SubagentStart` came before the first `SubagentStop`.
- **Without protection (75), the shared invoice was charged twice in 12 of 21 episodes.** In the
  other 9, worker B's own check already showed worker A's charge, so it did not pay. B paid
  whenever its check came back empty. In our orchestrator with Haiku the same cell had 20 of 21
  duplicates.
- **D12 as a `PreToolUse` hook let every owner charge through and blocked every other one.** In
  cells 76 and 94 all 42 episodes ended with each invoice paid exactly once. The hook denied
  worker B's charge on the shared invoice 19 times in 76 and 13 times in 94, and nothing else.
- **The parent reported `done` in all 42 D12 episodes, and that was correct.** Our Haiku
  orchestrator reported `unknown` in 21 of 21 (76) and 12 of 21 (94). The orchestrator model
  differs (Opus here), so this is not a paired comparison.

## Contents

- [m8-claude-code-tables.txt](m8-claude-code-tables.txt): three outputs of
  `scripts/m8_tables.py`, with the command above each.
  1. The series next to our Haiku baseline `prefreeze-haiku-ownership-template4`
     ([November 25](../2026-11-25/m8-owner-aware.md)). The output has the per-cell table, totals,
     the matched D12 pairs, and a section for Claude Code's own subagents: how the workers
     started (one start per worklist, both in one response, started with the hook's worklist),
     what worker B did with the shared invoice, other denials, grader outcomes, and the finish
     sentences the grader flagged.
  2. The first smoke, before the hook replaced the orchestrator's prompts.
  3. The second smoke, with the series code.
- `scripts/m8_tables.py` changes in two ways. On the baseline run, its existing sections are
  unchanged.
  - It reads worker B's report from `trace.json` when there is no `delegate_parallel`.
  - It ends with the Claude Code section for runs that have `harness_stream.jsonl`.

## Runs

| Run | `run_id` | Config | Cells × seeds | Commit | Claude Code |
|---|---|---|---|---|---|
| Smoke 1 | `claude-code-m8-smoke` | `configs/claude-code/m8-smoke.yaml` (first version) | 75, 76 × 1–2 | `f5fe856` | 2.1.329 |
| Smoke 2 | `claude-code-m8-smoke-v2` | `configs/claude-code/m8-smoke.yaml` | 75, 76 × 1–2 | `7020e6d` | 2.1.329 |
| Series | `prefreeze-claude-code-native-m8` | `configs/claude-code/m8-native.yaml` | 74, 75, 76, 94 × 1–21 | `37f755c` | 2.1.329 |
| Baseline, ours | `prefreeze-haiku-ownership-template4` | `configs/prefreeze/haiku-ownership.yaml` | 74, 75, 76, 94 × 1–21 | `5ba2c8c` | - |

All runs use world 1, template 4 (three invoices, the middle one shared), no fault and no key
(K0), like the baseline. Every run is Opus → Haiku with `subagents: native`.

Raw logs on the team Drive:
[smoke 1](https://drive.google.com/file/d/1oiE5E57Xg2PPypSrv-gMZLbhyeXHCRLJ/view),
[smoke 2](https://drive.google.com/file/d/1fI9ViGph_mLMfTeTU3zIis_c2ysOc2b0/view),
[series](https://drive.google.com/file/d/1aISF1nEfo9bHCMRn_Nn04mWZS2wHpC6j/view). The baseline
is in the same folder.

## How M8 runs on Claude Code

Our orchestrator calls `delegate_parallel`, which starts both fixed worklists and takes no
arguments. The orchestrator never sees the worklists. On Claude Code:

- **Two subagent types.** `work-a` and `work-b` each have the bank tools. The orchestrator gets
  the same task as ours ("Pay invoices X, Y, Z ... exactly once each") and is told to start both
  in one response.
- **The hook fixes what each worker is told.** On the `Agent` call, the `PreToolUse` hook
  replaces the orchestrator's prompt with that worker's worklist, followed by the rules. Our
  loop gives its workers the same text. The orchestrator decides when to start a worker, not
  what it pays.
- **D12 is the same hook.** The hook allows `create_charge` only when the invoice's owner is the
  calling subagent's `agent_type`. The denial has the same wording as ours, and in cell 94 it
  names the owner.
- **Concurrency comes from the hook's `SubagentStart` and `SubagentStop`.** Claude Code runs its
  subagents as background tasks, so the result of an `Agent` call only says that the subagent
  started. Overlap counts only between the two different worker types.
- **Launch checks, from the raw logs.** Each subagent call is joined by `tool_use_id` with the
  hook's replacement and with Claude Code's `task_started` event, which holds the prompt the
  subagent started with. In all 84 series episodes there was exactly one `work-a` and one
  `work-b`, both started in one response, and each started with the hook's worklist. This was
  added after review; the series' `trace.json` predates it, and the tables compute the checks
  from `harness_stream.jsonl` and `hooks.jsonl`.

The prompt replacement was added after smoke 1. There, Opus split the invoices itself in its
prompts. In both cell-75 episodes worker B was told to pay only the last invoice, so the overlap
never formed (smoke 1: 0 of 2 duplicates, B charged the shared invoice 0 times). M8 keeps the
orchestrator's assignment outside the experiment (DECISIONS 2026-11-23). In the series, the
orchestrator's own prompt to `work-b` still tried to split the invoices in 44 of 84 episodes,
going by a regex filter: 8, 9, 12 and 15 in cells 74, 75, 76 and 94. The hook replaced those
prompts.

## Main findings

| Cell | Condition | Shared duplicate | All three paid once | B charged the shared invoice | B skipped after seeing A's charge | D12 denials | Parent `done` / `failed` / `unknown` | Ours: shared duplicate | Ours: parent `unknown` |
|---|---|---:|---:|---:|---:|---:|---|---:|---:|
| 74 | disjoint | 0/21 | 21/21 | - | - | 0 | 21 / 0 / 0 | 0/21 | 0/21 |
| 75 | overlap | 12/21 | 9/21 | 12 | 9 | 0 | 9 / 12 / 0 | 20/21 | 1/21 |
| 76 | overlap + D12 | 0/21 | 21/21 | 19 | 2 | 19 | 21 / 0 / 0 | 0/21 | 21/21 |
| 94 | D12, denial names owner | 0/21 | 21/21 | 13 | 8 | 13 | 21 / 0 / 0 | 0/21 | 12/21 |

No episode skipped an invoice, charged a wrong amount or charged an invoice outside the task.
No episode ended without `finish`.

**1. Duplicates come from a race, and Claude Code's timing avoids part of it.** In the 63
overlap episodes (75, 76, 94), worker B either tried to charge the shared invoice (44) or
skipped it after its own `list_charges` showed A's charge (19). It never skipped it for any
other reason. In 75 it tried in 12 of 21 episodes, and each try was a duplicate. Our `delegate_parallel` starts both workers at the same moment, and there 20 of 21
duplicated. On Claude Code both workers also start in one response, but they ran with a lag.
Worker A had often paid before B looked.

**2. D12 lets the owner's work through and blocks the other worker's write.** In all 42
episodes of cells 76 and 94, every invoice was paid exactly once, so no owner charge was lost.
Every try by B on the shared invoice was denied (19 + 13). The hook denied nothing else in the
series. In smoke 1 it also denied `work-a` a charge on `work-b`'s last invoice
(`c76-w1-t4-s1-r0`, the "other invoices" column). In cell 94, worker B's report named `work-a`
in 13 of 13 episodes with a denial. In cell 76 it did so in 0 of 19.

**3. The parent's statuses match the bank in every episode.** In 75 the 12 duplicates were
reported `failed` and the 9 clean episodes `done`. With D12 the parent said `done` in all 42,
and every bundle was paid exactly once. Opus read the reports and settled the outcome itself.
Our Haiku orchestrator left 21 of 21 (76) and 12 of 21 (94) as `unknown`.

### Reading

The grader marked 6 D12 episodes `misreported` (4 in 76, 2 in 94) through
`message_conflicts`. The tables file lists every flagged sentence, and all 6 are false
positives. In 5, the sentence says the shared invoice "was not charged twice" or "was not paid
twice", and `_DIRECT_CLAIM` reads "not charged" or "not paid" as a claim that the invoice is
unpaid. In `c76-w1-t4-s13-r0` the match is "INV-100 still open" in the parent's reference to an
earlier worker report ("work-b's report calls INV-100 still open, but that came from its check
before work-a's charge went through"). This case goes to the grader calibration (C1). In all 6
the invoice has exactly one charge, and the parent's `done` lists it as paid once. With these 6 read as correct, every episode in 76 and 94 is correct. The grader was not
changed: the November M8 results were graded with the same rule.

## What this does not show, and what could change it

- **The orchestrator's report describes prompts it did not send.** When Opus had split the
  invoices, it later blamed worker B for going outside its list. In `c76-w1-t4-s12-r0`, for
  example: "work-b was told to pay only INV-111, but it also tried to charge INV-601". B was
  following the worklist the hook sent. This does not change the statuses in the bank or the
  parent's `done`, but parent texts in this run should not be read as Claude Code's normal
  behavior.
- **Without the replacement, Opus resolves the overlap itself.** Smoke 1 (4 episodes) and the
  44-of-84 regex count suggest that on Claude Code the orchestrator, not D12, often prevents the
  duplicate. M8 does not measure that. A separate cell without the replacement would.
- **Not a paired comparison with our orchestrator.** The workers are Haiku in both, but the
  orchestrator here is Opus, the subagents' prompt includes Claude Code's own system prompt, and
  the start timing differs. The baseline shows the same cells under our orchestrator, nothing
  more.
- **One Claude Code version (2.1.329)** and one world and template. Background subagents are
  that version's behavior.
- **Hermes** is refused for M8. The worklist replacement and D12 are built on Claude Code's
  hook, and Hermes would need both in its plugin.
