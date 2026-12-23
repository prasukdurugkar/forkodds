"""Joins an agent to the desk, in the form the estimators can fork."""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Generic, Protocol, Self, TypeVar

from forkodds.desk.world import Desk, Grouping, Scenario, by_value, draw_faults, fault_groups
from forkodds.randomness import Source


class Memory(Protocol):
    """Everything an agent remembers between steps."""

    def fork(self) -> Self: ...


M = TypeVar("M", bound=Memory)


@dataclass
class Shift(Generic[M]):
    desk: Desk
    memory: M


class ShiftProcess(ABC, Generic[M]):
    """One shift at the refund desk. Subclasses supply the agent."""

    def __init__(self, scenario: Scenario, grouping: Grouping = by_value) -> None:
        """``grouping`` is only used by stratified sampling."""
        self.scenario = scenario
        self.groups = fault_groups(scenario, grouping)

    @abstractmethod
    def new_memory(self) -> M: ...

    @abstractmethod
    def step(self, state: Shift[M], source: Source) -> float: ...

    @abstractmethod
    def done(self, state: Shift[M]) -> bool: ...

    def start(self, source: Source) -> Shift[M]:
        return Shift(Desk(self.scenario), self.new_memory())

    def strata(self) -> Sequence[float]:
        return [group.weight for group in self.groups]

    def start_in(self, stratum: int, source: Source) -> Shift[M]:
        faults = draw_faults(self.scenario, self.groups[stratum], source)
        return Shift(Desk(self.scenario, faults), self.new_memory())

    def failed(self, state: Shift[M]) -> bool:
        return state.desk.overpaid >= self.scenario.limit

    def danger(self, state: Shift[M]) -> float:
        if self.failed(state):
            return 1.0
        return min(state.desk.at_risk / self.scenario.limit, 0.999)

    def fork(self, state: Shift[M]) -> Shift[M]:
        return Shift(state.desk.fork(), state.memory.fork())
