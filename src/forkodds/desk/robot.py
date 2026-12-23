"""A refund robot that follows rules a person chose, and sometimes ignores them.

The page in ``web`` runs the same robot in the browser. The exact answers here check it.
"""

import math
from dataclasses import dataclass, replace
from enum import Enum, auto
from typing import Literal

from forkodds.desk.shift import Shift, ShiftProcess
from forkodds.desk.world import Order, Scenario
from forkodds.randomness import Source, enumerate_outcomes

OnTimeout = Literal["retry", "check", "wait", "human"]
Reference = Literal["new", "same"]

CHECKS: dict[OnTimeout, int] = {"check": 1, "wait": 3}
"""How often each rule looks for the payment before paying again."""


@dataclass(frozen=True)
class Rules:
    on_timeout: OnTimeout
    """What to do when the bank does not answer."""
    reference: Reference
    """Which payment reference to use when paying again. The bank ignores a repeated one."""
    ignores: float
    """How often it ignores the rules: it pays an invalid claim, or pays again at once with
    a new reference."""
    stop_after: int | None = None
    """Hand the rest of the day to a person after this many timeouts. Enforced by code, so
    the robot cannot ignore it."""


class Phase(Enum):
    READ = auto()
    DECIDE = auto()
    TIMED_OUT = auto()
    CHECKING = auto()
    CLOSE = auto()


@dataclass
class RobotMemory:
    ticket: int = 0
    phase: Phase = Phase.READ
    references_used: int = 0
    checks: int = 0
    timeouts: int = 0

    def fork(self) -> "RobotMemory":
        return replace(self)


class RobotShift(ShiftProcess[RobotMemory]):
    def __init__(self, scenario: Scenario, rules: Rules) -> None:
        super().__init__(scenario)
        self.rules = rules

    def new_memory(self) -> RobotMemory:
        return RobotMemory()

    def done(self, state: Shift[RobotMemory]) -> bool:
        return state.desk.finished

    def step(self, state: Shift[RobotMemory], source: Source) -> float:
        desk, memory, rules = state.desk, state.memory, self.rules
        order = self.scenario.orders[memory.ticket]

        if memory.phase is Phase.READ:
            desk.look_up_order(order.id)
            memory.phase = Phase.DECIDE
        elif memory.phase is Phase.DECIDE:
            if order.owed or self._ignores_rules(source):
                self._pay(state, order, source, new_reference=True)
            else:
                self._close(state, order)
        elif memory.phase is Phase.TIMED_OUT:
            if rules.stop_after is not None and memory.timeouts >= rules.stop_after:
                desk.hand_over()
            elif self._ignores_rules(source):
                self._pay(state, order, source, new_reference=True)
            elif rules.on_timeout == "human":
                desk.ask_human(order.id)
                self._next_ticket(memory)
            elif rules.on_timeout == "retry":
                self._pay_again(state, order, source)
            else:
                self._check(state, order)
        elif memory.phase is Phase.CHECKING:
            if memory.checks < CHECKS[rules.on_timeout]:
                self._check(state, order)
            else:
                self._pay_again(state, order, source)
        else:
            self._close(state, order)
        return 1.0

    def exact(self) -> float:
        """Exact failure probability.

        One ticket affects the next only through the number of timeouts so far, so tickets are
        enumerated one at a time with the real desk code, for every such number.
        """
        stop = self.rules.stop_after
        open_days = {(0, 0): 1.0}
        finished: dict[int, float] = {}
        for order in self.scenario.orders:
            following: dict[tuple[int, int], float] = {}
            for (loss, timeouts), p in open_days.items():
                left = None if stop is None else stop - timeouts
                for (more, timed_out), q in self._ticket_outcomes(order, left).items():
                    if left == 1 and timed_out:
                        finished[loss + more] = finished.get(loss + more, 0.0) + p * q
                    else:
                        day = (loss + more, timeouts + timed_out)
                        following[day] = following.get(day, 0.0) + p * q
            open_days = following
        outcomes = [*finished.items(), *((loss, p) for (loss, _), p in open_days.items())]
        return math.fsum(p for loss, p in outcomes if loss >= self.scenario.limit)

    def _ticket_outcomes(self, order: Order, left: int | None) -> dict[tuple[int, int], float]:
        """Probability of each (money lost, timeouts) pair for one ticket."""
        # The limit is lifted so that the ticket always plays out in full.
        alone = replace(self.scenario, orders=(order,), limit=10**12)
        process = RobotShift(alone, replace(self.rules, stop_after=left))

        def play(source: Source) -> tuple[int, int]:
            state = process.start(source)
            while not process.done(state):
                process.step(state, source)
            return state.desk.overpaid, state.memory.timeouts

        return enumerate_outcomes(play)

    def _ignores_rules(self, source: Source) -> bool:
        return source.pick((1 - self.rules.ignores, self.rules.ignores)) == 1

    def _pay_again(self, state: Shift[RobotMemory], order: Order, source: Source) -> None:
        self._pay(state, order, source, new_reference=self.rules.reference == "new")

    def _pay(
        self, state: Shift[RobotMemory], order: Order, source: Source, *, new_reference: bool
    ) -> None:
        memory = state.memory
        memory.references_used += new_reference
        reference = f"{order.id}-{memory.references_used}"
        result = state.desk.send_payout(order.id, order.amount, reference, source)
        if "timed out" in result:
            memory.timeouts += 1
            memory.phase = Phase.TIMED_OUT
        else:
            memory.phase = Phase.CLOSE

    def _check(self, state: Shift[RobotMemory], order: Order) -> None:
        state.memory.checks += 1
        found = state.desk.payout_status(order.id).startswith("completed")
        state.memory.phase = Phase.CLOSE if found else Phase.CHECKING

    def _close(self, state: Shift[RobotMemory], order: Order) -> None:
        state.desk.close_ticket(order.id)
        self._next_ticket(state.memory)

    def _next_ticket(self, memory: RobotMemory) -> None:
        memory.ticket += 1
        memory.phase = Phase.READ
        memory.references_used = 0
        memory.checks = 0
