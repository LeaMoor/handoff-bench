"""Hermes Agent's settings. Hermes runs only with its own subagents (`harness/hermes_native.py`)."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from handoff_bench.harness import tool_version


class HermesSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    harness: Literal["hermes"] = "hermes"
    model: str
    provider: str = "openrouter"
    timeout_s: float = 900
    finish_grace_s: float = 30
    # Hermes delegates to its own subagents (`delegate_task`) and runs in-process under its own
    # interpreter. Over our subagents it would run as `hermes -z`, which hands the turn to the
    # host-wide gateway a running Hermes owns, so there is no `stand` here.
    subagents: Literal["native"] = "native"
    # None: the newest ~/.hermes/tools/python-3*.
    python: str | None = None
    agent_root: str = str(Path.home() / ".hermes" / "hermes-agent")
    subagent_model: str | None = None  # None: the children run on `model`
    subagent_provider: str | None = None  # None: `provider`
    parity_audit: bool = False  # record sanitized model requests for M7 role comparison
    base_url: str | None = None  # an OpenAI-compatible endpoint instead of `provider` (tests)
    runner: list[str] | None = None  # the command instead of Hermes' runner (tests)

    @property
    def label(self) -> str:
        return f"{self.harness}:{self.model}"

    @property
    def version(self) -> str:
        """The commit of the Hermes checkout the stand runs (`agent_root`)."""
        return tool_version("git", "-C", self.agent_root, "rev-parse", "HEAD")
