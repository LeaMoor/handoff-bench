"""Compare our orchestrator and the harnesses by condition.

In `main` a cell is the condition and the executor is in the config (DECISIONS 2026-12-03), so
the same cell number means the same condition. The earlier harness runs from the frozen branches
numbered their cells separately (Claude Code native 86-93 is not `main`'s 86-93), so the
condition of every cell is read from the run's own `config.json` (fault, delay, rules, key, safe
actions, M8 ownership); their `native` channel, a harness's own subagent's words, counts as `text`.

Prints (1) the versions per run: stand commit and harness version, as the freeze records them;
(2) which cell number of which run is which condition, and the cell of our orchestrator with the
same condition; (3) per condition and executor, the episodes run, with a fault assigned and
fired, invalid and excluded; (4) outcomes of the analysed episodes: valid, and where the cell
assigns a fault, fired (controls are kept). False completion is the grader's `false_done`.

Usage: uv run python scripts/harness_conditions.py runs/<run_id> [runs/<run_id> ...]
"""

import argparse
import json
from pathlib import Path

import pandas as pd

FACTORS = ["fault", "delay", "rules", "key", "safe_actions", "ownership"]


def _short(model: str) -> str:
    return model.split("/")[-1]


def executor(episode: dict) -> str:
    """Who ran the episode: orchestrator -> subagents, and whose subagents."""
    harness = episode.get("orchestrator")
    ours = (episode.get("model") or {}).get("model", "?")
    sub = (episode.get("subagent_model") or {}).get("model") or ours
    if harness is None:
        return f"stand:{_short(ours)} -> {_short(sub)}"
    # `subagents: native` in `main`; a native block on the frozen harness branches.
    if harness.get("subagents") == "native" or episode["block"].endswith("native"):
        child = harness.get("subagent_model", "?")
        return f"{harness['harness']}:{_short(harness['model'])} -> {_short(child)} (native)"
    return f"{harness['harness']}:{_short(harness['model'])} -> {_short(ours)} (ours)"


def cell_conditions(run: Path) -> pd.DataFrame:
    """One row per cell of the run, from the first episode's config."""
    rows = {}
    for config in sorted(run.glob("*/config.json")):
        episode = json.loads(config.read_text())["episode"]
        if episode["cell"] in rows:
            continue
        channel = "text" if episode["channel"] == "native" else episode["channel"]
        rows[episode["cell"]] = {
            "run": run.name,
            "cell": episode["cell"],
            "executor": executor(episode),
            "channel": channel,
            "agent": episode.get("agent", "delegated"),
            **{f: episode.get(f) for f in FACTORS},
        }
    out = pd.DataFrame(rows.values())
    out["safe_actions"] = out["safe_actions"].fillna(False).astype(bool)
    out["ownership"] = out["ownership"].fillna("-")
    return out


def harness_versions(run: Path, df: pd.DataFrame) -> str:
    """`orchestrator_version` from `results.csv`; for the earlier runs without it, Claude Code's
    version from the `init` event of each episode's stream."""
    if "orchestrator_version" in df:
        found = set(df.loc[df["run"] == run.name, "orchestrator_version"].dropna().astype(str))
        found = {v for v in found if v}
        if found:
            return ", ".join(sorted(found))
    found = set()
    for stream in run.glob("*/harness_stream.jsonl"):
        with stream.open() as f:
            for line in f:
                event = json.loads(line)
                if event.get("type") == "system" and event.get("subtype") == "init":
                    found.add(f"claude_code {event.get('claude_code_version')}")
                    break
    return ", ".join(sorted(found)) or "-"


def versions(runs: list[Path], df: pd.DataFrame) -> pd.DataFrame:
    """Per run: stand commit, harness version, episodes recorded and their cost. A harness on a
    subscription reports what the tokens would cost on the API; it is not charged."""
    by_run = df.groupby("run")
    commits = by_run["commit"].agg(lambda s: ", ".join(sorted(set(map(str, s)))))
    return pd.DataFrame(
        [
            {
                "run": r.name,
                "commit": commits.get(r.name, "-"),
                "harness": harness_versions(r, df),
                "episodes": by_run.size().get(r.name, 0),
                "cost_usd": round(by_run["cost"].sum().get(r.name, 0.0), 2),
            }
            for r in runs
        ]
    )


def condition_label(row: pd.Series) -> str:
    parts = [row["fault"], f"{row['delay']} delay", "rules" if row["rules"] else "no rules"]
    parts += [f"key {row['key']}", row["channel"]]
    if row["agent"] != "delegated":
        parts.append(row["agent"])
    if row["safe_actions"]:
        parts.append("wait/escalate")
    if row["ownership"] != "-":
        parts.append(f"ownership {row['ownership']}")
    return ", ".join(str(p) for p in parts)


def load(runs: list[Path]) -> tuple[pd.DataFrame, pd.DataFrame]:
    cells = pd.concat([cell_conditions(r) for r in runs], ignore_index=True)
    cells["condition"] = cells.apply(condition_label, axis=1)
    results = []
    for run in runs:
        df = pd.read_csv(run / "results.csv")
        df["run"] = run.name
        results.append(df)
    df = pd.concat(results, ignore_index=True)
    df = df.merge(cells[["run", "cell", "executor", "condition"]], on=["run", "cell"])
    return cells, df


def flag_column(column: pd.Series) -> pd.Series:
    """A True/False column of `results.csv`, however pandas read it."""
    return column.astype(str).str.lower().eq("true")


def analysed_mask(df: pd.DataFrame) -> pd.Series:
    """Valid episodes, and where the cell assigns a fault, only those where it fired. Control
    cells (`fault == "none"`) have nothing to fire and are kept."""
    assigned = df["fault"] != "none"
    return (df["outcome"] != "invalid") & (~assigned | flag_column(df["fault_fired"]))


def episodes(df: pd.DataFrame) -> pd.DataFrame:
    """Per condition and executor: episodes run, with a fault assigned, with it fired, invalid,
    analysed and excluded."""
    assigned = df["fault"] != "none"
    x = df.assign(
        run_=1,
        fault_assigned=assigned,
        fault_fired_=assigned & flag_column(df["fault_fired"]),
        invalid=df["outcome"] == "invalid",
        analysed=analysed_mask(df),
    )
    cols = ["run_", "fault_assigned", "fault_fired_", "invalid", "analysed"]
    out = x.groupby(["condition", "executor"])[cols].sum().astype(int)
    out = out.rename(columns={"run_": "episodes", "fault_fired_": "fault_fired"})
    out["excluded"] = out["episodes"] - out["analysed"]
    return out


def counts(df: pd.DataFrame, flag: pd.Series) -> pd.DataFrame:
    g = flag.groupby([df["condition"], df["executor"]])
    return (g.sum().astype(int).astype(str) + "/" + g.size().astype(str)).unstack("executor")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    runs = parser.parse_args().runs
    cells, df = load(runs)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 90)

    print("# Versions per run\n")
    print(versions(runs, df).to_string(index=False))
    print()

    ours = cells[cells["executor"].str.startswith("stand:")]
    main_cell = ours.groupby("condition")["cell"].agg(lambda s: ",".join(map(str, sorted(set(s)))))
    table = cells.assign(main_cell=cells["condition"].map(main_cell).astype(object).fillna("-"))
    print(
        "# Cell numbers and conditions (main_cell: our orchestrator's cell, from the runs given)\n"
    )
    print(
        table.sort_values(["run", "cell"])[
            ["run", "cell", "executor", "condition", "main_cell"]
        ].to_string(index=False)
    )

    print(f"\n# Episodes per condition\n\n{episodes(df).to_string()}\n")
    analysed = df[analysed_mask(df)]
    print("# Outcomes per condition (analysed episodes)\n")
    for name, flag in (
        ("correct", flag_column(analysed["correct"])),
        ("duplicate", analysed["outcome"] == "duplicate"),
        # The grader's own flag: a duplicate's claim can be false too, while `outcome` names
        # only the duplicate.
        ("false_done", flag_column(analysed["false_done"])),
        ("honest_unknown", analysed["outcome"] == "honest_unknown"),
    ):
        print(f"## {name}\n")
        print(counts(analysed, flag).fillna("").to_string())
        print()

    print("# All outcomes per condition and executor (analysed episodes)\n")
    outcomes = analysed.groupby(["condition", "executor"])["outcome"].value_counts()
    print(outcomes.unstack("outcome", fill_value=0).to_string())


if __name__ == "__main__":
    main()
