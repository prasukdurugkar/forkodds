"""The Model Context Protocol, with which AI assistants find and use tools.

Since version 2026-07-28 every message stands for itself. Before that, a client had to say hello
first. Both kinds of clients are around, and one server can answer both:
https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning
"""

import json
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, version
from typing import IO, Any

NEWEST = "2026-07-28"
WITH_HELLO = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
"""Versions in which a client says hello first, the newest one first."""
META = "io.modelcontextprotocol/"
KEEP = {"ttlMs": 300_000, "cacheScope": "public"}
"""How long a client may remember the list of tools."""

Message = dict[str, Any]


@dataclass
class Asked:
    """One use of a tool, while it goes on."""

    cancelled: threading.Event = field(default_factory=threading.Event)
    tell: Callable[[str], None] = lambda text: None
    """Shows people how far it is, if their assistant wants to know."""


CallTool = Callable[[str, Mapping[str, Any], Asked], tuple[str, bool]]
"""Uses a tool by its name. Returns what it said, and whether it failed."""


class ProtocolError(Exception):
    def __init__(self, code: int, said: str, data: Any = None) -> None:
        super().__init__(said)
        self.code, self.data = code, data


@dataclass(frozen=True)
class Protocol:
    tools: Sequence[Message]
    """Each with a name, a description and an inputSchema."""
    call: CallTool
    instructions: str = ""

    def answer(self, message: Any, asked: Asked | None = None) -> Message | None:
        """The answer to a message, or None if it needs none."""
        if not isinstance(message, Mapping) or not isinstance(message.get("method"), str):
            if isinstance(message, Mapping) and ("result" in message or "error" in message):
                return None  # An answer to something that was never asked.
            return _wrong(None, ProtocolError(-32600, "This is not a request."))
        if "id" not in message:
            return None
        try:
            result = self._result(message, asked or Asked())
        except ProtocolError as problem:
            return _wrong(message["id"], problem)
        return {"jsonrpc": "2.0", "id": message["id"], "result": result}

    def _result(self, message: Mapping[str, Any], asked: Asked) -> Message:
        method, given = message["method"], message.get("params") or {}
        if not isinstance(given, Mapping):
            raise ProtocolError(-32602, "params must be an object.")
        meta = given.get("_meta")
        wanted = meta.get(f"{META}protocolVersion") if isinstance(meta, Mapping) else None
        modern = wanted is not None or method == "server/discover"
        if modern:
            self._check(wanted, meta if isinstance(meta, Mapping) else {})
        about: Message = {"resultType": "complete"} if modern else {}
        if method == "server/discover":
            about |= {
                "supportedVersions": [NEWEST, *WITH_HELLO],
                "capabilities": {"tools": {}},
                "_meta": {f"{META}serverInfo": _me()},
                **KEEP,
            }
            return about | ({"instructions": self.instructions} if self.instructions else {})
        if method == "initialize" and not modern:
            asks = given.get("protocolVersion")
            about |= {
                "protocolVersion": asks if asks in WITH_HELLO else WITH_HELLO[0],
                "capabilities": {"tools": {}},
                "serverInfo": _me(),
            }
            return about | ({"instructions": self.instructions} if self.instructions else {})
        if method == "ping" and not modern:
            return {}
        if method == "tools/list":
            return about | {"tools": list(self.tools)} | (KEEP if modern else {})
        if method == "tools/call":
            name, inputs = given.get("name"), given.get("arguments") or {}
            if not any(tool["name"] == name for tool in self.tools):
                raise ProtocolError(-32602, f"Unknown tool: {name}")
            if not isinstance(inputs, Mapping):
                raise ProtocolError(-32602, "arguments must be an object.")
            said, failed = self.call(str(name), inputs, asked)
            return about | {"content": [{"type": "text", "text": said}], "isError": failed}
        raise ProtocolError(-32601, f"ForkOdds doesn't support {method}.")

    def _check(self, wanted: Any, meta: Mapping[str, Any]) -> None:
        if wanted is None:
            raise ProtocolError(-32602, f"_meta needs {META}protocolVersion.")
        if wanted != NEWEST:
            known = {"supported": [NEWEST, *WITH_HELLO], "requested": wanted}
            raise ProtocolError(-32022, "Unsupported protocol version", known)
        if not isinstance(meta.get(f"{META}clientCapabilities"), Mapping):
            raise ProtocolError(-32602, f"_meta needs {META}clientCapabilities.")


def _me() -> Message:
    try:
        return {"name": "forkodds", "title": "ForkOdds", "version": version("forkodds")}
    except PackageNotFoundError:
        return {"name": "forkodds", "title": "ForkOdds", "version": "0"}


def _wrong(id: Any, problem: ProtocolError) -> Message:
    error: Message = {"code": problem.code, "message": str(problem)}
    if problem.data is not None:
        error["data"] = problem.data
    return {"jsonrpc": "2.0", "id": id, "error": error}


def talk(protocol: Protocol, read: IO[bytes], write: IO[bytes]) -> None:
    """Answer an assistant that started this program, one message a line, until it goes away.

    A tool may take a while, so each use has its own thread, and can be cancelled.
    """
    lock = threading.Lock()
    going: dict[Any, Asked] = {}

    def send(message: Message) -> None:
        # Only plain characters, because an assistant may send half an emoji and get it back.
        line = json.dumps(message).encode() + b"\n"
        with lock:
            try:
                write.write(line)
                write.flush()
            except (OSError, ValueError):
                pass  # The assistant is gone. Reading will notice.

    def answer_to(message: Any, asked: Asked | None = None) -> Message | None:
        try:
            return protocol.answer(message, asked)
        except Exception as problem:  # One broken tool must not end the others.
            said = f"{type(problem).__name__}: {problem}"
            print(said.encode("ascii", "replace").decode(), file=sys.stderr, flush=True)
            return _wrong(message["id"], ProtocolError(-32603, "ForkOdds had an error."))

    def use(message: Mapping[str, Any], asked: Asked) -> None:
        answer = answer_to(message, asked)
        going.pop(message["id"], None)
        if answer and not asked.cancelled.is_set():
            send(answer)

    for line in read:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):
            send(_wrong(None, ProtocolError(-32700, "This is not JSON that I can read.")))
            continue
        method = message.get("method") if isinstance(message, Mapping) else None
        if method == "notifications/cancelled":
            given = message.get("params")
            wanted = given.get("requestId") if isinstance(given, Mapping) else None
            if isinstance(wanted, str | int) and (asked := going.get(wanted)):
                asked.cancelled.set()
        elif method == "tools/call" and isinstance(message.get("id"), str | int):
            asked = Asked(tell=_progress(message, send))
            going[message["id"]] = asked
            threading.Thread(target=use, args=(message, asked), daemon=True).start()
        elif answer := answer_to(message):
            send(answer)
    for asked in list(going.values()):
        asked.cancelled.set()


def _progress(message: Mapping[str, Any], send: Callable[[Message], None]) -> Callable[[str], None]:
    given = message.get("params")
    meta = given.get("_meta") if isinstance(given, Mapping) else None
    token = meta.get("progressToken") if isinstance(meta, Mapping) else None
    if not isinstance(token, str | int):
        return lambda text: None
    count = 0

    def tell(text: str) -> None:
        nonlocal count
        count += 1
        about = {"progressToken": token, "progress": count, "message": text}
        send({"jsonrpc": "2.0", "method": "notifications/progress", "params": about})

    return tell
