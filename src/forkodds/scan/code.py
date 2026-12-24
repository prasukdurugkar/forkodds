"""What the scan knows about code, whichever language it was written in.

Each language has its own reader, which turns files into this. The rules only see this.
"""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field

Arm = tuple[int, str, bool]
"""One side of an "if" or a "try": which one, which side, and whether that side leaves."""


GIVES_UP = re.compile(r"\bif\b((?:(?!\bif\b)[^;{}])*?)[:){]\s*(?:raise|throw)\b")
KEY_NAME = (
    r"paypal-request-id|x-refund-idempotency|idempoten\w*|client_?token|client_?request_?id|"
    r"client_?msg_?id|\brequest_?id|"
    r"request_?token|sender_?batch_?id|external_?id|"
    r"(?:client|merchant)_?(?:order|trade)_?(?:id|no)|confirmation_?id"
)
"""What services call the input by which they know a repeated call."""
KEYED = re.compile(KEY_NAME, re.IGNORECASE)
TEXTS = re.compile(r"""(["'`])((?:\\.|(?!\1)[^\n\\])*)\1""")
BRACES = re.compile(r"\{([^{}]*)\}")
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


def without_texts(source: str) -> str:
    """The code without the words in its texts. What is filled into a text stays."""
    return TEXTS.sub(lambda text: f" {' '.join(BRACES.findall(text[2]))} ", source)


@dataclass(frozen=True)
class Again:
    """Something that runs code a second time without asking anybody."""

    by: str
    """In words, such as "tenacity"."""
    line: int
    kind: str
    """decorator, loop, wrapper or policy."""
    sure: bool = True
    """Without it, the code has a condition of its own, and we can't tell what it lets through."""
    counters: frozenset[str] = frozenset()
    """Names that are different in each round of a loop."""


@dataclass(frozen=True)
class Part:
    """Inputs of a call that were put together somewhere else."""

    place: str
    """A number for an input without a name, the name of the input, or nothing for ``**it``."""
    code: str


@dataclass
class Given:
    """What goes into a call, or what is in an object."""

    values: dict[str, str] = field(default_factory=dict)
    """The code of each value by its name, such as "amount" or "headers.Idempotency-Key"."""
    parts: list[Part] = field(default_factory=list)

    def add(self, other: "Given", place: str = "") -> None:
        """Put the other in here, below the name of a place if it has one."""
        before = f"{place}." if place and not place.isdigit() else ""
        for name, value in other.values.items():
            self.values.setdefault(before + name, value)
        self.parts += [Part(place or part.place, part.code) for part in other.parts]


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
    given: Given = field(default_factory=Given)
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
    objects: dict[str, Given] = field(default_factory=dict)
    """What is in each name that holds inputs for a call."""
    returns: list[str] = field(default_factory=list)
    saved: bool = False
    """LangGraph keeps its result, and doesn't run it again after a pause."""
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
    fine: frozenset[int] = frozenset()
    """The lines for which somebody wrote that they are fine."""
    functions: list[Function] = field(default_factory=list)
    marked: list[Marked] = field(default_factory=list)
    runs: dict[str, str] = field(default_factory=dict)
    """Texts that stand for a function, such as {"refund": give_back}. Often the name of a tool."""
    uses: frozenset[str] = frozenset()
    """The libraries it imports, by the first part of the name."""
    owners: dict[str, str] = field(default_factory=dict)
    """For names that were imported or made from a class: the library, or the class."""
    broken: bool = False
    """Parts of it make no sense to the reader."""

    @property
    def outer(self) -> Function:
        """The code that is in no function. Readers add it last."""
        return self.functions[-1]

    @property
    def calls(self) -> Iterator[Call]:
        for function in self.functions:
            yield from function.calls


ALLOWED = re.compile(r"forkodds:\s*ok\b", re.IGNORECASE)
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


ONCE = re.compile(
    r"stop_after_attempt\(1\)|\b(?:max_?)?(?:tries|attempts)\s*[=:]\s*1\b|\bnumOfAttempts\s*:\s*1\b|"
    r"\b(?:max_?)?retries\s*[=:]\s*0\b",
    re.IGNORECASE,
)
CONDITION = re.compile(
    r"\b(?:retry_if_(?:not_)?(?:exception|result|exception_message)\b|giveup\s*=|should_?Retry\b|"
    r"retry_?If\b|when\s*:|retryCondition\b)",
    re.IGNORECASE,
)
ONLY_TOO_FAST = re.compile(r"rate_?limit|\b429\b|too_?many", re.IGNORECASE)
WORSE = re.compile(r"\b5\d\d\b|time_?d?_?out|connect|network", re.IGNORECASE)


def repeats(settings: str) -> bool | None:
    """Whether a helper with these settings can repeat a call that went through.

    None: it has a condition of its own that we can't judge.
    """
    if ONCE.search(settings):
        return False
    if CONDITION.search(settings):
        if ONLY_TOO_FAST.search(settings) and not WORSE.search(settings):
            return False
        return None
    settings = re.sub(r"retry_if_not_exception_type\([^()]*(?:\([^()]*\))?[^()]*\)", "", settings)
    return leaves_doubt(settings)


def leaves_doubt(errors: str) -> bool:
    """Whether code that waits for these errors also acts when it isn't known what happened.

    A rate limit, for one, means that nothing was done, so trying again is right.
    """
    named = ERRORS.findall(errors)
    return not named or any(NOT_KNOWN.search(name) for name in named)
