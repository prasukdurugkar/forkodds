"""Randomness that can be seeded for sampling, or enumerated to get exact answers."""

import hashlib
import math
import random
from collections.abc import Callable, Hashable, Sequence
from typing import Protocol, TypeVar

T = TypeVar("T", bound=Hashable)


class Source(Protocol):
    """The only way a simulation may obtain randomness."""

    def pick(self, weights: Sequence[float]) -> int:
        """Return an index, chosen with probability proportional to its weight."""
        ...

    def seed(self) -> int:
        """Return a fresh integer seed for an outside system, such as a language model."""
        ...


def derive_seed(root: int, *path: int) -> int:
    """Give each run its own seed, so results do not depend on the order runs finish in."""
    text = ",".join(str(part) for part in (root, *path))
    return int.from_bytes(hashlib.blake2b(text.encode(), digest_size=8).digest(), "big")


class RandomSource:
    def __init__(self, seed: int) -> None:
        self._random = random.Random(seed)

    def pick(self, weights: Sequence[float]) -> int:
        target = self._random.random() * math.fsum(weights)
        last_possible = -1
        for index, weight in enumerate(weights):
            if weight <= 0:
                continue
            last_possible = index
            target -= weight
            if target < 0:
                return index
        if last_possible < 0:
            raise ValueError("at least one weight must be positive")
        return last_possible

    def seed(self) -> int:
        return self._random.getrandbits(31)


class _ReplaySource:
    """Follows a fixed list of choices, then takes the first possible option each time."""

    def __init__(self, choices: Sequence[int]) -> None:
        self._choices = choices
        self.taken: list[tuple[int, Sequence[float]]] = []

    def pick(self, weights: Sequence[float]) -> int:
        depth = len(self.taken)
        if depth < len(self._choices):
            index = self._choices[depth]
        else:
            index = next(i for i, weight in enumerate(weights) if weight > 0)
        self.taken.append((index, tuple(weights)))
        return index

    def seed(self) -> int:
        raise TypeError("a simulation that needs outside seeds cannot be enumerated")


def enumerate_outcomes(run: Callable[[Source], T]) -> dict[T, float]:
    """Run every possible path through ``run`` and return the exact outcome probabilities."""
    outcomes: dict[T, float] = {}
    choices: list[int] | None = []
    while choices is not None:
        source = _ReplaySource(choices)
        outcome = run(source)
        probability = math.prod(weights[i] / math.fsum(weights) for i, weights in source.taken)
        outcomes[outcome] = outcomes.get(outcome, 0.0) + probability
        choices = _next_path(source.taken)
    return outcomes


def _next_path(taken: list[tuple[int, Sequence[float]]]) -> list[int] | None:
    for depth in range(len(taken) - 1, -1, -1):
        index, weights = taken[depth]
        for alternative in range(index + 1, len(weights)):
            if weights[alternative] > 0:
                return [i for i, _ in taken[:depth]] + [alternative]
    return None
