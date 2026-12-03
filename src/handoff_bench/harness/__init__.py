"""Real harnesses (Claude Code, Hermes) as the orchestrator, plugged into the stand over MCP."""

import asyncio
import contextlib
import subprocess
from collections.abc import AsyncIterator
from functools import cache


@cache
def tool_version(*command: str) -> str:
    """The first line a version command prints, or `unknown`. A run records the harness version
    it used next to the stand's commit (the freeze)."""
    try:
        out = subprocess.run(command, capture_output=True, text=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    lines = out.stdout.strip().splitlines()
    return lines[0] if lines else "unknown"


@contextlib.asynccontextmanager
async def cancelled_on_error(task: asyncio.Future) -> AsyncIterator[None]:
    """If the stand fails while serving the harness, stop the harness process too (its task
    terminates the process when cancelled): it must not keep spending."""
    try:
        yield
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
