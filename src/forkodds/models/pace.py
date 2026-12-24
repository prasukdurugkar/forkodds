"""Sends requests to an AI again when that can help, and not more at once than it can take.

A test asks an AI many things at the same time, because nearly all of its time is spent waiting.
How many are fine depends on the account, which ForkOdds can't know. So when the provider says that
it's too many, only half as many go out at the same time from then on, and slowly more again.
"""

import threading
import time
from collections.abc import Callable, Mapping
from typing import Protocol, TypeVar

from forkodds.words import GUIDES

T = TypeVar("T")
TOO_MANY = (429, 529)
LONGEST_PAUSE = 60.0
GIVE_UP_AFTER = 300.0
"""Seconds of being told that it's too much, for one request."""


class TryAgain(Exception):
    """This attempt failed, but the next one may not."""

    def __init__(self, why: Exception, too_many: bool = False, wait: float = 0) -> None:
        super().__init__(str(why))
        self.why = why
        self.too_many = too_many
        self.wait = wait
        """How long the provider asks to wait, in seconds."""


class Pace:
    def __init__(self, attempts: int = 6) -> None:
        self._attempts = attempts
        self._change = threading.Condition()
        self._running = 0
        self._most: float | None = None
        """How many may run at the same time. None as long as nobody has complained."""
        self._slowed = -1.0
        self._quiet_until = 0.0
        self._refused = 0

    def send(self, attempt: Callable[[], T]) -> T:
        """``attempt`` raises ``TryAgain``, or anything else to end this at once."""
        failed, until = 0, time.monotonic() + GIVE_UP_AFTER
        while True:
            began = self._enter()
            try:
                answer = attempt()
            except TryAgain as problem:
                if problem.too_many:
                    self._slow_down(began, problem.wait)
                    if time.monotonic() >= until:
                        raise problem.why from None
                    continue
                failed += 1
                if failed >= self._attempts:
                    raise problem.why from None
            else:
                self._speed_up()
                return answer
            finally:
                self._leave()
            time.sleep(2.0 ** (failed - 1))

    def _enter(self) -> float:
        """Wait for a turn. Returns when it began."""
        while True:
            with self._change:
                quiet = self._quiet_until - time.monotonic()
                if quiet <= 0:
                    if self._most is None or self._running < int(self._most):
                        self._running += 1
                        return time.monotonic()
                    self._change.wait(1)
                    continue
            time.sleep(quiet)

    def _leave(self) -> None:
        with self._change:
            self._running -= 1
            self._change.notify()

    def _slow_down(self, began: float, wait: float) -> None:
        with self._change:
            if began > self._slowed:  # Those sent before that say nothing new.
                self._refused += 1
                self._most = max(1.0, self._running / 2)
                self._slowed = time.monotonic()
            pause = min(max(wait, 2.0 ** min(max(self._refused - 1, 0), 6)), LONGEST_PAUSE)
            self._quiet_until = max(self._quiet_until, time.monotonic() + pause)

    def _speed_up(self) -> None:
        with self._change:
            self._refused = 0
            if self._most is not None:
                self._most += 1 / self._most


class Response(Protocol):
    """What the libraries' own kinds of answers have in common."""

    @property
    def status_code(self) -> int: ...
    @property
    def text(self) -> str: ...
    @property
    def headers(self) -> Mapping[str, str]: ...


def check(response: Response, why: Exception) -> None:
    """Raise ``TryAgain`` for answers that may be different next time."""
    status = response.status_code
    if status == 429 and "insufficient_quota" in response.text:
        return  # OpenAI's way of saying that the account has no money left.
    if status in TOO_MANY:
        raise TryAgain(why, too_many=True, wait=asked_to_wait(response))
    if status >= 500:
        raise TryAgain(why)


SERVER_KEY = "FORKODDS_SERVER_KEY"


def no_access(status: int, name: str, headers: Mapping[str, str]) -> str:
    """What to say when the AI wants a key, or doesn't like the one it got."""
    if status != 401:
        return ""
    if any(headers.get(header) for header in ("x-api-key", "authorization")):
        return f"the AI didn't accept the key (401). Check the one in {name}."
    return (
        f"the AI needs a key (401). Put yours in the environment variable {name}. How to do that: "
        f"{GUIDES}/QUICKSTART.md#6-add-your-claude-key"
    )


def asked_to_wait(response: Response) -> float:
    try:
        return max(0.0, float(response.headers.get("retry-after", 0)))
    except ValueError:
        return 0.0  # It can also be a date, which AI providers don't use.
