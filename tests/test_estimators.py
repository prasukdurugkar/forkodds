import math
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from scipy.stats import binomtest

from forkodds.desk.scenarios import STANDARD
from forkodds.desk.scripted import ScriptedShift
from forkodds.estimators import (
    Plain,
    Replicate,
    Splitting,
    Stratified,
    choose_levels,
    summarise,
    threaded,
)
from forkodds.randomness import Source, derive_seed
from forkodds.testbeds import Ladder, LadderState

STAGED = Ladder(steps=10, slip=0.05, needed=3)
SUDDEN = Ladder(steps=10, slip=0.002, needed=1)
MISLED = Ladder(steps=10, slip=0.05, needed=3, misleading=True)
DESK = ScriptedShift(STANDARD)


def repeat(count: int, replicate: Callable[[int], Replicate]) -> list[Replicate]:
    return [replicate(derive_seed(2026, index)) for index in range(count)]


def assert_unbiased(replicates: list[Replicate], exact: float) -> None:
    values = [replicate.estimate for replicate in replicates]
    error = float(np.std(values, ddof=1)) / math.sqrt(len(values))
    assert abs(float(np.mean(values)) - exact) < 4 * error


@pytest.mark.parametrize(
    ("process", "levels"),
    [
        pytest.param(STAGED, (1 / 3, 2 / 3), id="useful levels"),
        pytest.param(STAGED, (0.1, 0.2, 0.5), id="levels crossed in one jump"),
        pytest.param(SUDDEN, (0.5,), id="sudden failure"),
        pytest.param(MISLED, (0.5,), id="misleading danger score"),
    ],
)
def test_splitting_is_unbiased_whatever_the_levels(
    process: Ladder, levels: tuple[float, ...]
) -> None:
    method = Splitting(levels, copies=60)
    assert_unbiased(repeat(1_000, lambda seed: method.replicate(process, seed)), process.exact())


@pytest.mark.slow
@pytest.mark.parametrize(
    "method",
    [Plain(200), Stratified(5, 150), Splitting((0.2, 0.4, 0.6, 0.8), 60)],
    ids=["plain", "stratified", "splitting"],
)
def test_every_method_matches_the_exact_answer_at_the_desk(method: Any) -> None:
    assert_unbiased(repeat(250, lambda seed: method.replicate(DESK, seed)), DESK.exact())


@pytest.mark.slow
def test_intervals_contain_the_truth_about_as_often_as_they_claim() -> None:
    method = Splitting((1 / 3, 2 / 3), copies=60)
    groups = 300
    covered = sum(
        summarise(
            [method.replicate(STAGED, derive_seed(7, group, index)) for index in range(20)]
        ).interval.contains(STAGED.exact())
        for group in range(groups)
    )
    assert covered / groups > 0.90


def test_splitting_helps_only_when_danger_builds_up_visibly() -> None:
    def work(process: Ladder, levels: tuple[float, ...]) -> float:
        runs = repeat(400, lambda seed: Splitting(levels, 100).replicate(process, seed))
        variance = float(np.var([run.estimate for run in runs], ddof=1))
        return variance * float(np.mean([run.cost for run in runs]))

    def plain_work(process: Ladder) -> float:
        p = process.exact()
        return p * (1 - p) * process.steps

    assert plain_work(STAGED) / work(STAGED, (1 / 3, 2 / 3)) > 1.5
    assert plain_work(SUDDEN) / work(SUDDEN, (0.5,)) < 1.2
    assert plain_work(MISLED) / work(MISLED, (0.5,)) < 0.9, "a useless score costs extra"


def test_results_do_not_depend_on_the_number_of_workers() -> None:
    method = Splitting((0.2, 0.6), copies=40)
    pool, mapper = threaded(workers=8)
    with pool:
        assert method.replicate(DESK, 5, mapper) == method.replicate(DESK, 5)


def test_collecting_failures_does_not_change_the_estimate() -> None:
    method = Splitting((0.2, 0.4, 0.6), copies=400)
    failures: list[Any] = []
    recorded = method.replicate(DESK, 3, failures=failures)
    assert recorded == method.replicate(DESK, 3)
    assert failures
    assert all(DESK.failed(state) for state in failures)
    assert recorded.reached[-1] == recorded.estimate
    assert list(recorded.reached) == sorted(recorded.reached, reverse=True)
    assert recorded.estimate == pytest.approx(recorded.reached[-2] * len(failures) / 400)


def test_no_failures_still_gives_a_useful_upper_bound() -> None:
    impossible = Ladder(steps=3, slip=0.1, needed=4)
    replicates = repeat(5, lambda seed: Splitting((0.25, 0.75), 50).replicate(impossible, seed))
    estimate = summarise(replicates)
    assert estimate.probability == 0
    counts = [replicate.first_stage[0] for replicate in replicates]
    hits, runs = sum(count.hits for count in counts), sum(count.runs for count in counts)
    assert (counts[0].weight, runs) == (1, 250)
    # A run passes the first stage with at least one slip in three steps: 27.1%.
    assert 0.271 < estimate.interval.high < 0.4
    assert estimate.interval.high == pytest.approx(
        binomtest(hits, runs).proportion_ci(method="exact").high
    )


class TwoGroups(Ladder):
    """The risky half costs far more per run, so few of its runs are done."""

    def strata(self) -> list[float]:
        return [0.5, 0.5]

    def start_in(self, stratum: int, source: Source) -> LadderState:
        return LadderState(slips=0 if stratum else -self.needed - self.steps)

    def step(self, state: LadderState, source: Source) -> float:
        return super().step(state, source) * (1e4 if state.slips >= 0 else 1)


def test_the_upper_bound_holds_when_groups_differ_in_risk_and_cost() -> None:
    process = TwoGroups(steps=1, slip=0.03, needed=1)
    truth = 0.5 * 0.03
    covered = 0
    unseen = 0
    for study in range(200):
        method = Stratified(2, 100)
        estimate = summarise([method.replicate(process, derive_seed(study, i)) for i in (0, 1)])
        if estimate.probability == 0:
            unseen += 1
            covered += estimate.interval.high >= truth
    assert unseen > 50
    assert covered == unseen


def test_chosen_levels_are_rising_and_give_an_unbiased_estimate() -> None:
    levels = choose_levels(STAGED, copies=300, seed=11)
    assert levels == pytest.approx((1 / 3, 2 / 3))
    method = Splitting(levels, copies=60)
    assert_unbiased(repeat(600, lambda seed: method.replicate(STAGED, seed)), STAGED.exact())


@pytest.mark.parametrize("levels", [(0.5, 0.2), (0.3, 0.3)])
def test_levels_must_rise(levels: tuple[float, ...]) -> None:
    with pytest.raises(ValueError, match="rising"):
        Splitting(levels, 10)
