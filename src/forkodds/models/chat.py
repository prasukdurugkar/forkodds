"""Any model behind an OpenAI-compatible chat API, such as a local one."""

import copy
import json
from collections.abc import Callable, Sequence
from types import TracebackType
from typing import Any, Literal, Self

import httpx

from forkodds.agent import Call, Reply
from forkodds.models.pace import SERVER_KEY, Pace, TryAgain, check, no_access
from forkodds.models.prices import Prices
from forkodds.world import Tool, WorldError


class ChatFormat:
    """Messages in the form that OpenAI's chat API made common."""

    def user(self, text: str) -> dict[str, Any]:
        return {"role": "user", "content": text}

    def results(self, calls: Sequence[Call], outputs: Sequence[str]) -> list[dict[str, Any]]:
        return [
            {"role": "tool", "tool_call_id": call.id, "content": output}
            for call, output in zip(calls, outputs, strict=True)
        ]


Answer = Callable[[list[dict[str, Any]], list[dict[str, Any]]], dict[str, Any]]
"""Takes the messages so far and the tools. Returns the assistant's next message."""


class FunctionModel(ChatFormat):
    """Your own agent code. It may be called from several threads at once.

    It must remember nothing between calls: a forked run comes back with its own messages.
    """

    unit: Literal["replies"] = "replies"

    def __init__(self, name: str, answer: Answer) -> None:
        self.name = name
        self._answer = answer

    def ask(self, system: str, messages: Sequence[Any], tools: Sequence[Tool], seed: int) -> Reply:
        # A copy, so that a function which edits its input can't change other forks.
        history = copy.deepcopy([{"role": "system", "content": system}, *messages])
        message = self._answer(history, _declare(tools))
        if not isinstance(message, dict):
            raise WorldError(f"{self.name} must return a message as a dict, not {message!r:.80}")
        calls = message.get("tool_calls") or []
        if not isinstance(calls, list) or not all(map(_is_call, calls)):
            raise WorldError(
                f"{self.name} returned tool calls that ForkOdds can't read: {calls!r:.200}. Each "
                'must look like {"id": "1", "type": "function", "function": {"name": "...", '
                '"arguments": "{...}"}}.'
            )
        return _reply(message, 1, cut_short=False)


class ChatModel(ChatFormat):
    def __init__(
        self,
        base_url: str,
        name: str,
        temperature: float = 0.7,
        api_key: str | None = None,
        timeout: float = 300,
        pace: Pace | None = None,
        prices: Prices | None = None,
    ) -> None:
        self.name = name
        self._prices = prices
        self._temperature = temperature
        self._pace = pace or Pace(attempts=4)
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._http = httpx.Client(
            base_url=base_url if base_url.endswith("/") else base_url + "/",
            headers=headers,
            timeout=timeout,
        )

    @property
    def unit(self) -> Literal["$", "tokens"]:
        return "$" if self._prices else "tokens"

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._http.close()

    def ask(self, system: str, messages: Sequence[Any], tools: Sequence[Tool], seed: int) -> Reply:
        data = self._post(
            {
                "model": self.name,
                "messages": [{"role": "system", "content": system}, *messages],
                "tools": _declare(tools),
                "temperature": self._temperature,
                "seed": seed,
            }
        )
        choice = data["choices"][0]
        cut_short = choice.get("finish_reason") in ("length", "content_filter")
        usage = data["usage"]
        cost = self._prices.of(usage) if self._prices else usage["total_tokens"]
        return _reply(choice["message"], cost, cut_short)

    def _post(self, body: dict[str, Any]) -> Any:
        """Retry when the server is busy or unreachable. Any other error is raised at once."""

        def attempt() -> Any:
            try:
                response = self._http.post("chat/completions", json=body)
            except httpx.TransportError:
                silent = f"no answer from {self._http.base_url}. Is the AI server running?"
                raise TryAgain(ConnectionError(silent)) from None
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as problem:
                check(response, problem)
                if said := no_access(response.status_code, SERVER_KEY, self._http.headers):
                    raise ConnectionError(said) from None
                raise
            return response.json()

        return self._pace.send(attempt)


def _is_call(call: object) -> bool:
    function = call.get("function") if isinstance(call, dict) else None
    return isinstance(function, dict) and isinstance(function.get("name"), str)


def _declare(tools: Sequence[Tool]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {"name": t.name, "description": t.description, "parameters": t.schema},
        }
        for t in tools
    ]


def text_in(content: Any) -> str:
    """What was written, also when it comes in parts."""
    if isinstance(content, list):
        parts = (part.get("text") if isinstance(part, dict) else part for part in content)
        return "".join(part for part in parts if isinstance(part, str))
    return content if isinstance(content, str) else ""


def _reply(message: dict[str, Any], cost: float, cut_short: bool) -> Reply:
    text = text_in(message.get("content"))
    # Only what the next request needs. Hidden reasoning is not sent back.
    kept: dict[str, Any] = {"role": "assistant", "content": text}
    calls = message.get("tool_calls") or []
    if calls:
        kept["tool_calls"] = calls
    return Reply(
        text,
        tuple(
            Call(call["function"].get("name") or "", _arguments(call), call.get("id") or "")
            for call in calls
        ),
        cost,
        kept,
        cut_short,
    )


def _arguments(call: dict[str, Any]) -> object:
    """Decode a call's arguments. Text that is not JSON is passed on, and the tool rejects it."""
    arguments = call["function"].get("arguments") or "{}"
    if not isinstance(arguments, str):
        return arguments
    try:
        return json.loads(arguments)
    except ValueError:
        return arguments
