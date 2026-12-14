import pytest

from handoff_bench.cells import CELLS, find_cell


@pytest.fixture(autouse=True)
def key_cells(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cells 24 and 25 (a timeout, long delay, no rules) with the keys a harness sets on its own
    subagents. `main` has them only with the subagent's own key, so tests register the rest."""
    number = 9000
    for fault in ("timeout_lost", "timeout_committed"):
        base = find_cell(fault, "text", delay="long", rules=False)
        for key in ("none", "task", "intent"):
            number += 1
            cell = base.model_copy(update={"number": number, "key": key})
            monkeypatch.setitem(CELLS, number, cell)
