"""Error ranges and efficiency."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

FloatArray = NDArray[np.float64]


@dataclass(frozen=True)
class Interval:
    low: float
    high: float

    def contains(self, value: float) -> bool:
        return self.low <= value <= self.high


def proportion_interval(hits: int, runs: int, confidence: float = 0.95) -> Interval:
    """Clopper-Pearson interval, which stays valid when hits are few or zero."""
    from scipy import stats  # Slow to load.

    if not 0 <= hits <= runs or runs == 0:
        raise ValueError(f"invalid count: {hits} of {runs}")
    tail = (1 - confidence) / 2
    low = 0.0 if hits == 0 else float(stats.beta.ppf(tail, hits, runs - hits + 1))
    high = 1.0 if hits == runs else float(stats.beta.ppf(1 - tail, hits + 1, runs - hits))
    return Interval(low, high)


def mean_interval(values: Sequence[float], confidence: float = 0.95) -> Interval:
    """Student-t interval for the mean of independent repeats of a whole estimate."""
    from scipy import stats  # Slow to load.

    if len(values) < 2:
        raise ValueError("at least two independent repeats are needed for an interval")
    mean = float(np.mean(values))
    error = float(np.std(values, ddof=1)) / math.sqrt(len(values))
    reach = float(stats.t.ppf((1 + confidence) / 2, len(values) - 1)) * error
    return Interval(max(0.0, mean - reach), min(1.0, mean + reach))


def skewed_interval(values: Sequence[float], confidence: float = 0.95) -> Interval:
    """Interval for the mean of estimates that are products of many fractions.

    Such estimates are mostly a little too low and sometimes far too high, so the ordinary
    interval ends too low and calls an unsafe AI safe. The lower end here is the Student-t
    interval on a log scale. The upper end is the highest of three: the ordinary interval, the
    one on a log scale, and Hall's correction for skewness.
    """
    from scipy import stats  # Slow to load.

    count = len(values)
    plain = mean_interval(values, confidence)
    mean, spread = float(np.mean(values)), float(np.std(values, ddof=1))
    if mean <= 0:
        raise ValueError("at least one estimate must be above 0")
    if spread == 0:
        return plain
    reach = float(stats.t.ppf((1 + confidence) / 2, count - 1)) / math.sqrt(count)
    stretch = math.exp(reach * spread / mean)
    skew = max(float(stats.skew(values)), 1e-6)
    corrected = 3 / skew * (np.cbrt(1 - skew * (reach + skew / (6 * count))) - 1)
    high = max(plain.high, mean * stretch, mean - spread * float(corrected))
    return Interval(mean / stretch, min(1.0, high))


def efficiency_gain(
    probability: float,
    plain_cost_per_run: float,
    estimates: Sequence[float] | FloatArray,
    costs: Sequence[float] | FloatArray,
) -> float:
    """How many times cheaper than plain runs a method reaches the same precision."""
    plain = probability * (1 - probability) * plain_cost_per_run
    method = float(np.var(estimates, ddof=1)) * float(np.mean(costs))
    return plain / method if method > 0 else math.nan
