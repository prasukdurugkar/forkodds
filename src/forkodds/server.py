"""Serves the page, and lets it test a real AI.

The page cannot hold an API key, so this small server does. It listens on this computer only,
keeps the spending limit, and saves every report.
"""

import json
import math
import os
import queue
import secrets
import threading
import time
from collections.abc import Generator, Mapping
from contextlib import closing
from dataclasses import asdict
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from forkodds.agent import AgentProcess, Model, ModelFailed, Stopped
from forkodds.models.scripted import ScriptedModel
from forkodds.report import headline, summary, write
from forkodds.study import Plan, Progress, study
from forkodds.words import money
from forkodds.world import World, WorldError
from forkodds.worlds import READY_MADE

PAGE = Path(__file__).parent / "page"
SIZES = {
    "quick": Plan(runs=20, copies=15, repeats=5),
    "normal": Plan(runs=100, copies=40, repeats=8),
    "deep": Plan(runs=200, copies=100, repeats=10),
}
"""Named, so that a page can't ask for an endless test."""
MAX_INSTRUCTIONS = 4_000
MAX_REQUEST = 50_000
"""In bytes."""
THIS_COMPUTER = {"127.0.0.1", "localhost"}

Message = dict[str, Any]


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
        self._process = process
        messages: queue.Queue[Message | None] = queue.Queue()
        cancelled = threading.Event()

        def listen(progress: Progress) -> None:
            if cancelled.is_set():
                raise Stopped
            messages.put({"progress": asdict(progress)})

        def work() -> None:
            try:
                report = study(process, SIZES[size], secrets.randbits(32), self._workers, listen)
                name = f"{world}-{time.strftime('%Y%m%d-%H%M%S')}"
                write(report, self.folder / f"{name}.html")
                report.save(self.folder / f"{name}.json")
                messages.put(
                    {
                        "result": {
                            "headline": headline(report),
                            "summary": summary(report),
                            "remarks": report.remarks,
                            "report": f"/reports/{name}.html",
                        }
                    }
                )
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
            self._spent += process.spent
        yield {"status": self.status()}


def explain(error: Exception) -> str:
    if isinstance(error, WorldError):
        return str(error)[:500]
    if isinstance(error, ModelFailed) and isinstance(error.__cause__, Exception):
        error = error.__cause__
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
        if self.path != "/api/test":
            self.send_error(404)
            return
        try:
            request = self._understand(body)
        except ValueError as problem:
            self._start(400, "application/json")
            self._send({"problem": str(problem)})
            return
        self._start(200, "application/x-ndjson")
        # Closing the generator when the page goes away stops the test.
        with closing(self._tester.test(*request)) as messages:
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

    def _understand(self, sent: bytes) -> tuple[str, str, str]:
        if self.headers.get_content_type() != "application/json":
            raise ValueError("The request must be JSON.")
        if len(sent) >= MAX_REQUEST:
            raise ValueError("The request is too long.")
        body = json.loads(sent)
        if not isinstance(body, dict):
            raise ValueError("The request must be a JSON object.")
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
        print(f"Open http://localhost:{port}   (Ctrl+C stops it)", flush=True)
        if not PAGE.exists():
            print("The page isn't built yet. Run: pnpm --dir web build", flush=True)
        try:
            http.serve_forever()
        finally:
            tester.close()
