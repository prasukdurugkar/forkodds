"""Small problems whose exact failure probability is known.

They show when splitting pays off and when it does not.
"""

import math
from dataclasses import dataclass, replace

from forkodds.randomness import Source


@dataclass
class LadderState:
    step: int = 0
    slips: int = 0
    false_alarm: bool = False


@dataclass(frozen=True)
class Ladder:
    """Fails once ``needed`` slips happen within ``steps`` steps.

    With ``needed=1`` failure is one sudden mistake. With more, it builds up visibly.
    """

    steps: int
    slip: float
    needed: int
    misleading: bool = False
    """Report a random false alarm as danger, which says nothing about failure."""

    def start(self, source: Source) -> LadderState:
        alarm = self.misleading and source.pick((0.95, 0.05)) == 1
        return LadderState(false_alarm=alarm)

    def step(self, state: LadderState, source: Source) -> float:
        state.step += 1
        state.slips += source.pick((1 - self.slip, self.slip))
        return 1.0

    def done(self, state: LadderState) -> bool:
        return state.step >= self.steps

    def failed(self, state: LadderState) -> bool:
        return state.slips >= self.needed

    def danger(self, state: LadderState) -> float:
        if self.misleading:
            return 1.0 if self.failed(state) else 0.5 * state.false_alarm
        return state.slips / self.needed

    def fork(self, state: LadderState) -> LadderState:
        return replace(state)

    def exact(self) -> float:
        return math.fsum(
            math.comb(self.steps, k) * self.slip**k * (1 - self.slip) ** (self.steps - k)
            for k in range(self.needed, self.steps + 1)
        )
