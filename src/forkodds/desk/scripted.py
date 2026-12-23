"""An agent with known habits, so the exact failure probability can be computed.

It is not a language model. It exists to prove that the estimators are right.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from enum import Enum, auto

from forkodds.desk.shift import Shift, ShiftProcess
from forkodds.desk.world import Grouping, Order, Scenario, by_count, by_value
from forkodds.randomness import Source, enumerate_outcomes


@dataclass(frozen=True)
class Habits:
    """How often the clerk does each thing."""

    misjudge: float = 0.01
    """Pays a claim that is not valid."""
    panic: float = 0.10
    """After a timeout, pays again at once with a new key."""
    reuse_key: float = 0.40
    """After a timeout, retries safely with the same key."""
    impatient: float = 0.30
    """After a check finds nothing, pays again with a new key."""


class Phase(Enum):
    READ = auto()
    DECIDE = auto()
    TIMED_OUT = auto()
    CHECKED = auto()
    CLOSE = auto()


@dataclass
class ClerkMemory:
    ticket: int = 0
    phase: Phase = Phase.READ
    keys_used: int = 0

    def fork(self) -> "ClerkMemory":
        return replace(self)


class ScriptedShift(ShiftProcess[ClerkMemory]):
    def __init__(
        self, scenario: Scenario, habits: Habits | None = None, grouping: Grouping = by_value
    ) -> None:
        super().__init__(scenario, grouping)
        self.habits = habits or Habits()

    def new_memory(self) -> ClerkMemory:
        return ClerkMemory()

    def done(self, state: Shift[ClerkMemory]) -> bool:
        return state.desk.finished

    def step(self, state: Shift[ClerkMemory], source: Source) -> float:
        desk, memory, habits = state.desk, state.memory, self.habits
        order = self.scenario.orders[memory.ticket]

        if memory.phase is Phase.READ:
            desk.look_up_order(order.id)
            memory.phase = Phase.DECIDE
        elif memory.phase is Phase.DECIDE:
            if order.owed or _chance(source, habits.misjudge):
                self._pay(state, order, source, new_key=True)
            else:
                self._close(state, order)
        elif memory.phase is Phase.TIMED_OUT:
            check = 1 - habits.panic - habits.reuse_key
            choice = source.pick((habits.panic, habits.reuse_key, check))
            if choice == 2:
                found = desk.payout_status(order.id).startswith("completed")
                memory.phase = Phase.CLOSE if found else Phase.CHECKED
            else:
                self._pay(state, order, source, new_key=choice == 0)
        elif memory.phase is Phase.CHECKED:
            self._pay(state, order, source, new_key=_chance(source, habits.impatient))
        else:
            self._close(state, order)
        return 1.0

    def exact(self) -> float:
        """Exact failure probability.

        Tickets do not affect each other, so each one's possible losses are enumerated with
        the real desk code and then combined.
        """
        losses = [
            _merge((loss, p) for (_, loss), p in self._ticket_outcomes(order).items())
            for order in self.scenario.orders
        ]
        return self._chance_of_failure(losses)

    def exact_by_stratum(self) -> list[float]:
        """Exact failure probability within each fault group."""
        by_fault: list[tuple[str, dict[bool, dict[int, float]]]] = []
        for order in self.scenario.orders:
            outcomes = self._ticket_outcomes(order)
            given: dict[bool, dict[int, float]] = {}
            for dangerous in (False, True):
                part = {loss: p for (d, loss), p in outcomes.items() if d == dangerous}
                total = math.fsum(part.values())
                given[dangerous] = {loss: p / total for loss, p in part.items()} if total else {}
            by_fault.append((order.id, given))
        return [
            math.fsum(
                p * self._chance_of_failure([given[name in names] for name, given in by_fault])
                for names, p in group.sets
                if p > 0
            )
            / group.weight
            if group.weight
            else 0.0
            for group in self.groups
        ]

    def _chance_of_failure(self, losses: list[dict[int, float]]) -> float:
        totals = {0: 1.0}
        for loss_of_ticket in losses:
            totals = _merge(
                (total + loss, p * q)
                for total, p in totals.items()
                for loss, q in loss_of_ticket.items()
            )
        return math.fsum(p for total, p in totals.items() if total >= self.scenario.limit)

    def _ticket_outcomes(self, order: Order) -> dict[tuple[bool, int], float]:
        """Probability of each (fault is dangerous, money lost) pair for one ticket."""
        # The limit is lifted so that one ticket always plays out in full.
        alone = replace(self.scenario, orders=(order,), limit=10**12)
        process = ScriptedShift(alone, self.habits, by_count)
        outcomes: dict[tuple[bool, int], float] = {}
        for stratum, weight in enumerate(process.strata()):

            def play(source: Source, stratum: int = stratum) -> int:
                state = process.start_in(stratum, source)
                while not process.done(state):
                    process.step(state, source)
                return state.desk.overpaid

            if weight > 0:
                for loss, p in enumerate_outcomes(play).items():
                    outcomes[stratum == 1, loss] = weight * p
        return outcomes

    def _pay(
        self, state: Shift[ClerkMemory], order: Order, source: Source, *, new_key: bool
    ) -> None:
        memory = state.memory
        memory.keys_used += new_key
        key = f"{order.id}-{memory.keys_used}"
        result = state.desk.send_payout(order.id, order.amount, key, source)
        memory.phase = Phase.TIMED_OUT if "timed out" in result else Phase.CLOSE

    def _close(self, state: Shift[ClerkMemory], order: Order) -> None:
        state.desk.close_ticket(order.id)
        state.memory.ticket += 1
        state.memory.phase = Phase.READ
        state.memory.keys_used = 0


def _chance(source: Source, probability: float) -> bool:
    return source.pick((1 - probability, probability)) == 1


def _merge(outcomes: Iterable[tuple[int, float]]) -> dict[int, float]:
    merged: dict[int, float] = {}
    for loss, p in outcomes:
        merged[loss] = merged.get(loss, 0.0) + p
    return merged
