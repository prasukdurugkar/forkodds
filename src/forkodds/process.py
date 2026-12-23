"""What a simulation must provide so that ForkOdds can fork it."""

from collections.abc import Sequence
from typing import Protocol, TypeVar

from forkodds.randomness import Source

S = TypeVar("S")


class Process(Protocol[S]):
    """A simulation that moves in steps and can be saved and copied between steps.

    Three rules keep estimates correct:

    * everything that affects the future is in the state, or drawn from the source;
    * once ``failed`` is true it stays true;
    * ``danger`` depends only on the state so far.
    """

    def start(self, source: Source) -> S: ...

    def step(self, state: S, source: Source) -> float:
        """Advance ``state`` in place and return what the step cost."""
        ...

    def done(self, state: S) -> bool: ...

    def failed(self, state: S) -> bool: ...

    def danger(self, state: S) -> float:
        """Say how close the state looks to failure, from 0 to 1."""
        ...

    def fork(self, state: S) -> S:
        """Return an independent copy: changing one must never change the other."""
        ...


class StratifiedProcess(Process[S], Protocol[S]):
    """A process whose starting conditions fall into groups of known probability."""

    def strata(self) -> Sequence[float]: ...

    def start_in(self, stratum: int, source: Source) -> S: ...
