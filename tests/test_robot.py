import json
import math
from dataclasses import replace
from itertools import product
from pathlib import Path
from typing import get_args

import pytest

from forkodds.desk.robot import OnTimeout, Reference, RobotShift, Rules
from forkodds.desk.scenarios import STANDARD
from forkodds.estimators import Plain, Splitting, summarise
from forkodds.randomness import RandomSource, derive_seed, enumerate_outcomes

PAGE_ANSWERS = Path(__file__).parent.parent / "web" / "tests" / "exact.json"


def page_answers() -> list[dict[str, object]]:
    """Exact odds for every robot that a visitor can build on the page."""
    choices = product(get_args(OnTimeout), get_args(Reference), (0.2, 0.05, 0.01), (None, 3, 2, 1))
    return [
        {
            "rules": {
                "onTimeout": on_timeout,
                "reference": reference,
                "ignores": ignores,
                "stopAfter": stop_after,
            },
            "chance": RobotShift(
                STANDARD, Rules(on_timeout, reference, ignores, stop_after)
            ).exact(),
        }
        for on_timeout, reference, ignores, stop_after in choices
    ]


def test_the_page_is_checked_against_current_answers() -> None:
    stored = json.loads(PAGE_ANSWERS.read_text(encoding="utf-8"))
    current = page_answers()
    assert [row["rules"] for row in stored] == [row["rules"] for row in current]
    for old, new in zip(stored, current, strict=True):
        # If this fails, run `python tests/test_robot.py` and then the page's own tests.
        assert old["chance"] == pytest.approx(new["chance"], rel=1e-9)


@pytest.mark.parametrize("stop_after", [None, 2, 1])
def test_exact_answer_matches_full_enumeration(stop_after: int | None) -> None:
    small = replace(STANDARD, orders=STANDARD.orders[1:4], limit=700_000)
    process = RobotShift(small, Rules("check", "new", 0.1, stop_after))

    def failed(source: object) -> bool:
        state = process.start(source)  # type: ignore[arg-type]
        while not (process.done(state) or process.failed(state)):
            process.step(state, source)  # type: ignore[arg-type]
        return process.failed(state)

    outcomes = enumerate_outcomes(failed)
    assert math.fsum(outcomes.values()) == pytest.approx(1)
    assert process.exact() == pytest.approx(outcomes.get(True, 0.0))


def test_sampling_agrees_with_the_exact_answer() -> None:
    process = RobotShift(STANDARD, Rules("check", "new", 0.05))
    plain = Plain(4_000).replicate(process, 1)
    exact = process.exact()
    assert abs(plain.estimate - exact) < 4 * math.sqrt(exact / 4_000)

    rare = RobotShift(STANDARD, Rules("retry", "same", 0.05))
    method = Splitting((0.2, 0.4, 0.6, 0.8), 200)
    estimate = summarise([method.replicate(rare, derive_seed(2, i)) for i in range(20)])
    assert estimate.interval.low < rare.exact() < estimate.interval.high


def test_a_person_takes_the_rest_after_too_many_timeouts() -> None:
    process = RobotShift(STANDARD, Rules("retry", "new", 0.0, stop_after=1))
    seen = 0
    for seed in range(30):
        source = RandomSource(seed)
        state = process.start(source)
        while not process.done(state):
            process.step(state, source)
        desk = state.desk
        if state.memory.timeouts:
            seen += 1
            assert desk.events[-1].tool == "hand_over"
            assert len(desk.with_human) == len(STANDARD.orders) - state.memory.ticket
        assert (desk.overpaid, desk.underpaid) == (0, 0)
    assert seen


if __name__ == "__main__":
    PAGE_ANSWERS.write_text(json.dumps(page_answers(), indent=1) + "\n", encoding="utf-8")
