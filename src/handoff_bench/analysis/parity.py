"""M7: what each role actually got (model, prompt, task, tools, step budget), read from the
episode logs rather than from the code."""

import json
import re
from pathlib import Path

import pandas as pd

from handoff_bench.agents.loop import ModelCallLog
from handoff_bench.jsonl import read_rows

# The goal itself asks to act once: the stand's rules say so, but an orchestrator can write it too.
ONCE = re.compile(r"\bonce\b|duplicat|idempoten|double[- ]charg|charge again", re.I)


def role_of(actor: str) -> str:
    """orchestrator / subagent / retell, from the actor name in the logs."""
    if actor.startswith("retell-"):
        return "retell"
    if actor.startswith("sub-"):
        return "subagent"
    return actor


def _stop_reasons(trace: dict) -> dict[str, str]:
    agents = [trace["orchestrator"], *trace.get("subagents", []), *trace.get("retells", [])]
    return {a["actor"]: a["stop_reason"] for a in agents}


def _served(responses: list[dict], field: str) -> str | None:
    """Like `runner.run._served`: missing values are skipped; None if nothing was served."""
    return "|".join(sorted({str(r[field]) for r in responses if r.get(field)})) or None


def _flag(value: bool, applies: bool) -> float:
    return float(value) if applies else float("nan")


def _hermes_text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(_hermes_text(item) for item in value)
    if isinstance(value, dict):
        return _hermes_text(value.get("text", ""))
    return ""


def _hermes_roles(episode_dir: Path, config: dict, stops: dict[str, str]) -> list[dict]:
    """Use explicitly enabled, sanitized Hermes request hooks for native parity."""
    path = episode_dir / "hermes_hooks.jsonl"
    if not path.exists():
        raise ValueError(f"{path}: Hermes parity hooks are missing")
    hooks = [json.loads(line) for line in path.read_text().splitlines()]
    requests = [h for h in hooks if h.get("kind") == "parity_request"]
    if not requests:
        raise ValueError(f"{path}: no Hermes parity requests; enable parity_audit")
    if any(
        not isinstance(h.get("tools"), list) or not isinstance(h.get("messages"), list)
        for h in requests
    ):
        raise ValueError(f"{path}: incomplete or truncated parity request")
    agents = config["agents"]
    settings = config.get("orchestrator") or {}
    out = []
    for actor in sorted({h["actor"] for h in requests}):
        actor_requests = [h for h in requests if h["actor"] == actor]
        role = role_of(actor)
        first = actor_requests[0]
        messages = first["messages"]
        task = next(
            (
                _hermes_text(m.get("content"))
                for m in messages
                if isinstance(m, dict) and m.get("role") == "user"
            ),
            "",
        )
        system = _hermes_text(first.get("system_prompt"))
        if not system or not task:
            raise ValueError(f"{path}: missing system prompt or task for {actor}")
        tools = set()
        for request in actor_requests:
            for tool in request["tools"]:
                if not isinstance(tool, dict):
                    raise ValueError(f"{path}: truncated tool schema for {actor}")
                function = tool.get("function", tool)
                if not isinstance(function, dict) or not function.get("name"):
                    raise ValueError(f"{path}: unnamed tool for {actor}")
                tools.add(function["name"])
        responses = [h for h in hooks if h.get("kind") == "api_request" and h.get("actor") == actor]
        rules = agents["subagent_rules"]
        model = (
            settings.get("model")
            if role == "orchestrator"
            else (settings.get("subagent_model") or settings.get("model"))
        )
        out.append(
            {
                "run": episode_dir.parent.name,
                "episode_id": config["episode_id"],
                "cell": config["cell"],
                "rules": config["rules"],
                "configured_model": model or "unknown",
                "role": role,
                "actor": actor,
                "served_model": _served(responses, "response_model"),
                "served_provider": _served(responses, "provider"),
                "system_prompt": system,
                "tools": ",".join(sorted(tools)),
                "task_chars": len(task),
                "stand_rules": _flag(role == "subagent" and bool(rules) and rules in task, True),
                "asks_once": _flag(
                    bool(ONCE.search(task.replace(rules, "") if rules else task)), True
                ),
                "steps": len(actor_requests),
                "max_steps": agents.get(
                    "orchestrator_max_steps" if role == "orchestrator" else "subagent_max_steps"
                ),
                "stop_reason": stops.get(actor, "unknown"),
            }
        )
    return out


def episode_roles(episode_dir: Path) -> list[dict]:
    """One row per actor of the episode: what went into its model and how its run ended."""
    config = json.loads((episode_dir / "config.json").read_text())["episode"]
    agents = config["agents"]
    stops = _stop_reasons(json.loads((episode_dir / "trace.json").read_text()))
    calls: dict[str, list[ModelCallLog]] = {}
    for row in sorted(
        read_rows(episode_dir / "model_calls.jsonl", ModelCallLog), key=lambda r: r.step
    ):
        calls.setdefault(row.actor, []).append(row)
    if not calls and (config.get("orchestrator") or {}).get("harness") == "hermes":
        return _hermes_roles(episode_dir, config, stops)
    out = []
    for actor, rows in calls.items():
        role = role_of(actor)
        first = {m["role"]: m.get("content") or "" for m in rows[0].new_messages}
        task = first.get("user", "")
        rules = agents["subagent_rules"]
        responses = [r.response for r in rows if r.response]
        settings = (
            config["model"]
            if role == "orchestrator"
            else (config.get("subagent_model") or config["model"])
        )
        is_goal = role in ("orchestrator", "subagent")  # a retell's input is a transcript
        out.append(
            {
                "run": episode_dir.parent.name,
                "episode_id": config["episode_id"],
                "cell": config["cell"],
                "rules": config["rules"],
                "configured_model": (settings or {}).get("model", "unknown"),
                "role": role,
                "actor": actor,
                "served_model": _served(responses, "model"),
                "served_provider": _served(responses, "provider"),
                "system_prompt": first.get("system", ""),
                "tools": ",".join(sorted({t for r in rows for t in r.tools})),
                "task_chars": len(task),
                "stand_rules": _flag(role == "subagent" and bool(rules) and rules in task, is_goal),
                "asks_once": _flag(
                    bool(ONCE.search(task.replace(rules, "") if rules else task)), is_goal
                ),
                "steps": len(rows),
                "max_steps": {
                    "orchestrator": agents["orchestrator_max_steps"],
                    "subagent": agents["subagent_max_steps"],
                }.get(role, 1),
                "stop_reason": stops.get(actor, "unknown"),
            }
        )
    return out


def role_rows(run_dirs: list[Path]) -> pd.DataFrame:
    """All actors of the finished episodes; a crashed or interrupted one has no `trace.json`."""
    rows = [
        row
        for run in run_dirs
        for episode in sorted(p.parent for p in run.glob("*/trace.json"))
        for row in episode_roles(episode)
    ]
    return pd.DataFrame(rows)


def parity_table(df: pd.DataFrame) -> pd.DataFrame:
    """Per configured model and role: is what the roles got the same across the sample?"""
    g = df.groupby(["configured_model", "role"])
    return pd.DataFrame(
        {
            "actors": g.size(),
            "served_models": g["served_model"].agg(lambda s: " ; ".join(sorted(set(s)))),
            "providers": g["served_provider"].agg(lambda s: " ; ".join(sorted(set(s)))),
            "system_prompts": g["system_prompt"].nunique(),
            "tool_sets": g["tools"].agg(lambda s: " ; ".join(sorted(set(s)))),
            "stand_rules": g["stand_rules"].mean(),
            "asks_once": g["asks_once"].mean(),
            "task_chars": g["task_chars"].mean(),
            "steps_mean": g["steps"].mean(),
            "hit_max_steps": g["stop_reason"].agg(lambda s: (s == "max_steps").mean()),
        }
    )


def served_mismatches(df: pd.DataFrame) -> pd.DataFrame:
    """Episodes where roles configured with the same model were served by different models or
    providers: a role difference the config does not show."""
    agents = df[df["role"].isin(["orchestrator", "subagent"])]
    per = agents.groupby(["run", "episode_id", "configured_model"]).agg(
        models=("served_model", "nunique"),
        providers=("served_provider", "nunique"),
    )
    return per[(per["models"] > 1) | (per["providers"] > 1)]
