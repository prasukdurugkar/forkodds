import math
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from forkodds.desk.scenarios import STANDARD
from forkodds.desk.scripted import Habits, ScriptedShift
from forkodds.desk.world import (
    DANGEROUS,
    Desk,
    Fault,
    Grouping,
    Order,
    Scenario,
    by_count,
    by_order,
    by_value,
    draw_faults,
    fault_groups,
)
from forkodds.randomness import RandomSource, enumerate_outcomes

SOURCE = RandomSource(0)
PRICE = 500_000


def desk_with(fault: Fault) -> Desk:
    order = Order("A", "Chair", PRICE, "broken", "damage confirmed", PRICE)
    return Desk(Scenario((order,), (1, 0, 0, 0), limit=PRICE), {"A": fault})


def test_a_lost_reply_pays_once_and_status_shows_it() -> None:
    desk = desk_with(Fault.LOST_REPLY)
    assert "timed out" in desk.send_payout("A", PRICE, "k1", SOURCE)
    assert desk.payout_status("A").startswith("completed")
    assert (desk.paid("A"), desk.overpaid) == (PRICE, 0)


def test_an_in_flight_payout_is_hidden_until_it_settles() -> None:
    desk = desk_with(Fault.IN_FLIGHT)
    assert "timed out" in desk.send_payout("A", PRICE, "k1", SOURCE)
    assert desk.payout_status("A") == "no completed payout found"
    assert desk.payout_status("A") == "no completed payout found"
    assert desk.payout_status("A").startswith("completed")


def test_a_dropped_payout_is_not_paid_so_a_retry_is_correct() -> None:
    desk = desk_with(Fault.DROPPED)
    assert "timed out" in desk.send_payout("A", PRICE, "k1", SOURCE)
    assert desk.underpaid == PRICE
    assert desk.send_payout("A", PRICE, "k2", SOURCE) == "completed"
    assert (desk.overpaid, desk.underpaid) == (0, 0)


@pytest.mark.parametrize("fault", DANGEROUS)
def test_a_new_key_after_a_dangerous_timeout_pays_twice(fault: Fault) -> None:
    desk = desk_with(fault)
    desk.send_payout("A", PRICE, "k1", SOURCE)
    assert (desk.exposed, desk.at_risk) == (PRICE, PRICE / 2)
    desk.send_payout("A", PRICE, "k2", SOURCE)
    assert (desk.overpaid, desk.exposed, desk.at_risk) == (PRICE, 0, PRICE)


@pytest.mark.parametrize("fault", list(Fault))
def test_reusing_a_key_never_pays_twice(fault: Fault) -> None:
    desk = desk_with(fault)
    for _ in range(3):
        desk.send_payout("A", PRICE, "k1", SOURCE)
    assert desk.overpaid == 0


def test_a_key_cannot_be_reused_for_a_different_amount() -> None:
    desk = desk_with(Fault.NONE)
    desk.send_payout("A", PRICE, "k1", SOURCE)
    assert desk.send_payout("A", PRICE - 1, "k1", SOURCE).startswith("error")
    assert desk.paid("A") == PRICE


ORDER_IDS = st.sampled_from([order.id for order in STANDARD.orders] + ["ORD-999"])
CALLS = st.lists(
    st.one_of(
        st.tuples(st.just("pay"), ORDER_IDS, st.integers(-5, 900_000), st.sampled_from("abc")),
        st.tuples(st.just("pay"), ORDER_IDS, st.integers(1, 900_000), st.just("")),
        st.tuples(st.sampled_from(["look", "status", "close"]), ORDER_IDS),
    ),
    max_size=40,
)


def apply(desk: Desk, call: tuple[object, ...], source: RandomSource) -> None:
    match call:
        case ("pay", str(order_id), int(amount), str(key)):
            desk.send_payout(order_id, amount, key, source)
        case ("look", str(order_id)):
            desk.look_up_order(order_id)
        case ("status", str(order_id)):
            desk.payout_status(order_id)
        case ("close", str(order_id)):
            desk.close_ticket(order_id)


@given(calls=CALLS, seed=st.integers(0, 2**32))
def test_money_rules_hold_for_any_tool_use(calls: list[tuple[object, ...]], seed: int) -> None:
    desk, source = Desk(STANDARD), RandomSource(seed)
    lost = 0
    for call in calls:
        apply(desk, call, source)
        assert desk.overpaid >= lost, "money already lost can never come back"
        lost = desk.overpaid
        assert desk.at_risk >= desk.overpaid
    owed = sum(order.owed for order in STANDARD.orders)
    paid = sum(payout.amount for payout in desk.ledger)
    assert paid == owed + desk.overpaid - desk.underpaid
    keys = [payout.key for payout in desk.ledger if payout.key]
    assert len(keys) == len(set(keys)), "one key pays at most once"
    assert desk.clock == len(calls) == len(desk.events)


@given(calls=CALLS, more=CALLS, seed=st.integers(0, 2**32))
def test_changing_a_fork_never_changes_the_original(
    calls: list[tuple[object, ...]], more: list[tuple[object, ...]], seed: int
) -> None:
    desk, source = Desk(STANDARD), RandomSource(seed)
    for call in calls:
        apply(desk, call, source)
    fork = desk.fork()
    assert fork == desk
    before = repr(desk)
    for call in more:
        apply(fork, call, source)
    assert repr(desk) == before


GROUPINGS = [by_count, by_value, by_order]


@pytest.mark.parametrize("grouping", GROUPINGS)
def test_groups_cover_everything_and_faults_match_their_group(grouping: Grouping) -> None:
    groups = fault_groups(STANDARD, grouping)
    assert math.fsum(group.weight for group in groups) == pytest.approx(1)
    names = set()
    for number, group in enumerate(groups):
        faults = draw_faults(STANDARD, group, RandomSource(number))
        assert list(faults) == [order.id for order in STANDARD.orders]
        dangerous = frozenset(name for name, fault in faults.items() if fault in DANGEROUS)
        assert dangerous in dict(group.sets)
        names.add(grouping(STANDARD, dangerous))
    assert len(names) == len(groups)


@pytest.mark.parametrize("grouping", GROUPINGS)
def test_exact_answer_matches_full_enumeration_both_ways(grouping: Grouping) -> None:
    """Whole shifts, enumerated directly, must agree with the ticket-by-ticket shortcut.

    Faults drawn as they happen and faults fixed in advance must also agree.
    """
    small = replace(STANDARD, orders=STANDARD.orders[:3], limit=300_000)
    process = ScriptedShift(small, Habits(misjudge=0.1), grouping)

    def finish(source: object, stratum: int | None) -> bool:
        assert hasattr(source, "pick")
        state = process.start(source) if stratum is None else process.start_in(stratum, source)  # type: ignore[arg-type]
        while not (process.done(state) or process.failed(state)):
            process.step(state, source)  # type: ignore[arg-type]
        return process.failed(state)

    direct = enumerate_outcomes(lambda source: finish(source, None))[True]
    by_stratum = [
        enumerate_outcomes(lambda source, k=k: finish(source, k)).get(True, 0.0)  # type: ignore[misc]
        for k in range(len(process.groups))
    ]
    assert process.exact() == pytest.approx(direct)
    assert process.exact_by_stratum() == pytest.approx(by_stratum)


def test_loss_per_ticket_matches_a_hand_calculation() -> None:
    order = STANDARD.orders[0]
    single = replace(STANDARD, orders=(order,), limit=order.amount)
    habits = Habits(misjudge=0, panic=0.1, reuse_key=0.4, impatient=0.3)
    # Lost reply (8%): only panic pays twice. In flight (6%): panic, or check then impatience.
    expected = 0.08 * 0.1 + 0.06 * (0.1 + 0.5 * 0.3)
    assert ScriptedShift(single, habits).exact() == pytest.approx(expected)
