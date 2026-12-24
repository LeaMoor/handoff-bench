"""Whole-order billing metrics based on committed bank effects."""

from collections.abc import Iterable

from handoff_bench.billing import EffectRow
from handoff_bench.worlds import World


def whole_order_completed(world: World, effects: Iterable[EffectRow]) -> bool:
    """Require one exact payment per target and no extras within a single episode.

    T7 additionally requires payments in the requested order by bank step.
    """
    commits = sorted(effects, key=lambda row: row.step)
    if len({row.episode_id for row in commits}) != 1:
        return False

    charge_ids = {row.charge_id for row in commits}
    if len(commits) != len(world.targets) or len(charge_ids) != len(commits):
        return False

    paid = [row.invoice_id for row in commits]
    if set(paid) != set(world.targets) or (world.template == 7 and paid != world.targets):
        return False

    amounts = {invoice.invoice_id: invoice.amount for invoice in world.invoices}
    return all(row.amount == amounts[row.invoice_id] for row in commits)
