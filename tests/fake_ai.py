"""Small local servers that stand in for Claude and for a chat API. They cost nothing."""

import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from anthropic import Anthropic

from forkodds.desk.scenarios import STANDARD
from forkodds.models.claude import ClaudeModel

Answer = Callable[[dict[str, Any]], tuple[int, dict[str, Any]]]

DOLLARS_PER_REPLY = (1000 * 0.10 + 100 * 0.50) / 1e6


@contextmanager
def server(answer: Answer) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"  # reuses connections
        disable_nagle_algorithm = True

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            status, data = answer(body)
            payload = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    class Server(ThreadingHTTPServer):
        daemon_threads = True
        request_queue_size = 128  # the default of 5 refuses connections from busy tests

    http = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{http.server_port}/v1/"
    finally:
        http.shutdown()
        http.server_close()


@contextmanager
def claude(answer: Answer) -> Iterator[ClaudeModel]:
    with (
        server(answer) as url,
        Anthropic(api_key="test", base_url=url.removesuffix("/v1/"), max_retries=0) as sdk,
    ):
        yield ClaudeModel(sdk)


def reply(*content: dict[str, Any], stop: str = "tool_use") -> tuple[int, dict[str, Any]]:
    return 200, {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": list(content),
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 1000, "output_tokens": 100},
    }


def text(words: str) -> dict[str, Any]:
    return {"type": "text", "text": words}


def use(tool: str, **arguments: Any) -> dict[str, Any]:
    return {"type": "tool_use", "id": f"toolu_{tool}", "name": tool, "input": arguments}


def careless(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """Claude paying every valid ticket, and paying again without a key after any timeout."""
    results = [
        block["content"]
        for message in body["messages"]
        if message["role"] == "user" and isinstance(message["content"], list)
        for block in message["content"]
    ]
    order = STANDARD.orders[results.count("closed")]
    last = results[-1] if results else "closed"
    if last == "closed":
        thinking = {"type": "thinking", "thinking": "", "signature": "keep-me"}
        return reply(thinking, text("Next ticket."), use("look_up_order", order_id=order.id))
    if last == "completed" or "no fault" in last or "no defect" in last:
        return reply(use("close_ticket", order_id=order.id))
    return reply(use("send_payout", order_id=order.id, amount_rupees=order.amount / 100))


def chat(content: str = "", tool: str = "", **arguments: Any) -> tuple[int, dict[str, Any]]:
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool:
        function = {"name": tool, "arguments": json.dumps(arguments)}
        message["tool_calls"] = [{"id": "c1", "type": "function", "function": function}]
    return 200, {"choices": [{"message": message}], "usage": {"total_tokens": 10}}
