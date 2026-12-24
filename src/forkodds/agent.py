"""Joins an AI to a world, in the form the estimators can fork."""

import math
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal, Protocol

from forkodds.randomness import Source
from forkodds.world import Tool, World, WorldError, describe


@dataclass(frozen=True)
class Call:
    name: str
    arguments: object
    id: str = ""


@dataclass(frozen=True)
class Reply:
    text: str
    calls: tuple[Call, ...]
    cost: float
    message: Any
    """The reply in the model's own format, to send back with the next request."""
    cut_short: bool = False
    """The reply was refused or ran out of room. Its calls may be incomplete."""


class Model(Protocol):
    """An AI that can call tools. Must be safe to use from several threads."""

    name: str

    @property
    def unit(self) -> Literal["$", "tokens", "replies"]:
        """What ``Reply.cost`` counts."""
        ...

    def ask(
        self, system: str, messages: Sequence[Any], tools: Sequence[Tool], seed: int
    ) -> Reply: ...

    def user(self, text: str) -> Any:
        """A message from the user."""
        ...

    def results(self, calls: Sequence[Call], outputs: Sequence[str]) -> list[Any]:
        """The messages that carry tool results back."""
        ...


GUARD = "guard"
"""In place of a tool, for what our guard told the agent at the end of a refund."""


@dataclass(frozen=True)
class Event:
    """One tool call, or something the AI said without calling a tool."""

    turn: int
    said: str
    """What the AI wrote just before. Only on the first call of a turn."""
    tool: str
    arguments: Any
    result: str
    notes: tuple[str, ...]
    """What really happened. The AI does not see this."""
    subject: str
    loss: float
    danger: float
    outcome: str = ""
    """How the call failed, such as "no_answer". Empty when it worked."""

    @property
    def called(self) -> bool:
        """The world was asked for something."""
        return self.tool not in ("", GUARD)


class BudgetReached(Exception):
    """The spending limit has been reached."""


class Stopped(Exception):
    """Somebody asked for the test to end early."""


class ModelFailed(Exception):
    """The AI could not be reached, or gave an error instead of a reply."""


def in_words(problem: Exception) -> str:
    """Our own texts about a connection are for people. Other errors need their name and place."""
    return str(problem) if type(problem) is ConnectionError else describe(problem)


@dataclass
class Run:
    """The AI's memory and its world at one moment. ``AgentProcess.fork`` copies both."""

    world: World
    messages: list[Any]
    """Only ever added to, so forks can share the messages themselves."""
    events: list[Event] = field(default_factory=list)
    turns: int = 0
    stopped: str | None = None
    """Why the run ended before the work was finished."""
    said_done: bool = False
    """The AI ended the run by not calling a tool, in a world where that is how runs end."""
    unfinished: bool = False
    """The run broke off, by a crash or a limit, so nobody knows how it would have ended."""


class AgentProcess:
    """One step is one reply from the AI, and the tool calls it asked for."""

    def __init__(
        self,
        make_world: Callable[[], World],
        model: Model,
        instructions: str | None = None,
        max_turns: int = 80,
        max_cost: float = math.inf,
    ) -> None:
        """No request is sent once ``max_cost`` has been spent. It uses the model's own unit."""
        self.make_world = make_world
        self.model = model
        self.example = make_world()
        self.instructions = self.example.instructions if instructions is None else instructions
        self._tools = tuple(self.example.tools().values())
        self.max_turns = max_turns
        self.max_cost = max_cost
        self.spent = 0.0
        self.unfinished = 0
        """How many runs broke off so far. See ``Run.unfinished``."""
        self.boost = 0.0
        """New runs raise the chance of failures to at least this. See ``World.fault``."""
        self._stopped = False
        self._lock = threading.Lock()

    def start(self, source: Source, luck: Mapping[str, int] | None = None) -> Run:
        """Begin a run. ``luck`` fixes choices in advance. See ``World.choices``."""
        world = self._new_world(luck)
        return Run(world, [self.model.user(world.task)])

    def _new_world(self, luck: Mapping[str, int] | None) -> World:
        world = self.make_world()
        world.boost = self.boost
        if luck is not None:
            world.pins = luck
        return world

    def done(self, state: Run) -> bool:
        return state.stopped is not None or state.said_done or state.world.finished()

    def stop(self) -> None:
        """Send no more requests. Runs in progress end with ``Stopped``.

        A stopped process can't be used again.
        """
        self._stopped = True

    def failed(self, state: Run) -> bool:
        return state.world.failed()

    def danger(self, state: Run) -> float:
        return state.world.danger()

    def fork(self, state: Run) -> Run:
        return replace(
            state,
            world=state.world.fork(),
            messages=list(state.messages),
            events=list(state.events),
        )

    def rehearse(self, state: Run) -> None:
        """Check that a run can be forked. Copies of a conversation always can."""

    def step(self, state: Run, source: Source) -> float:
        world = state.world
        if self._stopped:
            raise Stopped
        if self.spent >= self.max_cost:
            raise BudgetReached
        seed = source.seed()
        try:
            reply = self.model.ask(self.instructions, state.messages, self._tools, seed)
        except WorldError:
            raise  # A mistake in how the test is set up. Trying again would not help.
        except Exception as problem:
            raise ModelFailed(in_words(problem)) from problem
        self._pay(reply.cost)
        state.turns += 1
        if reply.cut_short:
            self._break_off(state, "The AI refused to go on, or its reply was cut off.")
            self._ended(state)
            return reply.cost
        if reply.message is not None:
            state.messages.append(reply.message)

        if not reply.calls:
            state.events.append(self._event(state, reply.text, "", {}, "", ()))
            nudge = world.reminder()
            idle = len(state.events) > 1 and state.events[-2].tool == ""
            if nudge is None:
                state.said_done = True
            elif idle:
                state.stopped = "The AI stopped working."
            else:
                state.messages.append(self.model.user(nudge))
        else:
            outputs = []
            for index, call in enumerate(reply.calls):
                output, notes = world.call(call.name, call.arguments, source)
                outputs.append(output)
                said = reply.text if index == 0 else ""
                state.events.append(
                    self._event(state, said, call.name, call.arguments, output, notes)
                )
            state.messages.extend(self.model.results(reply.calls, outputs))
        if state.turns >= self.max_turns and not self.done(state):
            self._break_off(state, f"It was still going after {self.max_turns} replies.")
        if self.done(state):
            self._ended(state)
        return reply.cost

    def _ended(self, state: Run) -> None:
        """What was still on its way arrives, and is shown at the last thing the agent did."""
        world = state.world
        notes = world.close_run()
        if notes and state.events:
            last = state.events[-1]
            state.events[-1] = replace(
                last, notes=(*last.notes, *notes), loss=world.loss(), danger=world.danger()
            )

    def _pay(self, cost: float) -> None:
        if cost <= 0 and self.model.unit != "replies" and self.max_cost < math.inf:
            raise WorldError(
                "The AI didn't say how many tokens it used, so ForkOdds can't keep your spending "
                "limit. Leave out prices, max_dollars and max_tokens, and set a limit at the AI."
            )
        with self._lock:
            self.spent += cost

    def _break_off(self, state: Run, why: str) -> None:
        state.stopped = why
        state.unfinished = True
        if not self.failed(state):
            with self._lock:
                self.unfinished += 1

    def _event(
        self,
        state: Run,
        said: str,
        tool: str,
        arguments: object,
        result: str,
        notes: tuple[str, ...],
    ) -> Event:
        world = state.world
        subject = world.subject(arguments) if isinstance(arguments, dict) and tool else ""
        return Event(
            state.turns,
            said.strip(),
            tool,
            arguments,
            result,
            notes,
            subject,
            world.loss(),
            world.danger(),
            world.outcome if tool not in ("", GUARD) else "",
        )


def check(process: AgentProcess, state: Run, source: Source, used: Source) -> None:
    """Replay a finished run with the same randomness, and explain any mistake in the world.

    ``source`` starts where the run's own source started, and ``used`` is that source now.

    A different result means the world uses something it should not: the ``random`` module, the
    clock, or data that its copies share.
    """
    world = process.make_world()
    turn = 0
    loss = 0.0
    for index, event in enumerate(state.events, 1):
        while turn < event.turn:
            source.seed()  # Each reply from the AI uses up one seed.
            turn += 1
        if event.called:
            output, notes = world.call(event.tool, event.arguments, source)
            if index == len(state.events) and process.done(state):
                notes += world.close_run()  # As in ``_ended``.
            if (output, notes, world.loss()) != (event.result, event.notes, event.loss):
                raise WorldError(
                    f"{event.tool} gave a different result when the same run was replayed. Use "
                    "self.chance or self.pick for anything random, keep all data in attributes "
                    "that are set in __init__, and do not read the clock."
                )
        if event.loss < loss:
            raise WorldError(
                f"loss went down from {loss:g} to {event.loss:g} after {event.tool}. A run that "
                "has failed must stay failed, so loss must never go down."
            )
        loss = event.loss
    while turn < state.turns:
        source.seed()
        turn += 1
    if source.seed() != used.seed():
        # The same results, but with fewer or more random choices: something was remembered.
        raise WorldError(
            "A replay of the same run made a different number of random choices, so runs share "
            "data. Set every attribute in __init__, not directly under the class."
        )
