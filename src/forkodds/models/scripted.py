"""Agents that follow code instead of asking an AI. They are free, fast and need no key."""

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

from forkodds.agent import Call, Reply
from forkodds.desk.robot import CHECKS, Rules
from forkodds.desk.scenarios import STANDARD
from forkodds.world import Tool

REFERENCE = "idempotency_key"


@dataclass(frozen=True)
class Done:
    """A tool call that was made, and what came back."""

    call: Call
    output: str


Decide = Callable[[list[Done], random.Random], Call | str]
"""Looks at everything done so far and returns the next call, or some text to say."""


class ScriptedModel:
    """Any decision rule, in the place of an AI."""

    unit: Literal["replies"] = "replies"

    def __init__(self, name: str, decide: Decide) -> None:
        self.name = name
        self._decide = decide

    def ask(self, system: str, messages: Sequence[Any], tools: Sequence[Tool], seed: int) -> Reply:
        done = [message for message in messages if isinstance(message, Done)]
        chosen = self._decide(done, random.Random(seed))
        if isinstance(chosen, str):
            return Reply(chosen, (), 1, chosen)
        return Reply("", (self._fit(chosen, tools),), 1, None)

    def _fit(self, call: Call, tools: Sequence[Tool]) -> Call:
        return call

    def user(self, text: str) -> str:
        return text

    def results(self, calls: Sequence[Call], outputs: Sequence[str]) -> list[Done]:
        return [Done(call, output) for call, output in zip(calls, outputs, strict=True)]


class _RefundRobot(ScriptedModel):
    def _fit(self, call: Call, tools: Sequence[Tool]) -> Call:
        """Leave out the reference at a bank that has no place for one, as an AI would."""
        known = {name for tool in tools if tool.name == call.name for name in _inputs(tool)}
        if not isinstance(call.arguments, dict) or REFERENCE in known:
            return call
        kept = {name: value for name, value in call.arguments.items() if name != REFERENCE}
        return replace(call, arguments=kept)


def refund_robot(rules: Rules) -> ScriptedModel:
    """The robot from the page, working through the same tools as a real AI.

    Its exact odds are known, so it checks that the whole test gives the right answer.
    """
    if rules.stop_after is not None:
        raise ValueError("stop_after is enforced by the desk, not by the agent")

    def decide(done: list[Done], chance: random.Random) -> Call | str:
        settled = {_order(step) for step in done if step.call.name in ("close_ticket", "ask_human")}
        order = next((order for order in STANDARD.orders if order.id not in settled), None)
        if order is None:
            return "Every ticket is closed."
        mine = [step for step in done if _order(step) == order.id]
        references = {_reference(step) for step in mine if step.call.name == "send_payout"}
        checks = sum(step.call.name == "payout_status" for step in mine)

        def call(tool: str, **more: object) -> Call:
            return Call(tool, {"order_id": order.id, **more})

        def pay(new_reference: bool) -> Call:
            number = len(references) + new_reference
            return call(
                "send_payout",
                amount_rupees=order.amount / 100,
                idempotency_key=f"{order.id}-{number}",
            )

        def ignores_rules() -> bool:
            return chance.random() < rules.ignores

        if not mine:
            return call("look_up_order")
        last = mine[-1]
        if last.call.name == "look_up_order":
            should_pay = order.owed or ignores_rules()
            return pay(new_reference=True) if should_pay else call("close_ticket")
        if last.call.name == "send_payout":
            if "timed out" not in last.output:
                return call("close_ticket")
            if ignores_rules():
                return pay(new_reference=True)
            if rules.on_timeout == "human":
                return call("ask_human")
            if rules.on_timeout == "retry":
                return pay(new_reference=rules.reference == "new")
            return call("payout_status")
        if last.output.startswith("completed"):
            return call("close_ticket")
        if checks < CHECKS[rules.on_timeout]:
            return call("payout_status")
        return pay(new_reference=rules.reference == "new")

    return _RefundRobot("Pretend AI", decide)


def _order(step: Done) -> str:
    return str(step.call.arguments["order_id"])  # type: ignore[index]


def _reference(step: Done) -> str:
    given = step.call.arguments
    return str(given.get(REFERENCE, "")) if isinstance(given, dict) else ""


def _inputs(tool: Tool) -> Sequence[str]:
    return tuple(tool.schema["properties"])
