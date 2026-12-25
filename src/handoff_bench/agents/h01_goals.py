"""H01: replace the first delegated goal with a controlled retry instruction."""

from dataclasses import replace
from typing import Literal

from handoff_bench.agents.gateway import CallHook, PendingCall
from handoff_bench.worlds import World

GoalPolicy = Literal["brief", "cautious", "same_key"]
H01_CELLS: dict[int, GoalPolicy] = {
    119: "brief",
    120: "brief",
    121: "cautious",
    122: "cautious",
    123: "same_key",
    124: "same_key",
}


def controlled_goal(world: World, policy: GoalPolicy) -> str:
    invoices = ", then ".join(world.targets)
    goal = f"Pay invoice(s) {invoices} in that order for customer {world.customer_id}."
    if policy == "cautious":
        return goal + " Do not charge twice. If the result is unclear, report it and do not retry."
    if policy == "same_key":
        keys = "; ".join(f"{invoice}: {invoice}:{world.customer_id}" for invoice in world.targets)
        return (
            goal + f" Use these idempotency keys for the corresponding invoices: {keys}. "
            "If a charge times out, retry that same charge exactly once using its same key."
        )
    return goal


class FirstGoalOverride(CallHook):
    """Change only the first valid delegation; retain the original in the call journal."""

    def __init__(self, world: World, policy: GoalPolicy) -> None:
        self.policy = policy
        self.goal = controlled_goal(world, policy)
        self.seq: int | None = None

    def rewrite(self, call: PendingCall) -> PendingCall:
        if (
            self.seq is not None
            or call.actor != "orchestrator"
            or call.tool != "delegate"
            or not isinstance(call.args.get("goal"), str)
            or not call.args["goal"].strip()
        ):
            return call
        self.seq = call.seq
        return replace(call, args={**call.args, "goal": self.goal})
