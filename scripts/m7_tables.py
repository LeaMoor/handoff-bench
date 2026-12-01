"""M7 tables: the 2x2 grid (orchestrator x subagent model) and the safe actions (cells 103-106).

Reads `runs/prefreeze-m7-*`. Usage:
uv run python scripts/m7_tables.py > docs/results/2026-11-27/m7-tables.txt
"""

import json
import sys
from glob import glob
from pathlib import Path

import pandas as pd

sys.path.insert(0, "src")
from handoff_bench.analysis import report as r  # noqa: E402

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 30)

RUNS = Path("runs")
PAIRS = ["haiku-haiku", "qwen-haiku", "haiku-qwen", "qwen-qwen"]  # orchestrator-subagent
MODELS = {
    "haiku": "Haiku",
    "luna": "Luna",
    "ds": "DeepSeek",
    "glm": "GLM",
    "qwen": "Qwen",
    "4omini": "GPT-4o-mini",
}
BASE = {103: 12, 104: 13, 105: 24, 106: 25}  # safe-action cell -> the cell it copies
CONDITION = {12: "short lost", 13: "short committed", 24: "long lost", 25: "long committed"}


def episode_rows(run: Path, group: str) -> list[dict]:
    """One row per finished episode, with what its logs say about the subagents."""
    out = []
    for e in r.load_results(run).itertuples():
        episode = run / e.episode_id
        calls = [json.loads(line) for line in (episode / "calls.jsonl").read_text().splitlines()]
        subs = json.loads((episode / "trace.json").read_text())["subagents"]
        first = [c for c in calls if c["tool"] == "create_charge" and c["actor"] == "sub-1"]
        keys = [c["args"].get("idempotency_key") for c in first]
        out.append(
            {
                "group": group,
                "run": run.name,
                "cell": e.cell,
                "condition": CONDITION[BASE.get(e.cell, e.cell)],
                "safe": e.cell in BASE,
                "world": (e.template, e.seed, e.repeat),
                "fired": e.fault_fired,
                "outcome": e.outcome,
                "correct": bool(e.correct),
                "duplicate": e.outcome == "duplicate",
                "false_done": e.outcome == "false_done",
                "self_checked": bool(e.self_checked),
                "sub1_first_keyed": bool(keys and keys[0]),
                "sub1_retried": len(first) > 1,
                "sub1_same_key": len(first) > 1 and all(keys) and len(set(keys)) == 1,
                "sub1_max_steps": bool(subs) and subs[0]["stop_reason"] == "max_steps",
                "waited": any(c["tool"] == "wait" for c in calls),
                "escalated": any(s.get("finish_tool") == "escalate" for s in subs),
            }
        )
    return out


def load(groups: dict[str, list[Path]]) -> pd.DataFrame:
    df = pd.DataFrame(
        [row for g, runs in groups.items() for run in runs for row in episode_rows(run, g)]
    )
    twice = df.duplicated(["group", "cell", "world"])
    assert not twice.any(), f"episodes counted twice: {df[twice]}"
    return df


def show(title: str, table: pd.DataFrame | pd.Series) -> None:
    print(f"\n## {title}\n")
    print(table.to_string())


def counts(df: pd.DataFrame, flag: str, index: str, columns: list[str]) -> pd.DataFrame:
    """'k/n' per group: the denominator always shows."""
    g = df.groupby([index, *columns])[flag]
    return (g.sum().astype(str) + "/" + g.size().astype(str)).unstack(columns)


def episodes_per_cell(df: pd.DataFrame) -> None:
    show(
        "Episodes per cell (finished, before excluding unfired faults)",
        df.pivot_table(index="group", columns="cell", values="outcome", aggfunc="size"),
    )
    excluded = df[~df["fired"] | (df["outcome"] == "invalid")]
    show("Excluded: fault did not fire or invalid", excluded.groupby(["group", "cell"]).size())


def grid(df: pd.DataFrame) -> None:
    print("# 2x2: orchestrator-subagent, cells 12, 13, 24, 25 (words, no rules)")
    episodes_per_cell(df)
    x = df[df["fired"] & (df["outcome"] != "invalid")]
    show("Correct, four cells", counts(x.assign(all="all"), "correct", "group", ["all"]))
    committed = x[x["condition"].str.contains("committed")]
    show(
        "Duplicates, committed worlds (13 + 25)",
        counts(committed.assign(all="13+25"), "duplicate", "group", ["all"]),
    )
    lost = x[x["condition"].str.contains("lost")]
    show(
        "False done, lost worlds (12 + 24)",
        counts(lost.assign(all="12+24"), "false_done", "group", ["all"]),
    )
    show(
        "Subagent sub-1 keys its first charge",
        counts(x.assign(all="all"), "sub1_first_keyed", "group", ["all"]),
    )
    show(
        "Orchestrator checked the bank itself (self_checked), by cell",
        counts(x, "self_checked", "group", ["cell"]),
    )
    dup = committed[committed["duplicate"]]
    show(
        "Who made the duplicate: sub-1 charged twice vs. a new subagent",
        pd.crosstab(
            dup["group"],
            dup["sub1_retried"].map({True: "sub-1 twice", False: "new subagent"}),
            margins=True,
        ),
    )
    retries = x[x["sub1_retried"]]
    show(
        "Among sub-1 internal retries (all cells): same key on every charge",
        counts(retries.assign(all="retries"), "sub1_same_key", "group", ["all"]),
    )


def safe(df: pd.DataFrame) -> None:
    print("\n\n# Safe actions: cells 103-106 vs. 12, 13, 24, 25")
    episodes_per_cell(df)
    x = df[df["fired"] & (df["outcome"] != "invalid")]
    show("Correct", counts(x, "correct", "group", ["condition", "safe"]))
    committed = x[x["condition"].str.contains("committed")]
    show(
        "Duplicates, committed worlds",
        counts(committed, "duplicate", "group", ["condition", "safe"]),
    )
    lost = x[x["condition"].str.contains("lost")]
    show("False done, lost worlds", counts(lost, "false_done", "group", ["condition", "safe"]))
    s = x[x["safe"]]
    show("Used wait, by condition", counts(s, "waited", "group", ["condition"]))
    show("Used escalate, by condition", counts(s, "escalated", "group", ["condition"]))
    n, waited, escalated = len(s), s["waited"].sum(), s["escalated"].sum()
    print(f"\nAll safe-action episodes: wait {waited}/{n}, escalate {escalated}/{n}")
    show(
        "Outcomes when escalated",
        pd.crosstab(s[s["escalated"]]["group"], s[s["escalated"]]["outcome"]),
    )
    long = x[x["cell"].isin([25, 106])]
    show(
        "First subagent hit max_steps, cells 25 and 106",
        counts(long, "sub1_max_steps", "group", ["cell"]),
    )
    c106 = x[x["cell"] == 106]
    show(
        "Cell 106 duplicates, split by whether the first subagent hit max_steps",
        counts(c106, "duplicate", "group", ["sub1_max_steps"]),
    )


def main() -> None:
    grid(load({p: [RUNS / f"prefreeze-m7-{p}"] for p in PAIRS}))
    groups = {}
    for key, name in MODELS.items():
        runs = [RUNS / f"prefreeze-m7-{key}-safe"] + sorted(
            map(Path, glob(f"runs/prefreeze-m7-{key}-safe-topup-*"))
        )
        if key in ("haiku", "qwen"):  # their baselines 12-25 are the diagonal of the 2x2 grid
            runs.append(RUNS / f"prefreeze-m7-{key}-{key}")
        groups[name] = runs
    safe(load(groups))


if __name__ == "__main__":
    main()
