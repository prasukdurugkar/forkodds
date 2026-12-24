"""Serves the page, and lets it test a real AI.

The page cannot hold an API key, so this small server does. It listens on this computer only,
keeps the spending limit, and saves every report.

The page can also test the user's own agent. That starts a program on this computer, so it needs the
secret from the address that ``forkodds serve`` prints. Other websites and other people who use this
computer don't have it.
"""

import itertools
import json
import math
import os
import queue
import secrets
import threading
import time
from collections.abc import Callable, Generator, Mapping
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from forkodds.agent import AgentProcess, BudgetReached, Model, ModelFailed, Stopped
from forkodds.failures import SavedFailure, check_again
from forkodds.live import CLAUDE_KEY, SERVER_KEY
from forkodds.models import PRETEND, CannotConnect
from forkodds.models.claude import PRICES
from forkodds.models.scripted import ScriptedModel
from forkodds.myagent import Found, look, make_example, save_settings
from forkodds.project import (
    DEFAULT_DOLLARS,
    SETTINGS,
    STRESS,
    Project,
    TestSettings,
    open_agent,
    read_project,
    under_stress,
)
from forkodds.report import headline, summary, write
from forkodds.study import Plan, Progress, Report, study
from forkodds.words import money
from forkodds.world import World, WorldError
from forkodds.worlds import PAYMENTS, READY_MADE

AGENT_TEST = "/api/agent/test"
AI_KEYS = (CLAUDE_KEY, SERVER_KEY, "ANTHROPIC_API_KEY", "OPENAI_API_KEY")
"""ForkOdds adds its own keys to what the agent sends. The others reach the agent directly."""
PAGE = Path(__file__).parent / "page"
SIZES = {
    "quick": Plan(runs=20, copies=15, repeats=5),
    "normal": Plan(runs=100, copies=40, repeats=8),
    "deep": Plan(runs=200, copies=100, repeats=10),
}
"""Named, so that a page can't ask for an endless test."""
AGENT_SIZES = {
    "quick": Plan(runs=20, copies=10, repeats=5),
    "normal": Plan(runs=50, copies=30, repeats=5),
    "deep": Plan(runs=100, copies=60, repeats=8),
}
"""Smaller, because each run starts the whole agent."""
AGAIN = 5
"""How often each mistake of the last test is played again."""
MOST_TOKENS = 1_000_000
"""For an AI whose price isn't known."""
MAX_INSTRUCTIONS = 4_000
MAX_REQUEST = 50_000
"""In bytes."""
THIS_COMPUTER = {"127.0.0.1", "localhost"}

Message = dict[str, Any]
Listener = Callable[[Progress], None]


@dataclass(frozen=True)
class AgentTest:
    folder: str
    start: str
    company: str
    size: str
    hard: bool


class Tester:
    """Runs one test at a time, so that two tabs cannot spend the budget together."""

    def __init__(
        self,
        model: Model,
        max_cost: float,
        workers: int,
        folder: Path,
        worlds: Mapping[str, type[World]],
    ) -> None:
        self._model = model
        self.worlds = worlds
        self._max_cost = max_cost
        self._workers = workers
        self.folder = folder
        self._spent = 0.0
        in_dollars = model.unit == "$"
        self._agent_limit = max_cost if in_dollars else DEFAULT_DOLLARS
        self._agent_spent = 0.0
        self._before: dict[tuple[str, str, bool], tuple[str, list[SavedFailure]]] = {}
        """The last test of each agent, and the disasters in it."""
        self.secret = secrets.token_urlsafe(16)
        """Needed for everything that starts a program."""
        self._busy = threading.Lock()
        self._process: AgentProcess | None = None
        """The test that is running now."""

    def close(self) -> None:
        """Stop a running test, so that nothing more is spent."""
        if self._process:
            self._process.stop()

    def status(self) -> Message:
        unit = self._model.unit
        limited = math.isfinite(self._max_cost)
        budget = {"spent": money(self._spent, unit), "limit": money(self._max_cost, unit)}
        return {
            "ai": self._model.name,
            "budget": budget if limited else None,
            "reads_instructions": not isinstance(self._model, ScriptedModel),
            "worlds": [
                {
                    "id": name,
                    "title": world.title,
                    "disaster": world.disaster,
                    "about": (world.__doc__ or "").strip().splitlines()[0],
                    "instructions": world.instructions,
                }
                for name, world in self.worlds.items()
            ],
            "sizes": {name: plan.runs for name, plan in SIZES.items()},
        }

    def test(self, world: str, instructions: str, size: str) -> Generator[Message]:
        """Yield progress while the test runs, then the result or the problem."""
        if self._spent >= self._max_cost:
            yield {"problem": "The spending limit is used up. Restart ForkOdds with a higher one."}
            return
        if not self._busy.acquire(blocking=False):
            yield {"problem": "Another test is still running. Try again when it's done."}
            return
        try:
            yield from self._run(world, instructions, size)
        finally:
            self._busy.release()

    def _run(self, world: str, instructions: str, size: str) -> Generator[Message]:
        if isinstance(self._model, ScriptedModel):
            instructions = self.worlds[world].instructions  # The report must not claim otherwise.
        process = AgentProcess(
            self.worlds[world], self._model, instructions, max_cost=self._max_cost - self._spent
        )

        def test(listen: Listener) -> Message:
            report = study(process, SIZES[size], secrets.randbits(32), self._workers, listen)
            return self._keep(report, world)

        try:
            yield from self._follow(process, test)
        finally:
            self._spent += process.spent
        yield {"status": self.status()}

    def _keep(self, report: Report, name: str) -> Message:
        """Save the report, and return what the page shows of it."""
        name = f"{name}-{time.strftime('%Y%m%d-%H%M%S')}"
        write(report, self.folder / f"{name}.html")
        report.save(self.folder / f"{name}.json")
        return {
            "headline": headline(report),
            "summary": summary(report),
            "remarks": report.remarks,
            "advice": asdict(report.advice) if report.advice else None,
            "report": f"/reports/{name}.html",
        }

    def test_agent(self, asked: AgentTest) -> Generator[Message]:
        """The same for the user's own agent, which is started as its own program."""
        if not self._busy.acquire(blocking=False):
            yield {"problem": "Another test is still running. Try again when it's done."}
            return
        try:
            yield from self._run_agent(asked)
        except (WorldError, CannotConnect, OSError) as problem:
            yield {"problem": explain(problem)}
        finally:
            self._busy.release()

    def _run_agent(self, asked: AgentTest) -> Generator[Message]:
        found = self.look(asked.folder, asked.start, asked.company)
        if not found.ready:
            yield {"problem": "Your agent isn't ready yet. Look at what is still missing."}
            return
        if not found.has_settings:
            save_settings(found)
        project = read_project(Path(found.folder) / SETTINGS)
        left = self._agent_limit - self._agent_spent
        if left <= 0:
            yield {"problem": self._agent_limit_reached(project)}
            return
        plan = AGENT_SIZES[asked.size]
        project = replace(project, test=_limited(project, left))
        if asked.hard:
            project = replace(project, make_world=under_stress(project.make_world))
        key = (found.folder, asked.size, asked.hard)
        before = self._before.get(key)
        with open_agent(project) as process:

            def test(listen: Listener) -> Message:
                rechecks = []
                if before:
                    # The same bad luck again shows whether a change really helped.
                    known = [f for f in before[1] if not process.example.missing(f.luck)]
                    total = len(known) * AGAIN
                    done = itertools.count(1)
                    rechecks = check_again(
                        process,
                        known,
                        AGAIN,
                        1,
                        project.workers,
                        lambda: listen(Progress("again", next(done), total)),
                    )
                report = study(process, plan, project.test.seed, project.workers, listen)
                report.rechecks = rechecks
                report.runs_a_day = project.test.runs_a_day
                report.stress = asked.hard
                if report.stress:
                    report.remarks.append(STRESS)
                shown = self._keep(report, "my-agent")
                failures = _failures(report) or (before[1] if before else [])
                shown["rechecks"] = [asdict(r) | {"verdict": r.verdict} for r in rechecks]
                shown["before"] = before[0] if before else None
                shown["cost"] = money(report.spent, report.unit)
                self._before[key] = (shown["headline"], failures)
                return shown

            try:
                yield from self._follow(process, test)
            finally:
                if process.model.unit == "$":
                    self._agent_spent += process.spent

    def _agent_limit_reached(self, project: Project) -> str:
        """Say how to go on, and where the limit is. The settings may hold a lower one."""
        file = project.folder / SETTINGS
        limit = money(self._agent_limit, "$")
        said = f"Tests of your own agents on this page have used up the spending limit of {limit}."
        if self._model.unit != "$":
            return (
                f"{said} Restart ForkOdds to begin again. For a higher limit, set max_dollars in "
                f"{file} and test in the terminal, with: forkodds test"
            )
        said += " Restart ForkOdds to begin again, with --max-dollars 3 for a higher one."
        if own := project.test.max_dollars:
            said += (
                f" Each test also stops at {money(own, '$')}, because of max_dollars in {file}. "
                "Raise it there too."
            )
        return said

    def look(self, folder: str, start: str, company: str) -> Found:
        has_key = any(os.environ.get(name) for name in AI_KEYS)
        return look(Path(folder) if folder else Path(), start, company, has_key)

    def _follow(
        self, process: AgentProcess, test: Callable[[Listener], Message]
    ) -> Generator[Message]:
        """Yield progress while a test runs in another thread, then its result."""
        self._process = process
        messages: queue.Queue[Message | None] = queue.Queue()
        cancelled = threading.Event()

        def listen(progress: Progress) -> None:
            if cancelled.is_set():
                raise Stopped
            messages.put({"progress": asdict(progress)})

        def work() -> None:
            try:
                messages.put({"result": test(listen)})
            except Stopped:
                pass
            except Exception as problem:
                messages.put({"problem": explain(problem)})
            finally:
                messages.put(None)

        worker = threading.Thread(target=work, daemon=True)
        worker.start()
        try:
            while (message := messages.get()) is not None:
                yield message
        finally:
            # Also reached when the page is closed. Runs in progress end at their next reply.
            cancelled.set()
            process.stop()
            worker.join()


def _limited(project: Project, dollars: float) -> TestSettings:
    """The settings, with a limit in the unit that this agent's cost is counted in."""
    agent, test = project.agent, project.test
    if agent.prices or (agent.kind == "ai" and agent.target in PRICES):
        limit = min(dollars, test.max_dollars or dollars)
        return replace(test, max_dollars=limit, max_tokens=None)
    if agent.kind == "ai" and (agent.target == PRETEND or ".py" in agent.target):
        return replace(test, max_dollars=None, max_tokens=None)
    return replace(test, max_dollars=None, max_tokens=test.max_tokens or MOST_TOKENS)


def _failures(report: Report) -> list[SavedFailure]:
    return [
        SavedFailure(f"Mistake {number}", report.world, s.loss, report.started, s.choices, s.facts)
        for number, s in enumerate(report.stories, 1)
        if s.kind == "disaster"
    ]


def explain(error: Exception) -> str:
    if isinstance(error, WorldError | CannotConnect):
        return str(error)[:500]
    if isinstance(error, BudgetReached):
        return (
            "The spending limit is too low for even one run. It is max_dollars or max_tokens in "
            f"your agent's {SETTINGS}, or else what is left of the limit of this page."
        )
    if isinstance(error, ModelFailed) and isinstance(error.__cause__, Exception):
        error = error.__cause__
    if type(error) is ConnectionError:
        return f"The AI gave no answer: {error}"[:500]
    code = getattr(error, "status_code", None)
    if code == 401:
        return "Claude didn't accept the API key. Check FORKODDS_CLAUDE_KEY and restart ForkOdds."
    if code == 429:
        return "Claude is getting too many requests from this key. Wait a minute and try again."
    return f"The AI couldn't be reached or gave an error ({type(error).__name__}): {error}"[:500]


class Server(ThreadingHTTPServer):
    # On Windows this option lets two programs share a port, and one of them gets no visitors.
    allow_reuse_address = os.name != "nt"


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *arguments: Any, tester: Tester, **options: Any) -> None:
        self._tester = tester
        super().__init__(*arguments, **options)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if not self._is_from_this_computer():
            self.send_error(403)
        elif path == "/api/status":
            self._start(200, "application/json")
            self._send(self._tester.status())
        elif path.startswith("/reports/"):
            self._send_report(path.removeprefix("/reports/"))
        else:
            super().do_GET()

    def do_POST(self) -> None:
        # Read even when it will be refused, or the refusal may not arrive.
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(max(0, min(length, MAX_REQUEST)))
        if not self._is_from_this_computer():
            self.send_error(403)
            return
        if self.path not in ("/api/test", "/api/agent/look", "/api/agent/example", AGENT_TEST):
            self.send_error(404)
            return
        if self.path != "/api/test" and not self._knows_the_secret():
            self.send_error(403)
            return
        try:
            asked = self._read_json(body)
            if self.path == "/api/test":
                test = self._tester.test(*self._understand(asked))
            elif self.path == AGENT_TEST:
                test = self._tester.test_agent(self._understand_agent(asked))
            else:
                answer = self._look(asked)
                self._start(200, "application/json")
                self._send(answer)
                return
        except (ValueError, WorldError, OSError) as problem:
            self._start(400, "application/json")
            self._send({"problem": str(problem)})
            return
        self._start(200, "application/x-ndjson")
        # Closing the generator when the page goes away stops the test.
        with closing(test) as messages:
            for message in messages:
                try:
                    self._send(message)
                except OSError:
                    break

    def _is_from_this_computer(self) -> bool:
        """Turn away other websites, which could otherwise spend the user's money."""
        host = urlsplit(f"//{self.headers.get('Host', '')}").hostname
        origin = self.headers.get("Origin")
        return host in THIS_COMPUTER and (
            origin is None or urlsplit(origin).hostname in THIS_COMPUTER
        )

    def _knows_the_secret(self) -> bool:
        sent = self.headers.get("X-ForkOdds-Secret", "")
        return secrets.compare_digest(sent.encode(), self._tester.secret.encode())

    def _look(self, asked: Message) -> Message:
        """What was found in a folder, or in a new example."""
        folder, start, company = _texts(asked, "folder", "start", "company")
        if self.path.endswith("example"):
            if company not in PAYMENTS:
                raise ValueError("Choose Stripe or Razorpay.")
            folder = str(make_example(Path(), company).resolve())
        found = self._tester.look(folder, start, company)
        return {**asdict(found), "ready": found.ready}

    def _understand_agent(self, asked: Message) -> AgentTest:
        folder, start, company, size = _texts(asked, "folder", "start", "company", "size")
        if size not in AGENT_SIZES:
            raise ValueError("Choose one of the listed sizes.")
        return AgentTest(folder, start, company, size, asked.get("hard") is True)

    def _read_json(self, sent: bytes) -> Message:
        if self.headers.get_content_type() != "application/json":
            raise ValueError("The request must be JSON.")
        if len(sent) >= MAX_REQUEST:
            raise ValueError("The request is too long.")
        body = json.loads(sent)
        if not isinstance(body, dict):
            raise ValueError("The request must be a JSON object.")
        return body

    def _understand(self, body: Message) -> tuple[str, str, str]:
        world, instructions, size = (body.get(k) for k in ("world", "instructions", "size"))
        if not isinstance(world, str) or world not in self._tester.worlds:
            raise ValueError("Choose one of the listed jobs.")
        if not isinstance(size, str) or size not in SIZES:
            raise ValueError("Choose one of the listed sizes.")
        if not isinstance(instructions, str) or not instructions.strip():
            raise ValueError("Write some instructions first.")
        if len(instructions) > MAX_INSTRUCTIONS:
            raise ValueError(f"Keep the instructions under {MAX_INSTRUCTIONS:,} characters.")
        return world, instructions.strip(), size

    def _send_report(self, name: str) -> None:
        # Compared with the folder's own list, so that no path can lead outside it.
        folder = self._tester.folder
        if name not in {page.name for page in folder.glob("*.html")}:
            self.send_error(404)
            return
        self._start(200, "text/html; charset=utf-8")
        self.wfile.write((folder / name).read_bytes())

    def end_headers(self) -> None:
        # Another site must not be able to show this page inside its own and catch clicks.
        self.send_header("X-Frame-Options", "DENY")
        super().end_headers()

    def _start(self, status: int, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _send(self, message: Message) -> None:
        self.wfile.write(json.dumps(message).encode() + b"\n")
        self.wfile.flush()

    def log_message(self, format: str, *arguments: Any) -> None:
        pass


def _texts(asked: Message, *names: str) -> list[str]:
    values = [asked.get(name) or "" for name in names]
    if not all(isinstance(value, str) and len(value) < MAX_INSTRUCTIONS for value in values):
        raise ValueError("The request is not understood.")
    return [str(value).strip() for value in values]


def build(
    model: Model,
    max_cost: float,
    port: int,
    workers: int,
    folder: Path,
    worlds: Mapping[str, type[World]] = READY_MADE,
) -> tuple[Tester, Server]:
    tester = Tester(model, max_cost, workers, folder, worlds)
    return tester, Server(("127.0.0.1", port), partial(Handler, tester=tester, directory=str(PAGE)))


def serve(
    model: Model,
    max_cost: float,
    port: int,
    workers: int,
    folder: Path,
    worlds: Mapping[str, type[World]] = READY_MADE,
) -> None:
    tester, http = build(model, max_cost, port, workers, folder, worlds)
    with http:
        address = f"http://localhost:{port}/#secret={tester.secret}"
        print(f"Open {address}   (Ctrl+C stops it)", flush=True)
        print("Keep this address to yourself: the page can start your agent.", flush=True)
        if not PAGE.exists():
            print("The page isn't built yet. Run: pnpm --dir web build", flush=True)
        try:
            http.serve_forever()
        finally:
            tester.close()
