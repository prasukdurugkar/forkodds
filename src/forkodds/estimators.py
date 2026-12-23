"""Three ways to estimate the probability that a process fails.

Each ``replicate`` call is one complete, independent estimate. Repeating it and looking at
the spread gives the error range, because runs inside one splitting replicate share
ancestors and are not independent of each other.
"""

import math
import random
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar

from forkodds.process import Process, S, StratifiedProcess
from forkodds.randomness import RandomSource, Source, derive_seed
from forkodds.statistics import Interval, proportion_interval, skewed_interval

A = TypeVar("A")
B = TypeVar("B")


class Mapper(Protocol):
    """Applies a function to many inputs and keeps their order."""

    def __call__(self, function: Callable[[A], B], items: Iterable[A], /) -> Iterable[B]: ...


@dataclass(frozen=True)
class Count:
    """How many runs of one group failed, or reached the first level when splitting."""

    weight: float
    hits: int
    runs: int


@dataclass(frozen=True)
class Replicate:
    estimate: float
    cost: float
    runs: int
    first_stage: tuple["Count", ...]
    """What is needed to bound the failure rate when no failure was seen."""
    reached: tuple[float, ...] = ()
    """When splitting: the estimated chance of reaching each level, and last of failing."""
    scaled: tuple[float, ...] = ()
    """The same estimate for each weight that ``weigh`` gives, when splitting."""


@dataclass(frozen=True)
class Plain:
    """Run the process many times and count failures."""

    runs: int

    def replicate(self, process: Process[S], seed: int, mapper: Mapper = map) -> Replicate:
        def run(index: int) -> tuple[bool, float]:
            source = RandomSource(derive_seed(seed, index))
            state = process.start(source)
            cost = _advance(process, state, source, level=None)
            return process.failed(state), cost

        results = list(mapper(run, range(self.runs)))
        hits = sum(failed for failed, _ in results)
        cost = math.fsum(cost for _, cost in results)
        return Replicate(hits / self.runs, cost, self.runs, (Count(1.0, hits, self.runs),))


@dataclass(frozen=True)
class Stratified:
    """Sample each group of starting conditions separately, then weight by its probability.

    Pilot runs decide how to share out the remaining runs. They are not used in the
    estimate itself, which keeps it unbiased.
    """

    pilot_runs_per_stratum: int
    runs: int

    def replicate(
        self, process: StratifiedProcess[S], seed: int, mapper: Mapper = map
    ) -> Replicate:
        weights = process.strata()
        possible = [index for index, weight in enumerate(weights) if weight > 0]

        def run(job: tuple[int, int, int]) -> tuple[bool, float]:
            phase, stratum, index = job
            source = RandomSource(derive_seed(seed, phase, stratum, index))
            state = process.start_in(stratum, source)
            cost = _advance(process, state, source, level=None)
            return process.failed(state), cost

        def sample(phase: int, sizes: dict[int, int]) -> dict[int, list[tuple[bool, float]]]:
            jobs = [(phase, stratum, i) for stratum, size in sizes.items() for i in range(size)]
            grouped: dict[int, list[tuple[bool, float]]] = {stratum: [] for stratum in sizes}
            for (_, stratum, _), result in zip(jobs, mapper(run, jobs), strict=True):
                grouped[stratum].append(result)
            return grouped

        pilot = sample(0, dict.fromkeys(possible, self.pilot_runs_per_stratum))
        appetite = {s: weights[s] * _spread_per_cost(pilot[s]) for s in possible}
        main = sample(1, _share_out(self.runs, appetite))

        counts = tuple(
            Count(weights[s], sum(failed for failed, _ in results), len(results))
            for s, results in main.items()
        )
        estimate = math.fsum(count.weight * count.hits / count.runs for count in counts)
        everything = [result for group in (pilot, main) for r in group.values() for result in r]
        cost = math.fsum(cost for _, cost in everything)
        return Replicate(estimate, cost, len(everything), counts)


@dataclass(frozen=True)
class Splitting:
    """Fork the runs that move towards failure (fixed-effort multilevel splitting).

    ``levels`` are danger scores in rising order. The final stage always ends in the
    failure itself, so ``n`` levels give ``n + 1`` stages.
    """

    levels: tuple[float, ...]
    copies: int

    def __post_init__(self) -> None:
        if list(self.levels) != sorted(set(self.levels)):
            raise ValueError("levels must be distinct and in rising order")
        if self.copies < 1:
            raise ValueError("copies must be at least 1")

    def replicate(
        self,
        process: Process[S],
        seed: int,
        mapper: Mapper = map,
        failures: list[S] | None = None,
        weigh: Callable[[S], Sequence[float]] = lambda state: (1.0,),
    ) -> Replicate:
        """Return one estimate. Pass an empty ``failures`` to collect the runs that failed.

        ``weigh`` says how likely a run's luck really is, compared with how often it is tested.
        The first weight gives the estimate, and any others give ``scaled``. Runs are still
        forked by danger alone, so the estimate stays unbiased (see METHOD.md).
        """
        targets: tuple[float | None, ...] = (*self.levels, None)
        parents: list[int | None] = [None] * self.copies
        previous: list[S] = []
        reached: list[float] = []
        scaled: tuple[float, ...] = ()
        tested = 1.0  # The chance of getting this far, before correcting it.
        cost = 0.0
        runs = 0
        first_stage_hits = 0

        for stage, level in enumerate(targets):

            def run(
                job: tuple[int, int | None],
                stage: int = stage,
                level: float | None = level,
                saved: list[S] = previous,
            ) -> tuple[S, bool, float]:
                index, parent = job
                source = RandomSource(derive_seed(seed, stage, index))
                state = process.start(source) if parent is None else process.fork(saved[parent])
                cost = _advance(process, state, source, level)
                there = level is not None and process.danger(state) >= level
                return state, process.failed(state) or there, cost

            results = list(mapper(run, enumerate(parents)))
            previous = [state for state, _, _ in results]
            cost += math.fsum(spent for _, _, spent in results)
            runs += len(results)

            winners = [index for index, (_, succeeded, _) in enumerate(results) if succeeded]
            weights = [weigh(previous[index]) for index in winners]
            scaled = tuple(
                tested * math.fsum(column) / len(results) for column in zip(*weights, strict=True)
            )
            tested *= len(winners) / len(results)
            reached.append(scaled[0] if scaled else 0.0)
            if stage == 0:
                first_stage_hits = len(winners)
            if not winners:
                break
            if level is None and failures is not None:
                failures.extend(previous[index] for index in winners)
            parents = _choose_parents(winners, self.copies, derive_seed(seed, stage, -1))

        reached += [0.0] * (len(targets) - len(reached))
        first_stage = (Count(1.0, first_stage_hits, self.copies),)
        return Replicate(reached[-1], cost, runs, first_stage, tuple(reached), scaled)


@dataclass(frozen=True)
class Estimate:
    probability: float
    interval: Interval
    replicates: tuple[Replicate, ...]

    @property
    def cost(self) -> float:
        return math.fsum(replicate.cost for replicate in self.replicates)


def summarise(replicates: Sequence[Replicate]) -> Estimate:
    """Combine independent replicates into one estimate with a 95% interval."""
    values = [replicate.estimate for replicate in replicates]
    if any(values):
        interval = skewed_interval(values)
    else:
        interval = Interval(0.0, _upper_bound([replicate.first_stage for replicate in replicates]))
    return Estimate(math.fsum(values) / len(values), interval, tuple(replicates))


def _upper_bound(replicates: Sequence[tuple[Count, ...]], confidence: float = 0.95) -> float:
    """Bound the failure rate when no replicate saw a failure.

    A run must pass the first stage to fail, so that stage's rate bounds the failure rate.
    With several groups each bound is made stricter, so that all of them hold at once.
    """
    groups = list(zip(*replicates, strict=True))
    each = 1 - (1 - confidence) / len(groups)
    return math.fsum(
        group[0].weight
        * proportion_interval(sum(c.hits for c in group), sum(c.runs for c in group), each).high
        for group in groups
    )


@dataclass(frozen=True)
class Climb(Generic[S]):
    """An ordinary run, with a copy saved each time danger reached a new high."""

    end: S
    failed: bool
    highs: list[tuple[float, S]]
    cost: float


def climb(process: Process[S], state: S, source: Source) -> Climb[S]:
    """Play a run to its end."""
    highs: list[tuple[float, S]] = []
    cost = 0.0
    try:
        while True:
            danger = process.danger(state)
            failed = process.failed(state)
            if not failed and danger > (highs[-1][0] if highs else 0.0):
                highs.append((danger, process.fork(state)))
            if failed or process.done(state):
                return Climb(state, failed, highs, cost)
            cost += process.step(state, source)
    finally:
        _release(process, state)


@dataclass(frozen=True)
class PilotStage:
    cost: float
    """The average cost of a run from here to its end."""
    failed: int


def choose_levels(
    process: Process[S],
    copies: int,
    seed: int,
    keep: float = 0.25,
    max_levels: int = 20,
    mapper: Mapper = map,
    first: Sequence[Climb[S]] = (),
    pilot: list[PilotStage] | None = None,
) -> tuple[float, ...]:
    """Pick levels from pilot runs, aiming for at least ``keep`` of the copies to pass each stage.

    Where danger jumps too far for that, the smallest jump becomes the level.

    ``first`` can hold ordinary runs that were already played, to save repeating them.
    Use fresh seeds for the estimate afterwards. Reusing the pilot's would bias it.

    Pass an empty ``pilot`` to learn what each stage's runs cost and how many failed.
    """
    levels: list[float] = []
    starts: list[S] = []
    for stage in range(max_levels):

        def run(index: int, stage: int = stage, starts: list[S] = starts) -> Climb[S]:
            source = RandomSource(derive_seed(seed, stage, index))
            state = process.fork(starts[index]) if starts else process.start(source)
            return climb(process, state, source)

        climbs = first if first and stage == 0 else list(mapper(run, range(copies)))
        if pilot is not None:
            cost = math.fsum(c.cost for c in climbs) / len(climbs)
            pilot.append(PilotStage(cost, sum(c.failed for c in climbs)))
        if sum(c.failed for c in climbs) >= keep * len(climbs):
            break
        floor = levels[-1] if levels else 0.0
        level = _next_level(climbs, floor, keep)
        if level is None:
            break
        levels.append(level)
        entries = [
            next(state for danger, state in c.highs if danger >= level)
            for c in climbs
            if c.highs and c.highs[-1][0] >= level
        ]
        chosen = _choose_parents(list(range(len(entries))), copies, derive_seed(seed, stage, -1))
        starts = [entries[index] for index in chosen if index is not None]
    return tuple(levels)


def threaded(workers: int) -> tuple[ThreadPoolExecutor, Mapper]:
    """Return a pool and its mapper, for processes that wait on a network."""
    pool = ThreadPoolExecutor(max_workers=workers)
    return pool, pool.map


def _advance(process: Process[S], state: S, source: Source, level: float | None) -> float:
    cost = 0.0
    try:
        while not (process.failed(state) or process.done(state)):
            if level is not None and process.danger(state) >= level:
                break
            cost += process.step(state, source)
    finally:
        _release(process, state)
    return cost


def _release(process: Process[S], state: S) -> None:
    """Let go of anything a run holds open, such as a program. It can still be forked."""
    release = getattr(process, "release", None)
    if release is not None:
        release(state)


def _next_level(climbs: Sequence[Climb[S]], floor: float, keep: float) -> float | None:
    """Return the highest danger above ``floor`` that at least ``keep`` of the runs reached.

    Danger often moves in big jumps. If even the smallest one is rarer than that, take it.
    """
    peaks = [1.0 if c.failed else c.highs[-1][0] if c.highs else 0.0 for c in climbs]
    candidates = sorted({danger for c in climbs for danger, _ in c.highs if danger > floor})
    common = [d for d in candidates if sum(peak >= d for peak in peaks) >= keep * len(peaks)]
    if common:
        return common[-1]
    return candidates[0] if candidates else None


def _choose_parents(winners: list[int], copies: int, seed: int) -> list[int | None]:
    """Give every winner the same number of copies, and hand out the remainder at random."""
    each, remainder = divmod(copies, len(winners))
    extra = random.Random(seed).sample(winners, remainder)
    return [*(winner for winner in winners for _ in range(each)), *extra]


def smoothed_rate(hits: Any, runs: int) -> Any:
    """Light smoothing. More would waste runs on large groups that almost never fail."""
    return (hits + 0.02) / (runs + 0.04)


def _spread_per_cost(results: list[tuple[bool, float]]) -> float:
    """Neyman allocation term, smoothed so that an all-zero pilot still gets some runs."""
    rate = smoothed_rate(sum(failed for failed, _ in results), len(results))
    mean_cost = math.fsum(cost for _, cost in results) / len(results)
    return math.sqrt(rate * (1 - rate) / max(mean_cost, 1e-12))


def _share_out(total: int, appetite: dict[int, float]) -> dict[int, int]:
    """Split ``total`` runs in proportion to appetite, with at least one run each."""
    if total < len(appetite):
        raise ValueError(f"{len(appetite)} strata need at least that many runs, got {total}")
    spare = total - len(appetite)
    scale = spare / math.fsum(appetite.values())
    shares = {stratum: 1 + int(want * scale) for stratum, want in appetite.items()}
    leftover = total - sum(shares.values())
    for stratum in sorted(appetite, key=lambda s: appetite[s], reverse=True)[:leftover]:
        shares[stratum] += 1
    return shares
