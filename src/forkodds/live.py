"""Tests an agent that runs by itself, without changing it.

The agent is a separate program, so its memory can't be copied. ForkOdds records everything the
agent is told: each reply from its AI and each result from its tools. To fork a run, it starts the
agent again, gives it the same answers up to the moment of the fork, and new ones after that.

This works if the same answers always make the agent ask the same questions. That is checked at
every step of every replay, and the test stops with an explanation if it isn't true.
"""

import itertools
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

import httpx

from forkodds.agent import (
    GUARD,
    AgentProcess,
    BudgetReached,
    ModelFailed,
    Run,
    Stopped,
    in_words,
)
from forkodds.gateway import (
    AiRequest,
    Api,
    Arrival,
    End,
    Gateway,
    GuardSaid,
    Session,
    ToolAnswer,
    ToolRequest,
)
from forkodds.guard.rehearsal import Rehearsal
from forkodds.guard.rules import Rules
from forkodds.models.pace import Pace, TryAgain, check, no_access
from forkodds.models.prices import Prices
from forkodds.randomness import Source
from forkodds.watch import Arrived, Asked, Watch, calls_in, runs_tools_itself
from forkodds.words import GUIDES, sentence
from forkodds.world import CannotFork, World, WorldError, describe

CLAUDE_KEY = "FORKODDS_CLAUDE_KEY"
SERVER_KEY = "FORKODDS_SERVER_KEY"
STAND_IN = "forkodds"
"""Given to an agent that has no key of its own, and swapped for the real one on the way out."""


MOST_STEPS = 300
"""How often an agent may use its tools between two questions to its AI. More is an endless loop."""
RETRY_AFTER = (1.0, 5.0, 30.0)
"""Seconds to wait before an agent that broke down during a replay is started again."""
OWN_SECRETS = (
    CLAUDE_KEY,
    SERVER_KEY,
    "FORKODDS_TEAM_TOKEN",
    "FORKODDS_WEBHOOK_SECRET",
)
"""Never handed to the agent."""
QUIET = {
    "OPENAI_AGENTS_DISABLE_TRACING": "1",
    "LANGSMITH_TRACING": "false",
    "LANGSMITH_TRACING_V2": "false",
    "LANGCHAIN_TRACING": "false",
    "LANGCHAIN_TRACING_V2": "false",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "PYDANTIC_AI_NO_VERSION_CHECK": "1",
}
"""Agent tools can report every run to their maker. Hundreds of pretend runs don't belong there."""
NOT_THE_PROMPT = {"metadata", "prompt_cache_key", "user", "safety_identifier"}
"""Parts of an AI request that label it. The AI never sees them, and some hold a random id."""


# Starting the agent.


@dataclass(frozen=True)
class Connection:
    """What an agent needs to know about one run."""

    task: str
    url: str

    @property
    def openai_url(self) -> str:
        return f"{self.url}/v1"

    @property
    def anthropic_url(self) -> str:
        return self.url

    @property
    def tools_url(self) -> str:
        return f"{self.url}/tools"

    @property
    def api_url(self) -> str:
        return f"{self.url}/api"

    @property
    def mcp_url(self) -> str:
        return f"{self.url}/mcp"

    def as_dict(self) -> dict[str, str]:
        names = ("task", "openai_url", "anthropic_url", "tools_url", "api_url", "mcp_url")
        return {name: getattr(self, name) for name in names}


class Launcher(Protocol):
    """Starts one copy of the agent. It must call ``session.end`` when the agent is finished."""

    name: str

    def launch(self, connection: Connection, session: Session) -> None: ...


class CommandAgent:
    """An agent that is started with a command, once for each run."""

    def __init__(self, command: Sequence[str], folder: Path, settings: Mapping[str, str]) -> None:
        self.name = Path(command[1] if len(command) > 1 else command[0]).name
        self._command = list(command)
        self._folder = folder
        self._settings = dict(settings)

    def launch(self, connection: Connection, session: Session) -> None:
        environment = {k: v for k, v in os.environ.items() if k not in OWN_SECRETS}
        environment.setdefault("OPENAI_API_KEY", STAND_IN)
        environment.setdefault("ANTHROPIC_API_KEY", STAND_IN)
        environment |= QUIET | {
            # LangChain and LiteLLM know other names, and prefer them. If one was left as it is,
            # requests would go past ForkOdds.
            "OPENAI_BASE_URL": connection.openai_url,
            "OPENAI_API_BASE": connection.openai_url,
            "ANTHROPIC_BASE_URL": connection.anthropic_url,
            "ANTHROPIC_API_URL": connection.anthropic_url,
            "ANTHROPIC_API_BASE": connection.anthropic_url,
            "FORKODDS_TASK": connection.task,
            "FORKODDS_TOOLS_URL": connection.tools_url,
            "FORKODDS_API_URL": connection.api_url,
            "FORKODDS_MCP_URL": connection.mcp_url,
            "PYTHONUTF8": "1",
        }
        for name, value in self._settings.items():
            environment[name] = fill(value, connection)
        command = [fill(part, connection) for part in self._command]
        if command[0] == "python":
            command[0] = find_python(self._folder)
        errors = tempfile.TemporaryFile()  # noqa: SIM115 (closed by the thread below)
        try:
            program = subprocess.Popen(
                command,
                cwd=self._folder,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=errors,
                start_new_session=os.name != "nt",
            )
        except OSError as problem:
            errors.close()
            raise WorldError(f"Your agent could not be started: {problem}") from None
        session.on_close = lambda: stop_program(program)

        def follow() -> None:
            with errors:
                try:
                    program.communicate(connection.task.encode())
                except OSError:
                    program.wait()  # It ended without reading the task.
                errors.seek(0)
                lines = errors.read()[-20_000:].decode(errors="replace").strip().splitlines()
            crashed = f"It ended with code {program.returncode}." if program.returncode else ""
            if crashed and lines:
                crashed = _last_words(lines)
            if crashed.startswith(("ModuleNotFoundError", "ImportError")):
                crashed += (
                    f" (It ran with {command[0]}. If your packages are somewhere else, put the "
                    "full path of that Python into start.)"
                )
            elif NODE_PACKAGE.search(crashed):
                crashed += f" (Run npm install in {self._folder.resolve()}.)"
            session.end(crashed)

        threading.Thread(target=follow, daemon=True).start()


NODE_PACKAGE = re.compile(r"Cannot find (?:package|module) '(?![./\\]|[A-Za-z]:)")
"""A package that isn't installed, and not a file of the agent's own."""
NODE_ERROR = re.compile(r"^(?:Uncaught )?\w*(?:Error|Exception)\b.*:")


def _last_words(lines: Sequence[str]) -> str:
    """The line that says why a program crashed. Python puts it last, and Node.js does not."""
    if lines[-1].startswith("Node.js v"):
        return next((line for line in reversed(lines) if NODE_ERROR.match(line)), lines[-1])
    return lines[-1]


def find_python(folder: Path | None = None) -> str:
    """The Python that has the agent's packages.

    That is the one of the active environment. Without one, it is the one in the project's own
    .venv, because an assistant or an editor starts us without activating it. Or else it is the
    one that runs ForkOdds.
    """
    if chosen := os.environ.get("FORKODDS_PYTHON"):
        return chosen
    if os.environ.get("VIRTUAL_ENV") or os.environ.get("CONDA_PREFIX"):
        return shutil.which("python") or sys.executable
    inside = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    folder = folder.resolve() if folder else None
    for place in (folder, *folder.parents) if folder else ():
        if place == Path.home():
            break
        for name in (".venv", "venv"):
            if (place / name / inside).is_file():
                return str(place / name / inside)
        if (place / ".git").exists():
            break
    return sys.executable


def stop_program(program: "subprocess.Popen[bytes]") -> None:
    """Stop the agent and anything it started."""
    if program.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(program.pid)], capture_output=True)
    else:
        os.killpg(program.pid, signal.SIGKILL)


class WebhookAgent:
    """An agent that is already running, and starts one run for each request it gets."""

    def __init__(self, url: str, secret: str | None = None) -> None:
        self.name = url
        headers = {"Authorization": f"Bearer {secret}"} if secret else {}
        self._http = httpx.Client(headers=headers, timeout=None)

    def launch(self, connection: Connection, session: Session) -> None:
        def call() -> None:
            try:
                response = self._http.post(self.name, json=connection.as_dict())
            except httpx.TransportError as problem:
                session.end(sentence(f"No answer from {self.name}: {problem}"))
                return
            failed = response.status_code >= 400
            session.end(f"It answered with status {response.status_code}." if failed else "")

        threading.Thread(target=call, daemon=True).start()


class FunctionAgent:
    """An agent that is a Python function. It is called once for each run, in its own thread."""

    def __init__(self, name: str, function: Callable[[Connection], object]) -> None:
        self.name = name
        self._function = function

    def launch(self, connection: Connection, session: Session) -> None:
        def call() -> None:
            try:
                self._function(connection)
            except Exception as problem:
                session.end(describe(problem))
            else:
                session.end()

        threading.Thread(target=call, daemon=True).start()


def fill(text: str, connection: Connection) -> str:
    """Put the addresses of a run into a setting that names them, such as {api_url}."""
    parts = urlsplit(connection.url)
    values = connection.as_dict() | {
        "api_host": parts.hostname or "",
        "api_port": str(parts.port or 80),
        "api_token": parts.path.rpartition("/")[2],
    }
    for name, value in values.items():
        text = text.replace("{" + name + "}", value)
    return text


# Sending AI requests on.


class Upstream(Protocol):
    """Where the agent's AI requests really go."""

    @property
    def unit(self) -> Literal["$", "tokens", "replies"]: ...

    def send(self, request: AiRequest, seed: int) -> tuple[dict[str, Any], float]:
        """Return the reply and what it cost."""
        ...


class HttpUpstream:
    """Sends each request on to the real AI, unchanged except for how the reply is sent."""

    def __init__(
        self,
        openai_url: str = "https://api.openai.com/v1",
        anthropic_url: str = "https://api.anthropic.com",
        prices: Prices | None = None,
        pace: Pace | None = None,
    ) -> None:
        self._urls: dict[Api, str] = {
            "openai": f"{openai_url.rstrip('/')}/chat/completions",
            "responses": f"{openai_url.rstrip('/')}/responses",
            "anthropic": f"{anthropic_url.rstrip('/')}/v1/messages",
        }
        self._prices = prices
        self._pace = pace or Pace()
        self._http = httpx.Client(timeout=600)

    @property
    def unit(self) -> Literal["$", "tokens", "replies"]:
        return "$" if self._prices else "tokens"

    def send(self, request: AiRequest, seed: int) -> tuple[dict[str, Any], float]:
        body = {k: v for k, v in request.body.items() if k not in ("stream", "stream_options")}
        url = self._urls[request.api] + (f"?{request.query}" if request.query else "")
        key = CLAUDE_KEY if request.api == "anthropic" else SERVER_KEY
        reply = self._post(url, body, _headers(request), key)
        usage = reply.get("usage") or {}
        if self._prices:
            return reply, self._prices.of(usage)
        return reply, float(sum(v for k, v in usage.items() if k in TOKEN_COUNTS and v))

    def _post(self, url: str, body: Mapping[str, Any], headers: Mapping[str, str], key: str) -> Any:
        def attempt() -> Any:
            try:
                response = self._http.post(url, json=body, headers=headers)
            except httpx.TransportError:
                raise TryAgain(ConnectionError(f"no answer from {url}")) from None
            if response.is_success:
                return response.json()
            refused = ConnectionError(
                no_access(response.status_code, key, headers)
                or f"the AI refused the request ({response.status_code}): {response.text[:300]}"
            )
            check(response, refused)
            raise refused

        return self._pace.send(attempt)


TOKEN_COUNTS = {
    "prompt_tokens",
    "completion_tokens",
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
}


def _headers(request: AiRequest) -> dict[str, str]:
    """Use the key that ForkOdds was given, or else whatever the agent sent."""
    kept = {k: v for k, v in request.headers.items() if k.startswith("anthropic-")}
    if request.api == "anthropic":
        kept.setdefault("anthropic-version", "2023-06-01")
        if key := os.environ.get(CLAUDE_KEY):
            return kept | {"x-api-key": key}
    elif key := os.environ.get(SERVER_KEY):
        return kept | {"authorization": f"Bearer {key}"}
    own = {k: v for k, v in request.headers.items() if k in ("x-api-key", "authorization")}
    return kept | {k: v for k, v in own.items() if v.removeprefix("Bearer ") != STAND_IN}


# Running and forking.


@dataclass(frozen=True)
class AiTurn:
    asked: str
    reply: dict[str, Any]


@dataclass(frozen=True)
class ToolTurn:
    name: str
    arguments: Any
    answer: ToolAnswer


@dataclass
class LiveRun(Run):
    tape: tuple[AiTurn | ToolTurn, ...] = ()
    """Everything the agent has been told, in order."""
    pending: AiRequest | None = None
    """The AI request that is waiting for its reply. Runs are always forked at this point."""
    session: Session | None = None
    waiting: Arrival | None = None
    renamed: Mapping[str, Any] = field(default_factory=dict)
    """Each id that this copy of the agent used, with what it was in the recording."""


@dataclass(frozen=True)
class _Tested:
    """What reports say about an agent whose AI is its own business."""

    name: str
    unit: Literal["$", "tokens", "replies"]


class LiveProcess(AgentProcess):
    """One step is one reply from the AI, and what the agent does until it asks for the next."""

    def __init__(
        self,
        make_world: Callable[[], World],
        launcher: Launcher,
        upstream: Upstream,
        gateway: Gateway,
        name: str = "",
        max_turns: int = 80,
        max_cost: float = math.inf,
        patience: float = 120,
        own_tools: Sequence[str] = (),
        own_answers: Sequence[str] = (),
        guard: Rules | None = None,
    ) -> None:
        """An agent that does nothing for ``patience`` seconds counts as stuck.

        ``own_tools`` are tools that the agent answers itself, so their calls never arrive here.
        ``own_answers`` are parts of what it says when it refuses a call itself.
        ``guard`` puts our guard with these rules in front of the pretend payment company.
        """
        tested = _Tested(name or launcher.name, upstream.unit)
        super().__init__(make_world, tested, max_turns=max_turns, max_cost=max_cost)  # type: ignore[arg-type]
        self._launcher = launcher
        self._upstream = upstream
        self._gateway = gateway
        self._patience = patience
        self._guard = guard
        world = self.example
        self.watch = Watch(world.tools(), world.acts(), own_tools, own_answers)
        self._worked = False
        """At least one run has reached its AI, so a silent agent is no longer a setup mistake."""

    def start(self, source: Source, luck: Mapping[str, int] | None = None) -> LiveRun:
        state = LiveRun(self._new_world(luck), [])
        state.session = self._launch(state)
        try:
            self._follow(state, source, "", ())
        except BaseException:
            self.release(state)
            raise
        if state.pending is None and not self._worked:
            why = state.stopped or "It finished at once."
            self.release(state)
            raise WorldError(f"Your agent never asked its AI for anything. {self._silent(why)}")
        self._worked = True
        return state

    def _silent(self, why: str) -> str:
        """What to do about an agent whose AI requests never came."""
        if "ModuleNotFoundError" in why or NODE_PACKAGE.search(why):
            return f"{why} Install what is missing, and test again."
        places = "OPENAI_BASE_URL or ANTHROPIC_BASE_URL"
        if isinstance(self._launcher, WebhookAgent):
            places = "openai_url or anthropic_url in the request"
            if "No answer" in why:
                return f"{why} Is your agent running, and is that its address?"
            if "with status" not in why:
                why = (
                    "It answered the webhook before that. ForkOdds takes the answer as the end of "
                    "the run, so your agent should only answer when its work is done."
                )
        return (
            f"{why} Check that it reads its AI address from {places}. If it did its work anyway, "
            "its AI and tools were somewhere else, and IT MAY HAVE CHANGED "
            "YOUR REAL SYSTEM."
        )

    def done(self, state: Run) -> bool:
        """A whole agent ends when it ends, even if the world thinks that the work is done."""
        return state.stopped is not None or state.said_done

    def fork(self, state: Run) -> LiveRun:
        assert isinstance(state, LiveRun)
        return replace(
            state, world=state.world.fork(), events=list(state.events), session=None, waiting=None
        )

    def release(self, state: Run) -> None:
        """Stop this copy of the agent. The recording is kept, so the run can still be forked."""
        assert isinstance(state, LiveRun)
        if state.session:
            state.session.close()
            self._gateway.forget(state.session)
            state.session = state.waiting = None

    def rehearse(self, state: Run) -> None:
        """Play a finished run again up to its last AI request, which costs nothing.

        Otherwise the test would only find out that it can't fork once it needs to.
        """
        assert isinstance(state, LiveRun)
        last = max((i for i, turn in enumerate(state.tape) if isinstance(turn, AiTurn)), default=-1)
        if last < 0:
            return
        turn = state.tape[last]
        assert isinstance(turn, AiTurn)
        copy = replace(self.fork(state), tape=state.tape[:last])
        copy.session = self._launch(copy)
        try:
            self._replay(copy, copy.session, turn.asked)
        finally:
            self.release(copy)

    def step(self, state: Run, source: Source) -> float:
        assert isinstance(state, LiveRun)
        if self._stopped:
            raise Stopped
        if self.spent >= self.max_cost:
            raise BudgetReached
        if state.session is None:
            assert state.pending
            self._bring_back(state, state.pending.content)
        assert state.pending
        assert state.waiting
        if runs_tools_itself(state.pending):
            raise WorldError(
                "Your agent lets its AI's provider call an MCP server directly. Those calls would "
                "go to your real system and never come to ForkOdds, so the test was stopped "
                "before the first one. For the test, let your agent call its tools itself."
            )
        if state.pending.body.get("conversation"):
            raise WorldError(
                "Your agent keeps its conversation at OpenAI (conversation_id). All runs of the "
                "test would write into the same one and mix up. For the test, let your agent send "
                "the messages itself, which is what happens without conversation_id."
            )
        seed = source.seed()
        try:
            reply, cost = self._upstream.send(state.pending, seed)
        except Exception as problem:
            raise ModelFailed(in_words(problem)) from problem
        self._pay(cost)
        state.turns += 1
        state.tape += (AiTurn(state.pending.content, reply),)
        waiting, state.pending, state.waiting = state.waiting, None, None
        waiting.answer(reply)
        self._follow(state, source, _text_of(reply), calls_in(reply))
        if state.turns >= self.max_turns and not self.done(state):
            self._break_off(state, f"It was still going after {self.max_turns} replies.")
            self._ended(state)
        return cost

    def _launch(self, state: LiveRun) -> Session:
        session = self._gateway.open(state.world.tools())
        if self._guard:
            session.guard = Rehearsal(self._guard, session)
        try:
            self._launcher.launch(Connection(state.world.task, self._gateway.url(session)), session)
        except BaseException:
            self._gateway.forget(session)
            raise
        return session

    def _next(self, session: Session) -> Arrival | None:
        """Wait for the agent, but not after somebody has stopped the test."""
        deadline = time.monotonic() + self._patience
        while time.monotonic() < deadline:
            if self._stopped:
                raise Stopped
            arrival = session.next(min(1.0, self._patience))
            if arrival:
                return arrival
        return None

    def _follow(self, state: LiveRun, source: Source, said: str, asked: Sequence[Asked]) -> None:
        """Answer tool calls until the agent asks its AI again, or ends.

        ``asked`` are the tool calls that the AI has just made.
        """
        assert state.session
        world = state.world
        arrived: list[Arrived] = []
        gone, steps = False, 0
        earlier = {turn.answer.output for turn in state.tape if isinstance(turn, ToolTurn)}
        while True:
            arrival = self._next(state.session)
            if arrival is None:
                self._break_off(state, f"The agent did nothing for {self._patience:g} seconds.")
                self.watch.turn(asked, arrived, None, earlier, state.stopped or "")
                break
            request = arrival.request
            steps += 1
            if steps > MOST_STEPS and not isinstance(request, AiRequest | End):
                self._break_off(
                    state, f"It used its tools {MOST_STEPS} times without asking its AI again."
                )
                self.watch.turn(asked, arrived, None, earlier, state.stopped or "")
                break
            if isinstance(request, AiRequest):
                self.watch.turn(asked, arrived, request, earlier)
                state.pending, state.waiting = request, arrival
                break
            if isinstance(request, End):
                if request.problem:
                    self._break_off(state, sentence(f"The agent crashed: {request.problem[:300]}"))
                else:
                    state.said_done = True
                self.watch.turn(asked, arrived, None, earlier, state.stopped or "")
                gone = True
                break
            if isinstance(request, GuardSaid):
                state.events.append(self._event(state, said, GUARD, {}, request.text, ()))
                said = ""
                arrived.append(Arrived(request.name, False, request.text))
                arrival.answer(True)
                continue
            random_id = world.reference_of(request.name)
            arguments = _with_old_id(random_id, request.arguments, state.renamed)
            output, notes = world.call(request.name, arguments, source)
            state.events.append(self._event(state, said, request.name, arguments, output, notes))
            said = ""
            answer = ToolAnswer(output, world.outcome)
            if not self._guard or request.name not in world.acts():
                # With a guard, what it says at the end counts, and not each of its own tries.
                failed = world.outcome in ("no_answer", "error")
                arrived.append(Arrived(request.name, failed, output))
            state.tape += (ToolTurn(request.name, arguments, answer),)
            arrival.answer(answer)
        if said:
            state.events.append(self._event(state, said, "", {}, "", ()))
        if self.done(state):
            self._ended(state)
        if gone:
            self.watch.ended(bool(world.problems()))

    def _bring_back(self, state: LiveRun, asked: str) -> None:
        """Start the agent again and replay the run. A copy that breaks down gets a new chance.

        That happens when a computer is busy, and one bad moment shouldn't end a long test.
        """
        for pause in (*RETRY_AFTER, None):
            state.session = self._launch(state)
            try:
                self._replay(state, state.session, asked)
                return
            except _BrokeDown:
                self.release(state)
                if pause is None:
                    raise
                time.sleep(pause)

    def _replay(self, state: LiveRun, session: Session, asked: str) -> None:
        """Bring a new copy of the agent to where this run was, by giving it the same answers."""
        left = list(state.tape)
        state.renamed = {}
        while True:
            arrival = self._next(session)
            request = arrival.request if arrival else None
            if arrival is None or request is None:
                raise _BrokeDown(f"A copy of it did nothing for {self._patience:g} seconds.")
            if isinstance(request, End):
                raise _BrokeDown(f"A copy of it ended early. {sentence(request.problem)}".strip())
            if isinstance(request, GuardSaid):
                arrival.answer(True)
                continue
            if isinstance(request, ToolRequest):
                # Tools that were called at the same time may arrive in any order.
                random_id = state.world.reference_of(request.name)
                given = _with_old_id(random_id, request.arguments, state.renamed)
                match = _find(request.name, random_id, given, _until_ai(left), state.renamed)
                if match is None:
                    text = json.dumps(request.arguments, ensure_ascii=False)
                    raise _changed(f"This time it also called {request.name} with {text[:300]}.")
                turn = left.pop(match)
                assert isinstance(turn, ToolTurn)
                new, old = _id(random_id, request.arguments), _id(random_id, turn.arguments)
                if new is not None:
                    state.renamed = {**state.renamed, _exact(new): old}
                arrival.answer(turn.answer)
                continue
            skipped = _until_ai(left)
            if skipped:
                raise _changed(f"This time it did not call {skipped[0].name}.")
            if not left:
                _compare(asked, request.content)
                state.waiting = arrival
                return
            turn = left.pop(0)
            assert isinstance(turn, AiTurn)
            _compare(turn.asked, request.content)
            arrival.answer(turn.reply)


def _id(key: str, arguments: Any) -> Any:
    return arguments.get(key) if key and isinstance(arguments, Mapping) else None


def _exact(value: Any) -> str:
    """Tells 111 from "111", which a tool may do too."""
    return json.dumps(value, sort_keys=True)


def _with_old_id(key: str, arguments: Any, renamed: Mapping[str, Any]) -> Any:
    """The arguments, with a random id replaced by what it was in the recording."""
    value = _id(key, arguments)
    if value is None or _exact(value) not in renamed:
        return arguments
    return {**arguments, key: renamed[_exact(value)]}


def _find(
    name: str, key: str, given: Any, turns: Sequence[ToolTurn], renamed: Mapping[str, Any]
) -> int | None:
    """Which recorded call this is: one with the same id, or else one whose id is new in both."""
    wanted = _exact(given)
    for index, turn in enumerate(turns):
        if turn.name == name and _exact(turn.arguments) == wanted:
            return index
    value = _id(key, given)
    if value is None or _exact(value) in renamed:
        return None
    used = {_exact(old) for old in renamed.values()}
    if _exact(value) in used:
        return None
    for index, turn in enumerate(turns):
        old = _id(key, turn.arguments)
        new_in_both = turn.name == name and old is not None and _exact(old) not in used
        if new_in_both and _exact({**turn.arguments, key: value}) == wanted:
            return index
    return None


def _until_ai(turns: Sequence[AiTurn | ToolTurn]) -> list[ToolTurn]:
    """The tool calls before the next AI reply."""
    found: list[ToolTurn] = []
    for turn in turns:
        if isinstance(turn, AiTurn):
            break
        found.append(turn)
    return found


class _BrokeDown(CannotFork):
    def __init__(self, why: str) -> None:
        super().__init__(f"Your agent could not be brought back to an earlier moment. {why}")


def _changed(why: str) -> WorldError:
    return CannotFork(
        "Your agent behaved differently when it was given the same answers again, so its runs "
        f"can't be forked. {why} Common causes are random ids, and AI requests "
        f"sent at the same time. Use --repeats 0 to only count, or see {GUIDES}/AGENTS.md"
    )


_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
_TIME = (
    r"\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?"
    r"(?: ?[AaPp](?:\.[Mm]\.|[Mm]\b))?(?: ?(?:Z\b|[+-]\d{2}:?\d{2}\b))?"
)
_DAY = rf"\d{{4}}-\d{{2}}-\d{{2}}|{_MONTH} \d{{1,2}},? \d{{4}}|\d{{1,2}} {_MONTH},? \d{{4}}"
_WEEKDAY = r"\b(?:Mon|Tues?|Wed(?:nes)?|Thu(?:rs)?|Fri|Sat(?:ur)?|Sun)(?:day)?\b"
_CLOCK = re.compile(rf"(?:{_WEEKDAY},? )?(?:(?:{_DAY})(?:(?:T|,? (?:at )?){_TIME})?|\b{_TIME})")
_SECONDS = re.compile(r"\b1\d{9}(?:\d{3})?(?:\.\d+)?\b")


def _without_clock(text: str) -> str:
    """The text with every date and time blanked out.

    Many agents tell their AI what time it is. In a replay all answers are the same as before, so a
    time can only differ because the agent looked at the clock again, and that is harmless.
    """

    def seconds(found: re.Match[str]) -> str:
        value = float(found[0])
        value = value / 1000 if value > 1e11 else value
        return "<time>" if abs(value - time.time()) < 7 * 86_400 else found[0]

    return _SECONDS.sub(seconds, _CLOCK.sub("<time>", text))


def _result_id(part: Any) -> str | None:
    """Which tool call this part of a conversation answers, in any of the three APIs."""
    if not isinstance(part, dict):
        return None
    if part.get("type") == "tool_result":
        return str(part.get("tool_use_id"))
    if part.get("role") == "tool":
        return str(part.get("tool_call_id"))
    return str(part.get("call_id")) if part.get("type") == "function_call_output" else None


def _in_order(value: Any) -> Any:
    """The same request, with the results of tools that ran at the same time in a fixed order.

    Many agents list them in the order they finished, which is luck. Each result still says which
    call it belongs to. Marks for the AI's cache move along with the last one, so they go too.
    """
    if isinstance(value, dict):
        return {key: _in_order(item) for key, item in value.items() if key != "cache_control"}
    if not isinstance(value, list):
        return value
    parts: list[Any] = []
    for is_result, group in itertools.groupby(value, lambda part: _result_id(part) is not None):
        together = [_in_order(part) for part in group]
        parts += (
            sorted(together, key=lambda part: _result_id(part) or "") if is_result else together
        )
    return parts


def _comparable(request: str) -> str:
    asked = json.loads(request)
    prompt = {name: part for name, part in asked.items() if name not in NOT_THE_PROMPT}
    ordered = json.dumps(_in_order(prompt), sort_keys=True, ensure_ascii=False)
    return _without_clock(ordered)


def _compare(before: str, now: str) -> None:
    if before == now:
        return
    before, now = _comparable(before), _comparable(now)
    if before == now:
        return
    at = next(
        (i for i, (a, b) in enumerate(zip(before, now, strict=False)) if a != b),
        min(len(before), len(now)),
    )
    start = max(0, at - 60)
    raise _changed(
        f"Its AI request changed. Before: …{before[start : at + 60]}… "
        f"This time: …{now[start : at + 60]}…"
    )


def _text_of(reply: Mapping[str, Any]) -> str:
    """What the AI wrote, apart from tool calls."""
    if "choices" in reply:
        content = (reply["choices"] or [{}])[0].get("message", {}).get("content")
    elif "output" in reply:
        content = [part for item in reply["output"] for part in item.get("content") or ()]
    else:
        content = reply.get("content")
    if isinstance(content, str):
        return content.strip()
    texts = (p.get("text", "") for p in content or () if p.get("type") in ("text", "output_text"))
    return "".join(texts).strip()
