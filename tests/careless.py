"""A careless refund agent for tests/shop, in every form that ForkOdds can test.

It refunds each damaged order. When a refund gets no answer it checks once. If nothing shows, it
sends the refund again 3 times in 10, and otherwise gives up.
"""

import json
import random
from collections.abc import Callable, Sequence
from functools import cache
from pathlib import Path
from typing import Any, Literal

import httpx

from forkodds.agent import Reply
from forkodds.gateway import AiRequest
from forkodds.live import Connection
from forkodds.models.chat import ChatFormat, _reply
from forkodds.randomness import Source, enumerate_outcomes
from forkodds.scenario import Scenario, ScenarioWorld, read_scenario
from forkodds.world import Tool

SHOP = Path(__file__).parent / "shop" / "forkodds.toml"
RETRY = 0.3
GAVE_UP = "I give up on this one."


@cache
def shop() -> Scenario:
    return read_scenario(SHOP)


def careless(messages: Sequence[Any], seed: int) -> dict[str, Any]:
    """The AI: its next message, in OpenAI's format. It remembers only what is in the messages."""
    todo = [(case, r["refund"]) for case, r in shop().cases.items() if r["damaged"]]
    names = {
        call["id"]: call["function"]["name"]
        for message in messages
        for call in message.get("tool_calls") or ()
    }
    at = tries = 0
    checked = False
    for message in messages:
        if message.get("content") == GAVE_UP:
            at, tries, checked = at + 1, 0, False
        if message["role"] != "tool":
            continue
        name, output = names[message["tool_call_id"]], message["content"]
        if name == "refund_order":
            tries += 1
            checked = False
            if output == "done" or tries == 2:
                at, tries = at + 1, 0
        elif name == "refund_status":
            checked = True
            if output != "nothing found":
                at, tries, checked = at + 1, 0, False
    said = None
    if tries == 1 and checked and random.Random(seed).random() >= RETRY:
        at, tries, checked, said = at + 1, 0, False, GAVE_UP
    if at >= len(todo):
        return {"role": "assistant", "content": said or "All done."}
    case, amount = todo[at]
    if tries == 1 and not checked:
        call = ("refund_status", {"order_id": case})
    else:
        call = ("refund_order", {"order_id": case, "amount": amount})
    function = {"name": call[0], "arguments": json.dumps(call[1])}
    calls = [{"id": f"call_{len(names)}", "type": "function", "function": function}]
    return {"role": "assistant", "content": said, "tool_calls": calls}


class Careless(ChatFormat):
    """The AI with ForkOdds running the conversation."""

    name = "careless"
    unit: Literal["replies"] = "replies"

    def ask(self, system: str, messages: Sequence[Any], tools: Sequence[Tool], seed: int) -> Reply:
        return _reply(careless(messages, seed), 1, cut_short=False)


class CarelessUpstream:
    """The same AI, as the place where an agent's requests go."""

    unit: Literal["replies"] = "replies"

    def send(self, request: AiRequest, seed: int) -> tuple[dict[str, Any], float]:
        message = careless(request.body["messages"], seed)
        choice = {"index": 0, "message": message, "finish_reason": "stop"}
        return {"id": "x", "object": "chat.completion", "model": "m", "choices": [choice]}, 1


def agent(connection: Connection, send: Callable[..., Any] | None = None) -> None:
    """A whole agent, with its own loop. It knows nothing about ForkOdds except addresses."""
    messages: list[Any] = [{"role": "user", "content": connection.task}]
    with httpx.Client(timeout=60) as http:
        post = send or http.post
        while True:
            asked = {"model": "m", "messages": messages}
            answer = post(f"{connection.openai_url}/chat/completions", json=asked)
            answer.raise_for_status()
            message = answer.json()["choices"][0]["message"]
            messages.append(message)
            if not message.get("tool_calls"):
                return
            for call in message["tool_calls"]:
                given = json.loads(call["function"]["arguments"])
                result = post(f"{connection.tools_url}/{call['function']['name']}", json=given)
                output = result.json()["result"]
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": output})


def exact_odds(scenario: Scenario) -> float:
    """The true chance of a disaster, from every way that luck can turn out."""

    def run(source: Source) -> bool:
        world = ScenarioWorld(scenario)
        for case, record in scenario.cases.items():
            if not record["damaged"]:
                continue
            refund = {"order_id": case, "amount": record["refund"]}
            if world.call("refund_order", refund, source)[0] == "done":
                continue
            seen = world.call("refund_status", {"order_id": case}, source)[0]
            if seen == "nothing found" and source.pick((RETRY, 1 - RETRY)) == 0:
                world.call("refund_order", refund, source)
        return world.failed()

    return enumerate_outcomes(run)[True]
