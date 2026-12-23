import math

import pytest

from forkodds.randomness import RandomSource, Source, derive_seed, enumerate_outcomes


def test_pick_follows_the_weights_and_never_picks_zero() -> None:
    source = RandomSource(1)
    counts = [0, 0, 0]
    for _ in range(20_000):
        counts[source.pick((1, 0, 3))] += 1
    assert counts[1] == 0
    assert counts[2] / 20_000 == pytest.approx(0.75, abs=0.015)


def test_pick_rejects_weights_that_are_all_zero() -> None:
    with pytest.raises(ValueError, match="positive"):
        RandomSource(1).pick((0, 0))


def test_enumeration_is_exact_when_later_choices_depend_on_earlier_ones() -> None:
    def roll_until_six(source: Source) -> int:
        """Count rolls until a six, stopping after three."""
        for roll in range(1, 4):
            if source.pick((5, 1)) == 1:
                return roll
        return 0

    outcomes = enumerate_outcomes(roll_until_six)
    assert outcomes == pytest.approx({1: 1 / 6, 2: 5 / 36, 3: 25 / 216, 0: 125 / 216})
    assert math.fsum(outcomes.values()) == pytest.approx(1)


def test_derived_seeds_are_stable_and_distinct() -> None:
    assert derive_seed(1, 2, 3) == derive_seed(1, 2, 3)
    seeds = {derive_seed(1, a, b) for a in range(50) for b in range(50)}
    assert len(seeds) == 2_500
    assert derive_seed(1, 23) != derive_seed(12, 3)
