"""Measures what each method gains over plain runs, on problems with exact answers."""

import math
from collections.abc import Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from typing import Any

import numpy as np

from forkodds.desk.scenarios import STANDARD
from forkodds.desk.scripted import ScriptedShift
from forkodds.desk.world import by_order, by_value
from forkodds.estimators import Plain, Replicate, Splitting, Stratified, smoothed_rate
from forkodds.randomness import derive_seed
from forkodds.statistics import Interval, efficiency_gain
from forkodds.testbeds import Ladder

DESK = ScriptedShift(STANDARD, grouping=by_value)
DESK_BY_ORDER = ScriptedShift(STANDARD, grouping=by_order)
STAGED = Ladder(steps=10, slip=0.02, needed=3)
MISLED = Ladder(steps=10, slip=0.02, needed=3, misleading=True)
SUDDEN = Ladder(steps=10, slip=0.0001, needed=1)


@dataclass(frozen=True)
class Case:
    problem: str
    method_name: str
    process: ScriptedShift | Ladder
    method: Splitting | Stratified
    share: float = 1.0
    """Part of the requested repeats to do. Below 1 where each repeat is large."""


CASES = (
    Case("Refund desk", "splitting", DESK, Splitting((0.2, 0.4, 0.6, 0.8), 200)),
    Case("Refund desk", "stratified", DESK, Stratified(300, 5_000), share=0.25),
    Case("Three visible slips", "splitting", STAGED, Splitting((1 / 3, 2 / 3), 1_000)),
    Case("One sudden mistake", "splitting", SUDDEN, Splitting((0.5,), 2_000)),
    Case("Useless danger score", "splitting", MISLED, Splitting((0.5,), 2_000)),
)
"""The stratified rival gets a large budget, so that its pilot runs are a small part of it.
The cheap cases use many copies, because a gain is only known well after many failures."""


@dataclass(frozen=True)
class Row:
    problem: str
    method_name: str
    exact: float
    measured: float
    standard_errors_off: float
    gain: float
    gain_interval: Interval


def compare(repeats: int, seed: int, workers: int) -> Iterator[Row]:
    with ProcessPoolExecutor(workers) as pool:
        for number, case in enumerate(CASES):
            count = max(2, round(repeats * case.share))
            jobs = [(case, derive_seed(seed, number, index)) for index in range(count)]
            replicates = list(pool.map(_replicate, jobs, chunksize=max(1, count // 50)))
            yield _row(case, replicates, derive_seed(seed, number, -1))


def best_stratified_gain(process: ScriptedShift) -> float:
    """The most that stratifying by this process's fault groups could gain.

    This assumes the ideal share of runs for each group, known in advance and for free, and
    that every run costs the same.
    """
    p = process.exact()
    spread = sum(
        weight * math.sqrt(chance * (1 - chance))
        for weight, chance in zip(process.strata(), process.exact_by_stratum(), strict=True)
    )
    return p * (1 - p) / spread**2


def tuned_stratified_gain(process: ScriptedShift, shifts: int, seed: int) -> tuple[float, int]:
    """The best gain stratifying can expect for a budget of ``shifts``, pilot runs included.

    Tries many pilot sizes and returns the best gain with the size that gave it. Failure rates
    of the groups are known exactly here, so only the pilot's luck has to be simulated. Every
    shift is taken to cost the same.
    """
    random = np.random.default_rng(seed)
    weights = np.array(process.strata())
    chances = np.array(process.exact_by_stratum())
    p = process.exact()
    best = (0.0, 0)
    for share in (0.005, 0.01, 0.02, 0.03, 0.05, 0.1, 0.2, 0.3, 0.5):
        pilot = max(1, round(share * shifts / len(weights)))
        main = shifts - pilot * len(weights)
        if main < len(weights):
            break
        rates = smoothed_rate(random.binomial(pilot, chances, (4_000, len(weights))), pilot)
        appetite = weights * np.sqrt(rates * (1 - rates))
        runs = 1 + (main - len(weights)) * appetite / appetite.sum(axis=1, keepdims=True)
        variance = float((weights**2 * chances * (1 - chances) / runs).sum(axis=1).mean())
        best = max(best, (p * (1 - p) / variance / shifts, pilot))
    return best


def _replicate(job: tuple[Case, int]) -> Replicate:
    case, seed = job
    return _run(case.method, case.process, seed)


def _run(method: Plain | Splitting | Stratified, process: Any, seed: int) -> Replicate:
    return method.replicate(process, seed)


def _row(case: Case, replicates: Sequence[Replicate], seed: int) -> Row:
    exact = case.process.exact()
    plain = _run(Plain(20_000), case.process, seed)
    plain_cost = plain.cost / plain.runs
    estimates = np.array([replicate.estimate for replicate in replicates])
    costs = np.array([replicate.cost for replicate in replicates])

    random = np.random.default_rng(seed)
    picks = random.integers(0, len(estimates), size=(2_000, len(estimates)))
    gains = [efficiency_gain(exact, plain_cost, estimates[pick], costs[pick]) for pick in picks]
    low, high = np.nanquantile(gains, (0.025, 0.975))
    error = float(np.std(estimates, ddof=1)) / math.sqrt(len(estimates))
    return Row(
        case.problem,
        case.method_name,
        exact,
        float(np.mean(estimates)),
        (float(np.mean(estimates)) - exact) / error if error else 0.0,
        efficiency_gain(exact, plain_cost, estimates, costs),
        Interval(float(low), float(high)),
    )


BUDGET = 43_000
"""Ordinary shifts. Splitting then measures the desk's odds to within about 10%."""


def print_comparison(repeats: int, seed: int, workers: int) -> None:
    print(
        f"{'Problem':22}{'Method':24}{'exact':>9}{'measured':>10}{'error':>9}"
        f"{'gain over plain runs':>24}"
    )
    for row in compare(repeats, seed, workers):
        gain = f"{row.gain:.1f}x ({row.gain_interval.low:.1f} to {row.gain_interval.high:.1f})"
        off = f"{row.standard_errors_off:+.1f} se"
        print(
            f"{row.problem:22}{row.method_name:24}{row.exact:>9.4%}{row.measured:>10.4%}"
            f"{off:>9}{gain:>24}",
            flush=True,
        )
    print(f"\nStratified sampling on the refund desk, for a budget of {BUDGET:,} shifts:")
    for name, process in (("4 groups by value", DESK), ("64 groups by order", DESK_BY_ORDER)):
        tuned, pilot = tuned_stratified_gain(process, BUDGET, seed)
        print(
            f"  {name:20}{tuned:5.1f}x with the best pilot size ({pilot} per group), "
            f"{best_stratified_gain(process):.1f}x if tuning were free and perfect"
        )
