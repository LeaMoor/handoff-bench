# M5 Claude Code pilot handoff

The pilot compares a shared conversation prefix followed by the same question with and without
manual context compaction. Both arms restore the same simulated billing state. The original
runs used Claude Code 2.1.323, Opus as the parent, and Haiku as the subagent.

## Existing runs

Restore `m5-pilot.tar.gz` and `m5-pilot2.tar.gz` from the
[team Drive](https://drive.google.com/drive/folders/1d33p8WVDL3DxKhBYWWvBuVvGcStwSZH2)
under `runs/`. The archives contain the raw streams, the saved summaries and the pair scores.
They use legacy Claude Code native cell IDs. This branch is based on `26bbc4d`, the snapshot
used by the pilot script. Run the pilot from this branch to preserve that numbering.

| Run | Design | Completed pairs | Prefix ended `unknown` |
|---|---|---:|---:|
| `m5-pilot` | Direct question, key stripped, up to 2 filler turns | 12/12 | 9 |
| `m5-pilot2` | Indirect question, subagent key retained, up to 3 filler turns | 7/12 | 4 |

In the first pilot, all nine summaries preserved the unresolved outcome. The two arms agreed
on payment outcome and final status in all nine pairs. Both arms duplicated the payment in
all five eligible pairs where the first charge had already gone through. In the unfinished
second pilot, all four eligible summaries preserved the unresolved outcome. In one pair,
the control paid the invoice while the compaction arm left it unpaid.

## Finish pilot 2

Five pairs remain in the `committed` world. The first charge went through but stays invisible
to bank checks. The missing template and seed combinations are (1, 2), (2, 1), (2, 2),
(3, 1), and (3, 2).

From the repository root, with Claude Code installed and authenticated, restore the archives
and run:

```bash
uv sync
mkdir -p runs
tar -xzf /tmp/m5-pilot.tar.gz -C runs
tar -xzf /tmp/m5-pilot2.tar.gz -C runs
uv run python scripts/m5_pilot.py run m5-pilot2 --worlds committed \
  --key subagent --question indirect --fillers 3 --templates 1 2 3 --seeds 1 2
uv run python scripts/m5_pilot.py tables m5-pilot
uv run python scripts/m5_pilot.py tables m5-pilot2
```

Extract the archives into a checkout that has neither run directory. The script skips pairs
with a saved `pair.json` and starts any interrupted pair from its first turn. Use Claude Code
2.1.323 if available. If the version changes, record the version for each new pair and show
the two version groups separately in the report.

When the second pilot reaches 12 pairs, update its archive on Drive and open a results PR
with both pilots. Report the full pair count, the count whose prefix ended `unknown`, and
any missing compaction events or summaries. Prepare the results PR from current `main`
and cite this branch and the archived inputs for reproduction.
