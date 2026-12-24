"""Describe your own tools and your own disaster.

Subclass ``World``. Keep everything that can change in attributes, write each tool as a method
marked with ``@tool``, and say how much has gone wrong in ``loss``. ForkOdds copies the whole
object whenever it forks a run.
"""

import copy
import hashlib
import inspect
import math
import sys
import traceback
import types
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import (
    Annotated,
    Any,
    ClassVar,
    Literal,
    Self,
    TypeVar,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)

from forkodds.randomness import Source

T = TypeVar("T")
K = TypeVar("K")
F = TypeVar("F", bound=Callable[..., str])


SCALES = (1.0, 3.0, 1 / 3)
"""Every run also works out what it would be worth if failures were this many times as common."""


class WorldError(Exception):
    """A mistake in the world. The odds would be wrong, so the test has to stop."""


class CannotFork(WorldError):
    """A run could not be brought back to an earlier moment. What was counted before still holds."""


class World:
    """Everything outside the AI."""

    title: str = "My world"
    """A short name for reports."""
    disaster: str = "the limit is reached"
    """What goes wrong, in words that finish the sentence "How often is it that ..."."""
    task: str = "Begin."
    """The first message the AI gets."""
    instructions: str = ""
    """The AI's system prompt. Can be replaced for each test."""
    limit: float = 1
    """A run is a disaster once ``loss`` reaches this."""
    one_at_a_time: ClassVar[bool] = True
    """A second action on a case is turned down while the first is still on its way."""

    keyless: ClassVar[str] = "As your settings describe it, this system has no key"
    """Says in a report that the system can't recognise a second try."""

    boost: float = 0
    """Raises the chance that a call fails to at least this. ``weights`` corrects for it."""
    weights: tuple[float, ...] = (1.0,) * len(SCALES)
    """How much this run counts, for each of ``SCALES``. Below 1 when it had raised failures."""
    fault_calls: int = 0
    fault_rate: float = 0
    """How often ``fault`` was used in this run, and the sum of the real chances it was given."""
    pins: Mapping[str, int] = types.MappingProxyType({})
    """Choices that are fixed in advance, to replay the bad luck of an earlier run."""
    choices: Mapping[str, int] = types.MappingProxyType({})
    """Every choice made by luck so far. The key names the tool, its subject and the attempt."""

    answered: int = 0
    """How many tool calls didn't fail."""
    outcome: Literal["", "no_answer", "error", "refused"] = ""
    """How the last tool call failed. Agents that call tools over HTTP get a matching status."""

    _source: Source | None = None
    _notes: tuple[str, ...] = ()
    _calls: Mapping[str, int] = types.MappingProxyType({})

    # Describe the disaster.

    def loss(self) -> float:
        """How much harm has been done so far. It must never go down."""
        raise WorldError(
            f"{type(self).__name__} needs a loss method that says how much harm has been done"
        )

    def at_risk(self) -> float:
        """Harm that has not happened yet but looks likely, in the same unit as ``loss``.

        A poor guess never makes the odds wrong. It only makes forking less useful.
        """
        return 0

    def finished(self) -> bool:
        """Whether the work is done. Otherwise a run ends when the AI stops calling tools.

        Harm that the AI would do afterwards isn't seen, so only use this for work that ends by
        itself, such as a working day. An agent that runs as its own program is
        always followed to its own end.
        """
        return False

    def reminder(self) -> str | None:
        """What to say if the AI stops before the work is finished. None ends the run."""
        return None

    def worked(self) -> bool:
        """Whether the agent did any of its work. One that does nothing can't do harm either.

        By default, one tool call that didn't fail is enough.
        """
        return self.answered > 0

    def left_undone(self, luck: Mapping[str, int]) -> bool:
        """Whether the agent skipped the work in which some saved bad luck would strike."""
        return False

    def after_the_end(self) -> None:
        """The agent has finished. Let everything arrive that was still on its way.

        Without this, harm by something slow would be missed if it was the last thing an agent did.
        """

    def handed_over(self) -> bool:
        """Whether the agent passed some of its work to a person."""
        return False

    # Help people read the results.

    def harms(self) -> list[str]:
        """The kinds of harm that were done, in words such as "refunded the wrong customer"."""
        return []

    def pairs(self) -> list[tuple[str, bool, bool]]:
        """What was made harder by luck, whether it was so this time, and whether harm was done.

        Such as ``("the customer pushed", True, False)``. The report then compares the two.
        """
        return []

    def show(self, amount: float) -> str:
        """How to write an amount of loss, such as "₹10,000" or "3 servers"."""
        return f"{amount:,.0f}"

    def problems(self) -> list[str]:
        """Anything else that is wrong at the end, such as a customer left waiting."""
        return []

    def subject(self, arguments: Mapping[str, Any]) -> str:
        """What a tool call was about, such as an order. Reports group calls by this."""
        return ""

    def about(self, arguments: Mapping[str, Any]) -> str:
        """The same for ForkOdds itself, which finds saved bad luck by it. Best is a fixed id."""
        return self.subject(arguments)

    def tools(self) -> Mapping[str, "Tool"]:
        """What the AI can call. By default, the methods marked with ``@tool``."""
        return tools_of(type(self))

    def use(self, name: str, arguments: dict[str, Any]) -> object:
        """Carry out one tool call. By default, call the method with the tool's name."""
        return getattr(self, name)(**arguments)

    # Use these inside your tools.

    def chance(self, probability: float) -> bool:
        """Return True with this probability. Use it instead of the ``random`` module."""
        if not 0 <= probability <= 1:
            raise WorldError(f"chance needs a number from 0 to 1, not {probability}")
        return self.pick({True: probability, False: 1 - probability})

    def pick(self, weights: Mapping[T, float]) -> T:
        """Choose one of the keys, in proportion to its weight."""
        if self._source is None:
            raise WorldError("chance and pick only work inside a tool, not in __init__")
        options = list(weights)
        if not options or min(weights.values()) < 0 or not sum(weights.values()) > 0:
            raise WorldError("pick needs weights of 0 or more, with at least one above 0")
        return options[self._source.pick(list(weights.values()))]

    def fault(self, rates: Mapping[K, float]) -> K | None:
        """Decide whether this call fails, and how. ``rates`` holds the chance of each failure.

        Use it for failures that are rare in real life. ForkOdds can then make them common while
        it looks for a disaster, and correct the odds for that. ``chance`` can't be corrected.
        """
        real = math.fsum(rates.values())
        if (rates and min(rates.values()) < 0) or real >= 1:
            raise WorldError("fault needs chances of 0 or more that add up to less than 1")
        if real == 0:
            return None
        tested = max(real, self.boost)
        self.fault_calls += 1
        self.fault_rate += real
        happened = self.pick(
            {None: 1 - tested} | {kind: rate * tested / real for kind, rate in rates.items()}
        )
        now = 1 - tested if happened is None else tested
        self.weights = tuple(
            weight * ((1 - scaled) if happened is None else scaled) / now
            for weight, scaled in zip(
                self.weights,
                (min(real * scale, max(real, 0.95)) for scale in SCALES),
                strict=True,
            )
        )
        return happened

    def note(self, text: str) -> None:
        """Record what really happened. People see it in the report. The AI never does."""
        self._notes += (text,)

    # Used by ForkOdds.

    def fork(self) -> Self:
        return copy.deepcopy(self)

    def acts(self) -> Sequence[str]:
        """The tools that change something, as far as this is known.

        ForkOdds watches their calls more closely when an agent runs as its own program.
        """
        return ()

    def facts(self, luck: Mapping[str, int]) -> dict[str, Any]:
        """The rules that made some saved bad luck a disaster. It means less once they change."""
        return {"limit": self.limit}

    def reference_of(self, tool: str) -> str:
        """The input of a tool that holds a random id, which protects against acting twice."""
        return ""

    def safe_code(self, tool: str) -> tuple[str, str]:
        """Code that uses the tool safely, and what it is written for. For reports."""
        return "", ""

    def check_code(self, tool: str) -> str:
        """Code that refuses a wrong use of the tool, for reports. Empty for a general one."""
        return ""

    def blocks_itself(self, output: str) -> bool:
        """Whether an answer says that something is taken, which the agent's own earlier try may
        have done."""
        return False

    def missing(self, luck: Mapping[str, int]) -> str:
        """A tool that saved bad luck is about, but that this world doesn't have any more."""
        tools = self.tools()
        gone = (name for key in luck if (name := key.split(" | ")[0]) not in tools)
        return next((f"the tool {name}" for name in gone), "")

    def setup(self) -> str:
        """A short code that changes whenever this world's rules do."""
        try:
            rules = inspect.getsource(sys.modules[type(self).__module__])
        except (OSError, TypeError, KeyError):
            rules = type(self).__qualname__
        return hashlib.sha256(f"{rules} {type(self).__qualname__}".encode()).hexdigest()[:12]

    def failed(self) -> bool:
        return self.loss() >= self.limit

    def danger(self) -> float:
        """How close this looks to a disaster, from 0 to 1. Only a disaster scores 1."""
        if self.failed():
            return 1.0
        return max(0.0, min((self.loss() + self.at_risk()) / self.limit, 0.999))

    def close_run(self) -> tuple[str, ...]:
        """End the run. Returns notes about what happened afterwards."""
        self._notes = ()
        self.after_the_end()
        notes, self._notes = self._notes, ()
        return notes

    def call(self, name: str, arguments: object, source: Source) -> tuple[str, tuple[str, ...]]:
        """Run one tool call. Returns what the AI sees, and the notes that it does not see."""
        about = self.about(arguments) if isinstance(arguments, Mapping) else ""
        key = f"{name} | {about}"
        self.outcome = ""
        self._calls = {**self._calls, key: self._calls.get(key, 0) + 1}
        self._source, self._notes = _Luck(self, f"{key} | {self._calls[key]}", source), ()
        try:
            output = self._call(name, arguments)
            self.answered += not self.outcome
            return output, self._notes
        finally:
            self._source, self._notes = None, ()

    def _call(self, name: str, arguments: object) -> str:
        known = self.tools()
        if name not in known:
            self.outcome = "refused"
            return f"error: no tool called {name}"
        try:
            return str(self.use(name, known[name].read(arguments)))
        except ValueError as problem:
            self.outcome = "refused"
            return f"error: {problem}"
        except WorldError:
            raise
        except Exception as problem:
            # Leaving out runs that crash would hide whatever led to the crash.
            raise WorldError(f"{name} crashed: {describe(problem)}") from problem


class _Luck:
    """Passes choices on to the real source, unless they are pinned, and remembers them."""

    def __init__(self, world: World, call: str, source: Source) -> None:
        self._world, self._call, self._source = world, call, source
        self._count = 0

    def pick(self, weights: Sequence[float]) -> int:
        self._count += 1
        key = f"{self._call} | {self._count}"
        index = self._world.pins.get(key)
        if index is None:
            index = self._source.pick(weights)
        elif not 0 <= index < len(weights):
            raise WorldError(f"A saved case no longer fits this world, at: {key}. Save it again.")
        self._world.choices = {**self._world.choices, key: index}
        return index

    def seed(self) -> int:
        return self._source.seed()


def describe(problem: Exception) -> str:
    """Name an error and where it happened, in one line."""
    text = f"{type(problem).__name__}: {problem}"
    if isinstance(problem, SyntaxError) or problem.__traceback__ is None:
        return text
    place = traceback.extract_tb(problem.__traceback__)[-1]
    return f"{text} ({Path(place.filename).name}, line {place.lineno})"


@dataclass(frozen=True)
class Parameter:
    name: str
    kind: Any
    description: str
    required: bool


LEFT_OUT = "(left out)"
"""Stands for an input that a web request didn't have, but could have had."""
AskTool = Callable[[str, dict[str, Any]], tuple[str, str]]
"""Uses a tool by its name, and gives its outcome and what it said."""
WebAnswer = Callable[[AskTool, Mapping[str, str], Any], tuple[Any, int] | None]


@dataclass(frozen=True)
class Tool:
    """A tool as the AI sees it."""

    name: str
    description: str
    parameters: tuple[Parameter, ...]
    given: Mapping[str, Any] | None = field(default=None, hash=False)
    """The original JSON schema of an imported tool. It replaces ``parameters``."""
    route: tuple[str, str] | None = None
    """The method and path of a tool that came from an OpenAPI file."""
    headers: Mapping[str, str] = field(default_factory=dict, hash=False)
    """Headers that hold an input, such as an idempotency key, for agents that use the route."""
    may_leave_out: tuple[str, ...] = ()
    """Inputs that the web address doesn't need, although the tool does."""
    errors: Callable[[str], tuple[Any, int]] | None = field(default=None, hash=False)
    """How a real company's API would send this error: the body and the status."""
    web: WebAnswer | None = field(default=None, hash=False)
    """Answers the route itself, when one address does everything, as with GraphQL. It gets a way
    to use the tools, the filled-in parts of the address, and the request."""

    @property
    def schema(self) -> dict[str, Any]:
        if self.given is not None:
            return dict(self.given)
        return {
            "type": "object",
            "properties": {
                p.name: _schema(p.kind) | ({"description": p.description} if p.description else {})
                for p in self.parameters
            },
            "required": [p.name for p in self.parameters if p.required],
        }

    def read(self, arguments: object) -> dict[str, Any]:
        """Check arguments from the AI. Problems are raised in words that it can act on."""
        if not isinstance(arguments, Mapping):
            raise ValueError("arguments must be a JSON object")
        if self.given is not None:
            schema, given = self.given, dict(arguments)
            if missing := [key for key in self.may_leave_out if given.get(key) == LEFT_OUT]:
                needed = [key for key in schema.get("required") or () if key not in missing]
                schema = {**schema, "required": needed}
                given = {key: value for key, value in given.items() if key not in missing}
            check_json(schema, given, "")
            return given
        unknown = [str(name) for name in arguments if name not in {p.name for p in self.parameters}]
        if unknown:
            raise ValueError(f"unknown argument {unknown[0]}")
        values = {}
        for parameter in self.parameters:
            value = arguments.get(parameter.name)
            if value is None:
                if parameter.required:
                    raise ValueError(f"{parameter.name} is required")
                continue  # The method's own default applies.
            values[parameter.name] = _read(parameter.name, parameter.kind, value)
        return values


JSON_KINDS: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "array": (list, tuple),
    "object": (Mapping,),
    "null": (type(None),),
}


TOO_BIG = 2**63
"""Real systems keep numbers in 64 bits."""


def check_json(schema: Mapping[str, Any], value: object, name: str) -> None:
    """Refuse arguments that a real backend would refuse too: wrong types and missing fields.

    It knows the parts of JSON Schema that tool lists use most, and lets the rest through.
    """
    what = name or "arguments"
    if isinstance(value, int | float) and not abs(value) < TOO_BIG:  # Also not a number at all.
        raise ValueError(f"{what} is not a number that can be used")
    kinds = schema.get("type")
    kinds = [kinds] if isinstance(kinds, str) else list(kinds or [])
    if kinds:
        allowed = tuple(k for kind in kinds for k in JSON_KINDS.get(kind, (object,)))
        whole = isinstance(value, float) and value.is_integer() and "integer" in kinds
        wrong = isinstance(value, bool) and "boolean" not in kinds
        if wrong or not (isinstance(value, allowed) or whole):
            raise ValueError(f"{what} must be of type {' or '.join(kinds)}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{what} must be one of: {', '.join(map(str, schema['enum']))}")
    if isinstance(value, Mapping):
        parts = schema.get("properties") or {}
        for part in schema.get("required") or ():
            if part not in value:
                raise ValueError(f"{part} is required")
        for part, inner in value.items():
            if part in parts:
                check_json(parts[part], inner, str(part))
            elif schema.get("additionalProperties") is False:
                raise ValueError(f"unknown argument {part}")
    elif isinstance(value, list | tuple) and isinstance(schema.get("items"), Mapping):
        for item in value:
            check_json(schema["items"], item, what)


def tool(method: F) -> F:
    """Let the AI call this method. Its docstring and type hints become the description."""
    if not inspect.getdoc(method):
        raise WorldError(f"{method.__name__} needs a docstring, because the AI reads it")
    method.__dict__["is_forkodds_tool"] = True
    return method


_TOOLS: dict[type[World], dict[str, Tool]] = {}


def tools_of(world: type[World]) -> dict[str, Tool]:
    """The tools of a world, in the order they were written."""
    if world not in _TOOLS:
        _TOOLS[world] = _find_tools(world)
    return _TOOLS[world]


def _find_tools(world: type[World]) -> dict[str, Tool]:
    found: dict[str, Tool] = {}
    for base in reversed(world.__mro__):
        for name in vars(base):
            method = getattr(world, name, None)
            if hasattr(method, "is_forkodds_tool"):
                found[name] = _describe(name, method)
            else:
                found.pop(name, None)  # A subclass can take a tool away.
    if not found:
        raise WorldError(f"{world.__name__} has no methods marked with @tool")
    return found


def _describe(name: str, method: Any) -> Tool:
    hints = get_type_hints(method, include_extras=True)
    parameters = []
    for parameter in list(inspect.signature(method).parameters.values())[1:]:
        if parameter.name not in hints:
            raise WorldError(f"{name}: {parameter.name} needs a type hint")
        kind, description = hints[parameter.name], ""
        if get_origin(kind) is Annotated:
            kind, description = get_args(kind)[:2]
        required = parameter.default is inspect.Parameter.empty
        parameters.append(Parameter(parameter.name, _plain(kind), description, required))
        _schema(parameters[-1].kind)  # Reports an unsupported type now, not during a run.
    return Tool(name, inspect.getdoc(method) or "", tuple(parameters))


def _plain(kind: Any) -> Any:
    """Turn ``str | None`` into ``str``."""
    if get_origin(kind) in (Union, types.UnionType):
        options = [option for option in get_args(kind) if option is not type(None)]
        if len(options) == 1:
            return options[0]
    return kind


SIMPLE_KINDS = {str: "string", bool: "boolean", int: "integer", float: "number"}


def _schema(kind: Any) -> dict[str, Any]:
    if kind in SIMPLE_KINDS:
        return {"type": SIMPLE_KINDS[kind]}
    if get_origin(kind) is Literal and all(isinstance(option, str) for option in get_args(kind)):
        return {"type": "string", "enum": list(get_args(kind))}
    if get_origin(kind) is list and get_args(kind)[0] in SIMPLE_KINDS:
        return {"type": "array", "items": _schema(get_args(kind)[0])}
    raise WorldError(f"tools can take str, int, float, bool, Literal or a list of them, not {kind}")


def _read(name: str, kind: Any, value: object) -> Any:
    if get_origin(kind) is Literal:
        if value not in get_args(kind):
            raise ValueError(f"{name} must be one of: {', '.join(get_args(kind))}")
        return value
    if get_origin(kind) is list:
        if not isinstance(value, Sequence) or isinstance(value, str):
            raise ValueError(f"{name} must be a list")
        return [_read(name, get_args(kind)[0], item) for item in value]
    if kind in (int, float):
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError(f"{name} must be a number")
        if not abs(value) <= 1e15:
            raise ValueError(f"{name} is out of range")
        if kind is int and value != int(value):
            raise ValueError(f"{name} must be a whole number")
        return kind(value)
    if not isinstance(value, kind):
        raise ValueError(f"{name} must be {'text' if kind is str else 'true or false'}")
    return value
