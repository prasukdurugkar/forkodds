import numpy as np
import pytest
from scipy.stats import binomtest

from forkodds.statistics import efficiency_gain, mean_interval, proportion_interval, skewed_interval


@pytest.mark.parametrize(("hits", "runs"), [(0, 30), (3, 200), (30, 30)])
def test_proportion_interval_matches_scipy(hits: int, runs: int) -> None:
    expected = binomtest(hits, runs).proportion_ci(method="exact")
    interval = proportion_interval(hits, runs)
    assert interval.low == pytest.approx(expected.low)
    assert interval.high == pytest.approx(expected.high)


def test_mean_interval_needs_independent_repeats() -> None:
    with pytest.raises(ValueError, match="two independent"):
        mean_interval([0.1])


def test_mean_interval_matches_a_worked_example() -> None:
    # Mean 0.2, standard error 0.1 / sqrt(3), t(2 degrees of freedom) = 4.3027.
    interval = mean_interval([0.1, 0.2, 0.3])
    assert interval.low == 0.0
    assert interval.high == pytest.approx(0.2 + 4.3027 * 0.1 / 3**0.5, abs=1e-4)


def test_gain_is_one_for_plain_sampling() -> None:
    # Variance of a 100-run estimate at p = 0.5 is 0.0025. These two values have that variance.
    spread = (2 * 0.0025) ** 0.5 / 2
    gain = efficiency_gain(0.5, 1.0, [0.5 - spread, 0.5 + spread], [100, 100])
    assert gain == pytest.approx(1)


def test_the_skewed_interval_reaches_further_up_and_stays_above_zero() -> None:
    values = [0, 0, 0.001, 0, 0.004]
    plain, skewed = mean_interval(values), skewed_interval(values)
    assert plain.low == 0 < skewed.low < 0.001 < plain.high < skewed.high
    with pytest.raises(ValueError, match="above 0"):
        skewed_interval([0, 0])


def test_the_skewed_interval_holds_the_truth_when_estimates_are_products() -> None:
    """Products of fractions are close to log-normal. The true mean here is 1."""
    random = np.random.default_rng(1)
    sets = np.exp(random.normal(-0.5, 1, (2_000, 10))).tolist()
    held = np.mean([skewed_interval(values).contains(1) for values in sets])
    plain = np.mean([mean_interval(values).contains(1) for values in sets])
    assert plain < 0.88
    assert held > 0.9
