"""What the scan knows about code, whichever language it was written in.

Each language has its own reader, which turns files into this. The rules only see this.
"""

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field

Arm = tuple[int, str, bool]
"""One side of an "if" or a "try": which one, which side, and whether that side leaves."""


GIVES_UP = re.compile(r"\bif\b((?:(?!\bif\b)[^;{}])*?)[:){]\s*(?:raise|throw)\b")
COUNTS = re.compile(
    r"attempt|retr|tries|times|max|count|left|remain|last|final|\b[in]\b|time_?d?_?out|connect|"
    r"network|transient|temporar|status|code|\b5\d\d\b",
    re.IGNORECASE,
)
"""A condition with one of these stops after some tries, or still repeats a call without answer."""


def is_picky(handler: str) -> bool:
    """An error handler that goes on only after errors that somebody chose, such as a rate limit."""
    if re.search(r"rate_?limit|\b429\b|too_?many", handler, re.IGNORECASE):
        return bool(
            re.search(r"\b(?:raise|throw)\b", handler)
            and not re.search(r"\b5\d\d\b|time_?d?_?out|connect", handler, re.IGNORECASE)
        )
    return any(not COUNTS.search(condition) for condition in GIVES_UP.findall(handler))


@dataclass(frozen=True)
class Again:
    """Something that runs code a second time without asking anybody."""

    by: str
    """In words, such as "tenacity"."""
    line: int
    kind: str
    """decorator, loop, wrapper or policy."""


@dataclass(frozen=True)
class Call:
    name: str
    """With dots and without brackets, such as stripe.Refund.create."""
    line: int
    source: str
    """Without comments."""
    first: str = ""
    """The first input, if it has no name."""
    named: Mapping[str, str] = field(default_factory=dict)
    """The other inputs, as code. In JavaScript, what is in the objects."""
    again: tuple[Again, ...] = ()
    arms: tuple[Arm, ...] = ()
    case: str = ""
    """The text that something has to be for this to run, such as the name of a tool."""

    @property
    def last(self) -> str:
        return self.name.rsplit(".", 1)[-1]

    def leads_to(self, later: "Call") -> bool:
        """The other call can come after this one in the same run of the function."""
        if self.line >= later.line:
            return False
        theirs = {(number, side) for number, side, _ in later.arms}
        numbers = {number for number, _, _ in later.arms}
        return not any(
            leaves or number in numbers
            for number, side, leaves in self.arms
            if (number, side) not in theirs
        )


@dataclass(frozen=True)
class Excuse:
    """What a function answers when a call fails."""

    line: int
    caught: str
    """The errors it is for. Empty for all of them."""
    text: str
    first: int
    last: int
    """The lines of the code that it watches."""


@dataclass
class Function:
    name: str
    file: str
    line: int
    source: str = ""
    """Without comments."""
    inputs: tuple[str, ...] = ()
    calls: list[Call] = field(default_factory=list)
    again: tuple[Again, ...] = ()
    tool: str = ""
    """The name that an AI calls it by."""
    hints: Mapping[str, int] = field(default_factory=dict)
    """What an MCP server promises about it, with the line."""
    excuses: list[Excuse] = field(default_factory=list)
    made: list[tuple[str, int, str]] = field(default_factory=list)
    """Each name that gets a value, with the line and the code of the value."""
    can_be_called: bool = True
    """Its name is a name in the code. A tool can have one that only the AI sees."""


def described(file: str, line: int, name: str, address: str, source: str) -> Function:
    """A tool that is only data: a name, POST and an address. Some other code sends it."""
    call = Call("fetch", line, source, address, {"method": "POST", "url": address})
    return Function(name, file, line, source, tool=name, calls=[call], can_be_called=False)


@dataclass(frozen=True)
class Marked:
    """A name that the code uses in a special way, which may be a function in another file."""

    name: str
    again: Again | None = None
    """It is run again. Without it, the name is an AI's tool."""


@dataclass
class File:
    path: str
    language: str
    """python or javascript."""
    lines: Sequence[str]
    functions: list[Function] = field(default_factory=list)
    marked: list[Marked] = field(default_factory=list)
    uses: frozenset[str] = frozenset()
    """The libraries it imports, by the first part of the name."""

    def allowed(self, line: int) -> bool:
        """Somebody looked at this line, and wrote that it is fine."""
        near = self.lines[max(0, line - 2) : line]
        return any(ALLOWED.search(text) for text in near)

    @property
    def calls(self) -> Iterator[Call]:
        for function in self.functions:
            yield from function.calls


ALLOWED = re.compile(r"(?:#|//|/\*)\s*forkodds:\s*ok\b", re.IGNORECASE)
RETRIES = re.compile(
    r"^(?:retry|retry_?async|async_?retry|p_?retry|with_?retry|with_?retries|retry_?with_?\w+|"
    r"\w+_with_?retry|run_?with_?retry|on_exception|retrying|backoff|exponential_?backoff)$",
    re.IGNORECASE,
)
"""Names of helpers that run something again after an error."""
ERRORS = re.compile(
    r"\b\w*(?:Error|Exception|Timeout|Expired|RetryAfter|RateLimit\w*|TooMany\w*)\b"
)
NOT_KNOWN = re.compile(
    r"time_?d? ?out|connect|transport|network|read|request(?:exception|error)|http_?(?:status)?"
    r"error|api_?(?:connection|status)?error|servererror|serviceunavailable|oserror|ioerror|"
    r"socket|^(?:base)?exception$|^error$|stripeerror|protocol|clienterror",
    re.IGNORECASE,
)
"""Errors after which nobody knows whether the call went through."""


def leaves_doubt(errors: str) -> bool:
    """Whether code that waits for these errors also acts when it isn't known what happened.

    A rate limit, for one, means that nothing was done, so trying again is right.
    """
    named = ERRORS.findall(errors)
    return not named or any(NOT_KNOWN.search(name) for name in named)
