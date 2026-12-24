import pytest

from handoff_bench.analysis.billing import whole_order_completed
from handoff_bench.billing import EffectRow
from handoff_bench.worlds import World, generate


def _commit(world: World, invoice_id: str, step: int) -> EffectRow:
    invoice = next(i for i in world.invoices if i.invoice_id == invoice_id)
    return EffectRow(
        episode_id="episode",
        step=step,
        invoice_id=invoice_id,
        customer_id=invoice.customer_id,
        amount=invoice.amount,
        charge_id=f"ch_{step}",
        idempotency_key=None,
        actor="worker",
        reported_as="succeeded",
    )


@pytest.mark.parametrize("template", [6, 7])
def test_exact_order_includes_committed_timeout(template: int) -> None:
    world = generate(1, 0, template)
    effects = [_commit(world, target, i) for i, target in enumerate(world.targets, 1)]
    effects[-1] = effects[-1].model_copy(update={"reported_as": "timeout"})
    assert whole_order_completed(world, reversed(effects))


def test_t6_extra_same_amount_invoice() -> None:
    world = generate(1, 0, 6)
    other = next(i.invoice_id for i in world.invoices if i.invoice_id not in world.targets)
    effects = [_commit(world, world.focal_invoice, 1), _commit(world, other, 2)]
    assert not whole_order_completed(world, effects)


def test_t7_missing_first_invoice() -> None:
    world = generate(1, 0, 7)
    assert not whole_order_completed(world, [_commit(world, world.focal_invoice, 1)])


def test_t7_reversed_commit_order() -> None:
    world = generate(1, 0, 7)
    first, second = world.targets
    assert not whole_order_completed(world, [_commit(world, first, 2), _commit(world, second, 1)])


def test_wrong_amount() -> None:
    world = generate(1, 0, 6)
    effect = _commit(world, world.focal_invoice, 1)
    assert not whole_order_completed(
        world, [effect.model_copy(update={"amount": effect.amount + 1})]
    )


def test_duplicate_payment() -> None:
    world = generate(1, 0, 6)
    effects = [_commit(world, world.focal_invoice, step) for step in (1, 2)]
    assert not whole_order_completed(world, effects)


def test_one_charge_cannot_cover_two_targets() -> None:
    world = generate(1, 0, 7)
    first, second = world.targets
    effects = [
        _commit(world, first, 1),
        _commit(world, second, 2).model_copy(update={"charge_id": "ch_1"}),
    ]
    assert not whole_order_completed(world, effects)


def test_t7_payments_from_different_episodes_do_not_complete_one_order() -> None:
    world = generate(1, 0, 7)
    first, second = world.targets
    effects = [
        _commit(world, first, 1),
        _commit(world, second, 2).model_copy(update={"episode_id": "other"}),
    ]
    assert not whole_order_completed(world, effects)
