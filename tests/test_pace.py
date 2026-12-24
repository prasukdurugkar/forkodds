"""Requests to an AI are sent again when that can help, and slow down when they are too many."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest

from forkodds.models import pace as module
from forkodds.models.pace import Pace, TryAgain, check
from forkodds.project import AgentSettings, Project, TestSettings
from forkodds.world import World


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(module, "time", clock)
    return clock


class Ai:
    """Gives these answers, one after the other."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)

    def __call__(self) -> str:
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return str(answer)


def busy(wait: float = 0) -> TryAgain:
    return TryAgain(ConnectionError("429"), too_many=True, wait=wait)


def broken() -> TryAgain:
    return TryAgain(ConnectionError("500"))


def test_a_passing_problem_is_tried_again_with_longer_pauses(clock: Clock) -> None:
    assert Pace().send(Ai(broken(), broken(), broken(), "fine")) == "fine"
    assert clock.slept == [1, 2, 4]


def test_a_lasting_problem_is_shown(clock: Clock) -> None:
    with pytest.raises(ConnectionError, match="500"):
        Pace(attempts=3).send(Ai(broken(), broken(), broken(), "too late"))
    with pytest.raises(ValueError, match="wrong"):
        Pace().send(Ai(ValueError("wrong"), "never asked"))


def test_it_waits_as_long_as_the_provider_asks(clock: Clock) -> None:
    assert Pace().send(Ai(busy(17), "fine")) == "fine"
    assert clock.slept == [17]


def test_too_many_requests_dont_use_up_the_attempts(clock: Clock) -> None:
    assert Pace(attempts=1).send(Ai(*[busy()] * 6, "fine")) == "fine"
    assert clock.slept == [1, 2, 4, 8, 16, 32]


def test_it_gives_up_after_some_minutes(clock: Clock) -> None:
    with pytest.raises(ConnectionError, match="429"):
        Pace().send(Ai(*[busy()] * 100))
    assert 300 <= clock.now - 1000 <= 400


def test_fewer_run_at_the_same_time_after_a_complaint() -> None:
    """A provider that takes 3 at a time. Everything still gets an answer."""
    pace, lock = Pace(), threading.Lock()
    running = most = refused = 0

    def attempt() -> str:
        nonlocal running, most, refused
        with lock:
            running += 1
            most = max(most, running)
            full = running > 3
            refused += full
        time.sleep(0.01)
        with lock:
            running -= 1
        if full:
            raise busy(0.01)
        return "fine"

    began = time.monotonic()
    with ThreadPoolExecutor(12) as pool:
        answers = list(pool.map(lambda _: pace.send(attempt), range(60)))
    # Twelve that are refused at once are one complaint, and not a reason to wait a minute.
    assert time.monotonic() - began < 40
    assert answers == ["fine"] * 60
    assert most > 3
    assert refused < 60


@pytest.mark.parametrize(
    ("status", "text", "too_many"), [(429, "slow down", True), (529, "", True), (503, "", False)]
)
def test_which_answers_are_worth_another_try(status: int, text: str, too_many: bool) -> None:
    response = httpx.Response(status, text=text, headers={"retry-after": "7"})
    with pytest.raises(TryAgain) as caught:
        check(response, ConnectionError("no"))
    assert caught.value.too_many is too_many
    assert caught.value.wait == (7 if too_many else 0)


def test_which_answers_are_final() -> None:
    check(httpx.Response(400), ConnectionError("no"))
    check(httpx.Response(429, text='{"code": "insufficient_quota"}'), ConnectionError("no"))


def test_how_many_runs_go_on_at_the_same_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("os.cpu_count", lambda: 8)

    def workers(**agent: Any) -> int:
        return Project(World, AgentSettings(**agent)).workers

    assert workers() == 16
    assert workers(url="http://localhost:11434/v1") == 4
    assert workers(target="pretend") == 4
    assert workers(kind="start", target="python agent.py") == 8
    assert workers(kind="start", target="x", openai_url="http://localhost:11434/v1") == 4
    assert workers(kind="webhook", target="http://localhost:9000") == 4
    assert Project(World, test=TestSettings(workers=3)).workers == 3
