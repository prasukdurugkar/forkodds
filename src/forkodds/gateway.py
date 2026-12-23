"""Stands between a company's agent and the outside world.

Each run of the agent gets its own web address. The agent sends its AI requests there, and calls
its tools there. ``live.py`` decides what every answer is.
"""

import base64
import itertools
import json
import os
import queue
import re
import secrets
import sys
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Literal, Protocol
from urllib.parse import parse_qsl, unquote, urlsplit

from forkodds.guard.companies import Answer
from forkodds.world import Tool

MAX_REQUEST = 50_000_000
"""In bytes. Agents send their whole history, sometimes with pictures."""
WRONG_ADDRESS = "ForkOdds doesn't know"

Api = Literal["openai", "responses", "anthropic"]
ROUTES: dict[str, Api] = {
    "/v1/chat/completions": "openai",
    "/v1/responses": "responses",
    "/v1/messages": "anthropic",
    "/messages": "anthropic",
}
"""The Vercel AI SDK leaves out /v1 for Claude, unless it is part of the address."""
STATUS = {"": 200, "no_answer": 504, "error": 503, "refused": 400}


@dataclass(frozen=True)
class AiRequest:
    """What the agent asked its AI."""

    api: Api
    body: Mapping[str, Any]
    headers: Mapping[str, str]
    query: str = ""

    @property
    def content(self) -> str:
        """The request as text, to compare it with an earlier one. How it is sent is left out."""
        body = {k: v for k, v in self.body.items() if k not in ("stream", "stream_options")}
        return json.dumps(body, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True)
class ToolRequest:
    name: str
    arguments: Any


@dataclass(frozen=True)
class ToolAnswer:
    output: str
    outcome: Literal["", "no_answer", "error", "refused"]


@dataclass(frozen=True)
class GuardSaid:
    """What the guard told the agent about a refund, whether or not it sent anything."""

    name: str
    text: str


class InFront(Protocol):
    """Answers in place of the company's web API, and decides what gets through to it."""

    def handle(
        self, method: str, path: str, query: str, body: bytes, headers: Mapping[str, str]
    ) -> Answer: ...


@dataclass(frozen=True)
class End:
    """The agent has finished, or crashed when there is a ``problem``."""

    problem: str = ""


@dataclass
class Arrival:
    """A request from the agent that is waiting for its answer."""

    request: AiRequest | ToolRequest | GuardSaid | End
    _answered: threading.Event = field(default_factory=threading.Event)
    _answer: Any = None

    def answer(self, value: Any) -> None:
        self._answer = value
        self._answered.set()

    def wait(self) -> Any:
        self._answered.wait()
        return self._answer


class Closed(Exception):
    """This run is over, so nothing more is answered."""


class Session:
    """One running copy of the agent."""

    def __init__(self, tools: Mapping[str, Tool]) -> None:
        self.token = secrets.token_urlsafe(12)
        self.tools = tools
        self._arrivals: queue.Queue[Arrival] = queue.Queue()
        self._open: list[Arrival] = []
        self._lock = threading.Lock()
        self._closed = False
        self.on_close: Callable[[], None] = lambda: None
        self.guard: InFront | None = None

    def ask(self, request: AiRequest | ToolRequest | GuardSaid) -> Any:
        """Called from the web server. Waits until the test has decided on an answer."""
        arrival = Arrival(request)
        with self._lock:
            if self._closed:
                raise Closed
            self._open.append(arrival)
        self._arrivals.put(arrival)
        answer = arrival.wait()
        with self._lock:
            self._open.remove(arrival)
        if answer is None:
            raise Closed
        return answer

    def end(self, problem: str = "") -> None:
        self._arrivals.put(Arrival(End(problem)))

    def next(self, timeout: float) -> Arrival | None:
        """The agent's next request, or None if it stays silent for too long."""
        try:
            return self._arrivals.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            waiting = list(self._open)
        for arrival in waiting:
            arrival.answer(None)
        self.on_close()


class Gateway:
    """The web server that all copies of the agent talk to."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0, address: str = "") -> None:
        """``address`` is how the agent reaches this computer, if not by ``host``."""
        self._sessions: dict[str, Session] = {}
        self._http = _Server((host, port), partial(_Handler, find=self._sessions.get))
        self._address = address or f"http://{host}:{self._http.server_port}"
        self._thread = threading.Thread(target=self._http.serve_forever, daemon=True)
        self._thread.start()

    def open(self, tools: Mapping[str, Tool]) -> Session:
        session = Session(tools)
        self._sessions[session.token] = session
        return session

    def forget(self, session: Session) -> None:
        self._sessions.pop(session.token, None)

    def url(self, session: Session) -> str:
        return f"{self._address}/run/{session.token}"

    def close(self) -> None:
        for session in list(self._sessions.values()):
            session.close()
        self._http.shutdown()
        self._http.server_close()


class _Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"
    request_queue_size = 128
    daemon_threads = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Agents are stopped in the middle of requests all the time. Other errors are shown."""
        if not isinstance(sys.exception(), OSError):
            super().handle_error(request, client_address)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def __init__(
        self, *arguments: Any, find: Callable[[str], Session | None], **options: Any
    ) -> None:
        self._find = find
        super().__init__(*arguments, **options)

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def do_PUT(self) -> None:
        self._handle("PUT")

    def do_PATCH(self) -> None:
        self._handle("PATCH")

    def do_DELETE(self) -> None:
        self._handle("DELETE")

    def _handle(self, method: str) -> None:
        try:
            sent = self._read_body()
        except ValueError as problem:
            self.close_connection = True
            self._json({"error": {"message": str(problem)}}, 413)
            return
        parts = urlsplit(self.path)
        found = re.fullmatch(r"/run/([\w-]+)(/.*)?", parts.path)
        token, path = (found[1], found[2] or "/") if found else (self._token(), f"/api{parts.path}")
        session = self._find(token)
        if session is None:
            self._json({"error": {"message": "This run is over, or never existed."}}, 410)
            return
        try:
            body = read_body(sent, self.headers.get("Content-Type") or "")
        except ValueError:
            self._json({"error": {"message": "The request is not valid JSON."}}, 400)
            return
        try:
            self._route(method, path, parts.query, body, sent, session)
        except Closed:
            # A status that no client library tries again.
            self._json({"error": {"message": "ForkOdds has ended this run."}}, 410)
        except OSError:
            self.close_connection = True  # The agent was stopped while it waited.

    def _token(self) -> str:
        """The run, from the API key. Some libraries take a host, but no address with a path."""
        if key := self.headers.get("X-Shopify-Access-Token"):
            return key.strip().partition("test_")[2]
        kind, _, sent = self.headers.get("Authorization", "").partition(" ")
        if kind.lower() == "basic":
            try:
                sent = base64.b64decode(sent).decode().partition(":")[0]
            except ValueError:
                return ""
        return sent.strip().partition("test_")[2]

    def _read_body(self) -> bytes:
        """Read a request, whether its length is announced or it comes in chunks."""
        too_large = "The request is too large."
        if "chunked" not in self.headers.get("Transfer-Encoding", "").lower():
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_REQUEST:
                raise ValueError(too_large)
            return self.rfile.read(length) if length else b""
        sent = bytearray()
        while size := int(self.rfile.readline(100).split(b";")[0], 16):
            if len(sent) + size > MAX_REQUEST:
                raise ValueError(too_large)
            sent += self.rfile.read(size)
            self.rfile.readline(10)  # The end of the chunk.
        while self.rfile.readline(10_000).strip():
            pass  # Headers may follow the last chunk.
        return bytes(sent)

    def _route(
        self, method: str, path: str, query: str, body: Any, sent: bytes, session: Session
    ) -> None:
        if method == "POST" and path in ROUTES:
            self._ask_ai(ROUTES[path], query, body, session)
        elif path == "/mcp":
            self._mcp(method, body, session)
        elif method == "GET" and path == "/tools":
            self._json([_declaration(tool) for tool in session.tools.values()])
        elif method == "POST" and path.startswith("/tools/"):
            answer = session.ask(ToolRequest(unquote(path.removeprefix("/tools/")), body))
            self._json({"result": answer.output}, STATUS[answer.outcome])
        elif path.startswith("/api/"):
            self._call_api(method, path.removeprefix("/api"), query, body, sent, session)
        else:
            known = ", ".join(ROUTES)
            self._json({"error": {"message": f"{WRONG_ADDRESS} {path}. AI requests: {known}"}}, 404)

    def _ask_ai(self, api: Api, query: str, body: Any, session: Session) -> None:
        if not isinstance(body, Mapping):
            self._json({"error": {"message": "The request must be a JSON object."}}, 400)
            return
        headers = {key.lower(): value for key, value in self.headers.items()}
        reply = session.ask(AiRequest(api, body, headers, query))
        if not body.get("stream"):
            self._json(reply)
            return
        events = {
            "openai": lambda: _stream_openai(reply, body),
            "responses": lambda: _stream_responses(reply),
            "anthropic": lambda: _stream_anthropic(reply),
        }[api]()
        self._start(200, "text/event-stream", "".join(events).encode())

    def _call_api(
        self, method: str, path: str, query: str, body: Any, sent: bytes, session: Session
    ) -> None:
        """Answer in place of a company's own backend, using the routes in its OpenAPI file."""
        headers = {key.lower(): value for key, value in self.headers.items()}
        if session.guard:
            answer = session.guard.handle(method, path, query, sent, headers)
        else:
            found = call_api(session, method, path, query, body, headers)
            if found is None:
                self.close_connection = True  # What a lost answer looks like to a real library.
                return
            answer = found
        self._json(answer.body, answer.status, answer.headers)

    def _mcp(self, method: str, body: Any, session: Session) -> None:
        """The parts of the Model Context Protocol that an agent needs to find and call tools."""
        if method != "POST":
            self._start(405 if method == "GET" else 200, "text/plain", b"")
            return
        if not isinstance(body, Mapping) or "id" not in body:
            self._start(202, "text/plain", b"")  # A notification needs no answer.
            return
        asked, given = body.get("method"), body.get("params") or {}
        result: dict[str, Any]
        if asked == "initialize":
            result = {
                "protocolVersion": given.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "forkodds", "version": "1"},
            }
        elif asked == "ping":
            result = {}
        elif asked == "tools/list":
            result = {
                "tools": [
                    {"name": t.name, "description": t.description, "inputSchema": t.schema}
                    for t in session.tools.values()
                ]
            }
        elif asked == "tools/call":
            answer = session.ask(ToolRequest(str(given.get("name")), given.get("arguments") or {}))
            result = {
                "content": [{"type": "text", "text": answer.output}],
                "isError": bool(answer.outcome),
            }
        else:
            problem = {"code": -32601, "message": f"ForkOdds doesn't support {asked}"}
            self._json({"jsonrpc": "2.0", "id": body["id"], "error": problem})
            return
        self._json({"jsonrpc": "2.0", "id": body["id"], "result": result})

    def _json(
        self, value: Any, status: int = 200, headers: Mapping[str, str] | None = None
    ) -> None:
        content = json.dumps(value, ensure_ascii=False).encode()
        self._start(status, "application/json", content, headers)

    def _start(
        self, status: int, kind: str, content: bytes, headers: Mapping[str, str] | None = None
    ) -> None:
        self.send_response(status)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *arguments: Any) -> None:
        pass


def _declaration(tool: Tool) -> dict[str, Any]:
    function = {"name": tool.name, "description": tool.description, "parameters": tool.schema}
    return {"type": "function", "function": function}


def _match(route: tuple[str, str] | None, method: str, path: str) -> dict[str, str] | None:
    if route is None or route[0] != method:
        return None
    wanted, given = route[1].strip("/").split("/"), path.strip("/").split("/")
    if len(wanted) != len(given):
        return None
    inputs = {}
    for part, value in zip(wanted, given, strict=True):
        if part.startswith("{") and part.endswith("}"):
            inputs[part[1:-1]] = unquote(value)
        elif part != value:
            return None
    return inputs


def call_api(
    session: Session,
    method: str,
    path: str,
    query: str,
    body: Any,
    headers: Mapping[str, str],
) -> Answer | None:
    """The pretend company's answer to a web request, or None when it gives none.

    The names in ``headers`` are in small letters.
    """
    found = [(tool, _match(tool.route, method, path)) for tool in session.tools.values()]
    # "/orders/search" goes before "/orders/{id}", so the fewest filled-in parts win.
    found.sort(key=lambda pair: len(pair[1] or ()))
    is_form = "x-www-form-urlencoded" in headers.get("content-type", "")
    for tool, inputs in found:
        if inputs is None:
            continue
        if tool.web:
            reply = tool.web(lambda name, given: _use(session, name, given), inputs, body)
            return Answer(reply[1], reply[0]) if reply else None
        schema = (tool.given or {}).get("properties") or {}
        sent = {key: headers[key.lower()] for key in schema if key.lower() in headers}
        sent |= {k: headers[h.lower()] for h, k in tool.headers.items() if h.lower() in headers}
        sent |= inputs | dict(parse_qsl(query))
        sent |= body if is_form else {}  # All text, like the address.
        arguments = {key: _from_text(value, schema.get(key, {})) for key, value in sent.items()}
        arguments |= body if isinstance(body, Mapping) and not is_form else {}
        answer = session.ask(ToolRequest(tool.name, arguments))
        if tool.errors and answer.outcome:
            problem, status = tool.errors(answer.output)
            # Only an error of the server itself can come without saying what happened.
            silent = answer.outcome == "no_answer" and status < 500
            return None if silent else Answer(status, problem)
        try:
            output = json.loads(answer.output)
        except ValueError:
            key = "error" if answer.outcome else "result"
            output = {key: answer.output}
        return Answer(STATUS[answer.outcome], output)
    # The world refuses it too, so that the report shows what the agent tried.
    answer = session.ask(ToolRequest(f"{method} {path}", {}))
    return Answer(404, {"error": answer.output})


def _use(session: Session, name: str, given: dict[str, Any]) -> tuple[str, str]:
    answer = session.ask(ToolRequest(name, given))
    return answer.outcome, answer.output


def read_body(sent: bytes, kind: str) -> Any:
    if "x-www-form-urlencoded" in kind:
        return _from_form(sent.decode())
    return json.loads(sent) if sent.strip() else {}


def _from_form(sent: str) -> dict[str, Any]:
    """Read a web form. ``metadata[order]=7`` is one part of an object called metadata."""
    body: dict[str, Any] = {}
    for key, value in parse_qsl(sent, keep_blank_values=True):
        name, bracket, part = key.partition("[")
        if bracket and isinstance(body.setdefault(name, {}), dict):
            body[name][part.rstrip("]")] = value
        else:
            body[name] = value
    return body


def _from_text(value: Any, schema: Mapping[str, Any]) -> Any:
    if isinstance(value, str) and schema.get("type") in ("number", "integer", "boolean"):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


# Agents often ask for the reply piece by piece. The whole reply is known, so it goes in few pieces.


def _event(data: Any, name: str = "") -> str:
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    return (f"event: {name}\n" if name else "") + f"data: {text}\n\n"


def _stream_openai(reply: Mapping[str, Any], asked: Mapping[str, Any]) -> Iterator[str]:
    base = {key: reply.get(key) for key in ("id", "created", "model")}
    base["object"] = "chat.completion.chunk"
    for choice in reply.get("choices", ()):
        delta = {k: v for k, v in choice["message"].items() if v is not None}
        if delta.get("tool_calls"):
            delta["tool_calls"] = [{"index": i, **c} for i, c in enumerate(delta["tool_calls"])]
        part = {"index": choice.get("index", 0), "delta": delta, "finish_reason": None}
        yield _event({**base, "choices": [part]})
        ending = {**part, "delta": {}, "finish_reason": choice.get("finish_reason")}
        yield _event({**base, "choices": [ending]})
    if (asked.get("stream_options") or {}).get("include_usage"):
        yield _event({**base, "choices": [], "usage": reply.get("usage")})
    yield _event("[DONE]")


def _stream_responses(reply: Mapping[str, Any]) -> Iterator[str]:
    count = itertools.count()

    def event(kind: str, **data: Any) -> str:
        return _event({"type": kind, "sequence_number": next(count), **data}, kind)

    started = {**reply, "status": "in_progress", "output": []}
    yield event("response.created", response=started)
    yield event("response.in_progress", response=started)
    for index, item in enumerate(reply.get("output", ())):
        at = {"item_id": item.get("id", ""), "output_index": index}
        if item["type"] == "message":
            empty = {**item, "status": "in_progress", "content": []}
            yield event("response.output_item.added", output_index=index, item=empty)
            for number, part in enumerate(item["content"]):
                here = {**at, "content_index": number}
                key = "refusal" if part["type"] == "refusal" else "text"
                kind = "response.refusal" if key == "refusal" else "response.output_text"
                more: dict[str, Any] = {} if key == "refusal" else {"logprobs": []}
                yield event("response.content_part.added", **here, part={**part, key: ""})
                yield event(f"{kind}.delta", **here, delta=part[key], **more)
                yield event(f"{kind}.done", **here, **{key: part[key]}, **more)
                yield event("response.content_part.done", **here, part=part)
        elif item["type"] == "function_call":
            empty = {**item, "status": "in_progress", "arguments": ""}
            yield event("response.output_item.added", output_index=index, item=empty)
            given = item["arguments"]
            yield event("response.function_call_arguments.delta", **at, delta=given)
            yield event(
                "response.function_call_arguments.done", **at, name=item["name"], arguments=given
            )
        else:
            yield event("response.output_item.added", output_index=index, item=item)
        yield event("response.output_item.done", output_index=index, item=item)
    ending = "response.incomplete" if reply.get("status") == "incomplete" else "response.completed"
    yield event(ending, response=reply)


def _stream_anthropic(reply: Mapping[str, Any]) -> Iterator[str]:
    def event(kind: str, **data: Any) -> str:
        return _event({"type": kind, **data}, kind)

    start: dict[str, Any] = {**reply, "content": [], "stop_reason": None, "stop_sequence": None}
    yield event("message_start", message=start)
    for index, block in enumerate(reply.get("content", ())):
        empty, deltas = _pieces(block)
        yield event("content_block_start", index=index, content_block=empty)
        for delta in deltas:
            yield event("content_block_delta", index=index, delta=delta)
        yield event("content_block_stop", index=index)
    ending = {key: reply.get(key) for key in ("stop_reason", "stop_sequence")}
    yield event("message_delta", delta=ending, usage=reply.get("usage") or {})
    yield event("message_stop")


def _pieces(block: Mapping[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if block["type"] == "text":
        return {**block, "text": ""}, [{"type": "text_delta", "text": block["text"]}]
    if block["type"] == "tool_use":
        given = json.dumps(block["input"], ensure_ascii=False)
        return {**block, "input": {}}, [{"type": "input_json_delta", "partial_json": given}]
    if block["type"] == "thinking":
        return {**block, "thinking": "", "signature": ""}, [
            {"type": "thinking_delta", "thinking": block["thinking"]},
            {"type": "signature_delta", "signature": block["signature"]},
        ]
    return dict(block), []
