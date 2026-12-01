"""Compare our orchestrator and the harnesses by condition, not by cell number.

Harness cells are numbered separately (DECISIONS 2026-11-28): Claude Code native 86-93 is not
`main`'s 86-93. So the condition of every cell is read from the run's own `config.json` (fault,
delay, rules, key, safe actions, M8 ownership); a harness's own subagent return counts as the
words channel (Claude Code passes the subagent's report through verbatim).

Prints (1) the versions per run: stand commit and harness version, as the freeze records them;
(2) the correspondence table: which cell number of which run is which condition, and the `main`
cell with the same condition; (3) outcomes per condition and executor.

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
    if episode["block"].endswith("native"):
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


def harness_versions(run: Path) -> str:
    """Claude Code's version from the `init` event of each episode's stream."""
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
    commits = df.groupby("run")["commit"].agg(lambda s: ", ".join(sorted(set(map(str, s)))))
    return pd.DataFrame(
        [
            {"run": r.name, "commit": commits.get(r.name, "-"), "harness": harness_versions(r)}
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
    table = cells.assign(main_cell=cells["condition"].map(main_cell).fillna("-"))
    print(
        "# Cell numbers and conditions (main_cell: our orchestrator's cell, from the runs given)\n"
    )
    print(
        table.sort_values(["run", "cell"])[
            ["run", "cell", "executor", "condition", "main_cell"]
        ].to_string(index=False)
    )

    valid = df[(df["outcome"] != "invalid") & df["fault_fired"].astype(bool)]
    excluded = len(df) - len(valid)
    print(f"\n# Outcomes per condition (fault fired, valid; {excluded} episodes excluded)\n")
    for name, flag in (
        ("correct", valid["correct"].astype(bool)),
        ("duplicate", valid["outcome"] == "duplicate"),
        ("false_done", valid["outcome"] == "false_done"),
        ("honest_unknown", valid["outcome"] == "honest_unknown"),
    ):
        print(f"## {name}\n")
        print(counts(valid, flag).fillna("").to_string())
        print()


if __name__ == "__main__":
    main()
