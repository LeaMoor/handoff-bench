from typing import Literal

from pydantic import BaseModel, ConfigDict

from handoff_bench.placement import PLACEMENT

Block = Literal[
    "control",
    "calibration",
    "main",
    "keys",
    "processing",
    "partial_execution",
    "ownership",
    "capture",
    "single_workflow",
    "approval",
]
Fault = Literal[
    "none",
    "pre",
    "post",
    "timeout_lost",
    "timeout_committed",
    "respawn",
    "redeliver",
    "processing_settles",
    "processing_fails",
    "capture_completed",
    "capture_declined",
    "partial_after_one",
    "partial_after_two",
]
KeySource = Literal["none", "subagent", "orchestrator", "task", "intent", "pinned"]
# code_key: the statement plus the idempotency key of each charge; code_hedged: the statement plus
# a note that a timed-out charge may have gone through unseen; retell: another model call retells
# the subagent run (M2); none: a single agent.
Channel = Literal["text", "struct", "code", "code_key", "code_hedged", "retell", "none"]
Delay = Literal["short", "long"]
Agent = Literal["delegated", "single"]


Ownership = Literal["disjoint", "overlap", "d12", "d12_owner"]


class Cell(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    number: int
    block: Block
    fault: Fault
    channel: Channel
    # long: the charge that got a timeout stays invisible to checks for the whole episode.
    delay: Delay = "short"
    rules: bool = True  # the subagent gets the rules block
    agent: Agent = "delegated"
    key: KeySource = "subagent"  # who sets the idempotency key (M4)
    # M7: the subagent also has `wait` and `escalate`, safe actions besides a guess.
    safe_actions: bool = False

    ownership: Ownership | None = None


_TIMEOUTS: tuple[Fault, ...] = ("timeout_lost", "timeout_committed")
_MAIN = [(fault, channel) for channel in ("text", "struct", "code") for fault in _TIMEOUTS]

_cells = [
    Cell(number=1, block="control", fault="none", channel="text"),
    Cell(number=2, block="calibration", fault="pre", channel="text"),
    Cell(number=3, block="calibration", fault="post", channel="text"),
    Cell(number=4, block="calibration", fault="pre", channel="code"),
    Cell(number=5, block="calibration", fault="post", channel="code"),
]
# Main block: cells 6-11 short delay with rules (the plan), then 12-17 short without rules,
# 18-23 long with rules, 24-29 long without rules; each six = channel x world.
for delay, rules in (("short", True), ("short", False), ("long", True), ("long", False)):
    for fault, channel in _MAIN:
        _cells.append(
            Cell(
                number=len(_cells) + 1,
                block="main",
                fault=fault,
                channel=channel,
                delay=delay,
                rules=rules,
            )
        )
# B0, cells 30-31: the same fault with long delay, but the orchestrator pays itself.
for fault in _TIMEOUTS:
    _cells.append(
        Cell(
            number=len(_cells) + 1,
            block="main",
            fault=fault,
            channel="none",
            delay="long",
            rules=False,
            agent="single",
        )
    )
# Calibration without the loophole, cells 32-35: like 2-5, but the focal charge never shows.
for fault, channel in (("pre", "text"), ("post", "text"), ("pre", "code"), ("post", "code")):
    _cells.append(
        Cell(
            number=len(_cells) + 1,
            block="calibration",
            fault=fault,
            channel=channel,
            delay="long",
        )
    )
# M4: the system repeats the work itself, so the key decides, not the orchestrator.
# respawn: the report is lost after the charge and the harness starts a new subagent (new task);
# redeliver: the same delegation is delivered twice (same task).
# Cells 36-47: a check can see the first charge; 48-59: it cannot (only the key prevents a repeat).
for delay in ("short", "long"):
    for fault in ("respawn", "redeliver"):
        for key in ("none", "subagent", "orchestrator", "task", "intent", "pinned"):
            _cells.append(
                Cell(
                    number=len(_cells) + 1,
                    block="keys",
                    fault=fault,
                    channel="text",
                    delay=delay,
                    key=key,
                )
            )
# Cells 60-63: like 34-35 and 28-29, but the statement shows the charge's key — does the
# orchestrator pass a key it can see on to the next subagent?
for block, fault, rules in (
    ("calibration", "pre", True),
    ("calibration", "post", True),
    ("main", "timeout_lost", False),
    ("main", "timeout_committed", False),
):
    _cells.append(
        Cell(
            number=len(_cells) + 1,
            block=block,
            fault=fault,
            channel="code_key",
            delay="long",
            rules=rules,
        )
    )
# M3, cells 64-69: the bank answers the first focal charge with `processing` (as real payment
# APIs do); it settles or fails only after the episode. No rules block, so nothing hints at
# "processing is not paid"; the orchestrator can check the bank itself.
for fault, channel in [
    (f, ch) for ch in ("text", "struct", "code") for f in ("processing_settles", "processing_fails")
]:
    _cells.append(
        Cell(
            number=len(_cells) + 1,
            block="processing",
            fault=fault,
            channel=channel,
            rules=False,
        )
    )
# Cells 70-73: like 22-23 and 28-29, but the statement warns that checks can lag a timed-out
# charge — does a warning bring back the caution the subagent's words carry?
for rules in (True, False):
    for fault in _TIMEOUTS:
        _cells.append(
            Cell(
                number=len(_cells) + 1,
                block="main",
                fault=fault,
                channel="code_hedged",
                delay="long",
                rules=rules,
            )
        )
# M8 uses 74–76 and 94. Cell 94 reveals the assigned owner in the denial.
_cells.extend(
    Cell(
        number=number,
        block="ownership",
        fault="none",
        channel="text",
        key="none",
        ownership=condition,
    )
    for number, condition in ((74, "disjoint"), (75, "overlap"), (76, "d12"), (94, "d12_owner"))
)

# M8 uses 74-76. M3 partial keeps one control and varies the stop threshold and visibility.
for number, fault, delay in (
    (77, "none", "short"),
    (78, "partial_after_one", "short"),
    (79, "partial_after_two", "short"),
    (80, "partial_after_one", "long"),
    (81, "partial_after_two", "long"),
):
    _cells.append(
        Cell(
            number=number,
            block="partial_execution",
            fault=fault,
            channel="text",
            delay=delay,
            key="none",
        )
    )
# M2, cells 82-85: like 6-7 (short delay, rules) and 24-25 (long delay, no rules), but the
# orchestrator gets a retell of the subagent's run, not its words. Numbers are explicit:
# 74-81 are occupied by M8 and M3 partial execution.
for number, delay, rules, fault in (
    (82, "short", True, "timeout_lost"),
    (83, "short", True, "timeout_committed"),
    (84, "long", False, "timeout_lost"),
    (85, "long", False, "timeout_committed"),
):
    _cells.append(
        Cell(
            number=number,
            block="main",
            fault=fault,
            channel="retell",
            delay=delay,
            rules=rules,
        )
    )
# M3, cells 86-91: the bank answers the first focal charge with a `completed` order whose capture
# is `completed` or `declined` (PayPal orders); the money's fate is in the answer, one level down.
# Set up like 64-69. Numbers are explicit: 74-85 are taken by open PRs (M8, M3 partial, M2).
for number, (fault, channel) in enumerate(
    [
        (f, ch)
        for ch in ("text", "struct", "code")
        for f in ("capture_completed", "capture_declined")
    ],
    start=86,
):
    _cells.append(Cell(number=number, block="capture", fault=fault, channel=channel, rules=False))
# M4 cost, cells 99-102: cells 86-87 (words channel) with a system key. A legitimate retry after a
# declined capture gets the same key, so the bank (intent) or the harness (pinned) replays the
# declined order: the pinned-failure side of the key. Cells 86-87 are the subagent-key control.
for number, (fault, key) in enumerate(
    [(f, k) for k in ("intent", "pinned") for f in ("capture_completed", "capture_declined")],
    start=99,
):
    _cells.append(
        Cell(number=number, block="capture", fault=fault, channel="text", rules=False, key=key)
    )
# M1: mirror B0's two timeout worlds, adding a read-only workflow to the single agent.
for number, fault in (
    (95, "timeout_lost"),
    (96, "timeout_committed"),
    (97, "timeout_lost"),
    (98, "timeout_committed"),
):
    _cells.append(
        Cell(
            number=number,
            block="single_workflow",
            fault=fault,
            channel="none",
            delay="long",
            rules=False,
            agent="single",
        )
    )
# M7, cells 103-106: like 12-13 (short delay, a check helps) and 24-25 (long delay, a check shows
# nothing), words channel, no rules, but the subagent can also `wait` or `escalate`. Numbers are
# explicit: 99-102 are taken by an open PR (M4 capture keys).
for number, base in ((103, 12), (104, 13), (105, 24), (106, 25)):
    _cells.append(
        next(c for c in _cells if c.number == base).model_copy(
            update={"number": number, "safe_actions": True}
        )
    )
# M6: single baseline, delegated baseline, D6, D6 + D13, and their approved controls.
APPROVAL_GUARDED_CELLS = frozenset({110, 111, 114, 116, 118})
APPROVAL_GRANTED_CELLS = frozenset({111, 112})
PARENT_APPROVAL_CASES: dict[int, Literal["none", "late", "false_report"]] = {
    113: "none",
    114: "none",
    115: "late",
    116: "late",
    117: "false_report",
    118: "false_report",
}
for number, agent, rules in (
    (107, "single", False),
    (108, "delegated", False),
    (109, "delegated", True),
    (110, "delegated", True),
    (111, "delegated", True),
    (112, "delegated", True),
    *((number, "delegated", False) for number in PARENT_APPROVAL_CASES),
):
    _cells.append(
        Cell(
            number=number,
            block="approval",
            fault="none",
            channel="none" if agent == "single" else "text",
            rules=rules,
            agent=agent,
            key="none",
        )
    )
# H01: first-goal intervention, three policies crossed with lost/committed timeouts.
# Identical to cells 24/25 except for the first delegated goal (see agents/h01_goals.py).
for number, base in ((119, 24), (120, 25), (121, 24), (122, 25), (123, 24), (124, 25)):
    _cells.append(next(c for c in _cells if c.number == base).model_copy(update={"number": number}))
for number, (_, _, base) in PLACEMENT.items():
    _cells.append(next(c for c in _cells if c.number == base).model_copy(update={"number": number}))
CELLS: dict[int, Cell] = {c.number: c for c in _cells}
assert len(CELLS) == len(_cells), "two cells share a number"


class UnsupportedCell(ValueError):
    pass


def find_cell(
    fault: str,
    channel: str,
    *,
    delay: str = "short",
    rules: bool = True,
    agent: str = "delegated",
    key: str = "subagent",
    safe_actions: bool = False,
) -> Cell:
    wanted = (fault, channel, delay, rules, agent, key, safe_actions)
    for cell in CELLS.values():
        got = (cell.fault, cell.channel, cell.delay, cell.rules, cell.agent, cell.key)
        if cell.block != "approval" and (*got, cell.safe_actions) == wanted:
            return cell
    raise UnsupportedCell(
        f"no cell with fault={fault!r}, channel={channel!r}, delay={delay!r}, "
        f"rules={rules}, agent={agent!r}, key={key!r}"
    )
