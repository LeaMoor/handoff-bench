# C3 stand freeze record

Status **pending**. This record covers Artur's stand M2 and M3 series.
[Two-day plan](https://github.com/LeaMoor/handoff-bench/pull/47) ·
[C1 calibration](c1-calibration.md) · [C2 protocol](confirmatory-protocol.md)

| Required evidence | Record |
| --- | --- |
| C1 calibration closeout | Link to the human adjudication, H01 coverage decision and any recheck of a primary endpoint |
| Reviewed execution revision | Full commit SHA containing the reviewed generator, endpoints, configs and analysis, with CI run link |
| Approved C2 and D2 inputs | Review reference and approval date, protocol and seed-manifest paths, count of assigned episode IDs, and route/cohort decision |
| Frozen runtime | Dependency lockfile, Python version, executor, model IDs and allowed provider routes for both roles |
| Frozen behavior | Paths to the cell registry, templates, prompts, tool schemas, graders and analysis used at the execution commit |
| Pilot launch evidence | Links to the verified [M2](https://github.com/LeaMoor/handoff-bench/pull/55) and [M3](https://github.com/LeaMoor/handoff-bench/pull/54) archives and the pinned-route eligibility decision |
| Tag and run verification | Annotated tag and resolved commit SHA, followed by the first batch ID, verified archive link and inventory hash |

1. Review and merge the required execution changes. Resolve calibration issues that
   affect an endpoint and record the team's approval of the stand protocol and assignment list.
2. Record the approved inputs and tag the exact reviewed execution commit. Record the
   resolved tagged commit in the handoff so another runner can check it independently.
   The frozen inputs include the seed manifest and any analysis settings used for the run.
3. Before analyzing the first batch, match its assignment IDs, execution revision, configs
   and served routes to the freeze. Inspect fault placement and trace, call and effects
   evidence. Archive attempts, including partial and invalid ones, and verify the uploaded
   checksum. Stop for reconciliation if the revision, assignment or route differs.
   [Raw-log guide](../raw-logs.md)

The pilot archives use seeds 4 and 5 and remain available for exploratory analysis.
