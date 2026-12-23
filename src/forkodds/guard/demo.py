"""The guard with a pretend payment company, for trying it out. No key, and no real money."""

import json
import math
import random
import threading
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any
from urllib.parse import parse_qsl, urlencode

from forkodds.gateway import ToolAnswer, ToolRequest, call_api, read_body
from forkodds.guard import MARK, CannotDecide, Guard
from forkodds.guard.companies import Answer, Call
from forkodds.guard.rules import Rules, show
from forkodds.worlds import PAYMENTS


class PretendCompany:
    """Answers the guard like the real company would. It can be told to stay silent once."""

    def __init__(self, company: str) -> None:
        kind = PAYMENTS[company]
        self.world = kind(replace(kind.usual, no_answer=0))
        self.silent = False
        """The next refund goes through, but its answer gets lost."""
        self.world.fault = self._fault  # type: ignore[method-assign, assignment]
        self.tools = self.world.tools()
        self._lock = threading.Lock()

    def __call__(self, call: Call) -> Answer | None:
        headers = {name.lower(): value for name, value in call.headers.items()}
        headers["content-type"] = call.kind
        body = read_body(call.body, call.kind)
        with self._lock:
            session: Any = self
            return call_api(session, call.method, call.path, call.query, body, headers)

    def _fault(self, rates: Mapping[str, float]) -> str | None:
        silent, self.silent = self.silent, False
        return "done" if silent else None

    # What the world needs: somebody who asks, and luck.

    def ask(self, request: ToolRequest) -> ToolAnswer:
        output, _ = self.world.call(request.name, request.arguments, self)
        return ToolAnswer(output, self.world.outcome)

    def pick(self, weights: Sequence[float]) -> int:
        return random.choices(range(len(weights)), weights)[0]

    def seed(self) -> int:
        return 1


def rules_for(company: str) -> Rules:
    """Small enough that one of the pretend customers needs a person."""
    usual = PAYMENTS[company].usual
    owed = sorted(case.refund for case in usual.cases)
    above = _round_up(owed[-2])
    ask_above = above if above < owed[-1] else owed[-2]
    return Rules(
        company, usual.currency, round(ask_above * 100), round(_round_up(sum(owed) * 2) * 100)
    )


def _round_up(amount: float) -> float:
    """To a number that people would choose, such as 1,500 instead of 1,120."""
    step = float(f"5e{len(str(int(amount))) - 2}")
    return math.ceil(amount / step) * step


class Demo:
    """Lets a person play a careless agent, with the guard and without."""

    AGENT = "Careless agent"

    def __init__(self, company: str) -> None:
        self.rules = rules_for(company)
        self.company = PretendCompany(company)
        self._kind = self.rules.make_company()

    def customers(self) -> list[dict[str, Any]]:
        world = self.company.world
        return [
            {
                "payment": case.id,
                "reason": case.reason,
                "owed": self.rules.show(round(case.refund * 100)),
                "got": self.rules.show(world.back(case.id)),
                "too_much": world.back(case.id) > round(case.refund * 100),
            }
            for case in world.cases.values()
        ]

    def ask(self, guard: Guard, payment: str, silent: bool, through_guard: bool) -> dict[str, Any]:
        """Send one refund like an agent would, and say what the agent then knows."""
        case = self.company.world.cases.get(payment)
        if case is None:
            raise CannotDecide("Choose one of the customers.")
        amount = round(case.refund * 100)
        call = self._kind.create(payment, amount, {}, "")
        sent = {"content-type": call.kind}
        self.company.silent = silent
        if through_guard:
            body = _without_notes(call)
            answer: Answer | None = guard.handle(self.AGENT, call.method, call.path, "", body, sent)
        else:
            answer = self.company(replace(call, body=_without_notes(call), headers={}))
        self.company.silent = False
        return {"said": self._words(answer), "did": answer.headers.get(MARK, "") if answer else ""}

    def _words(self, answer: Answer | None) -> str:
        name = self._kind.name
        if answer is None:
            return f"{name} gave no answer. The agent can't know whether the money went out."
        if answer.status < 300:
            return f"Refund {answer.body.get('id', '')} of {self._amount(answer)}."
        problem = answer.body.get("error") or {}
        return str(problem.get("message") or problem.get("description") or "It was turned down.")

    def _amount(self, answer: Answer) -> str:
        return show(int(answer.body.get("amount") or 0), self.rules.currency)


def _without_notes(call: Call) -> bytes:
    """Only what a simple agent sends: the payment and the amount."""
    if "json" in call.kind:
        return json.dumps({"amount": json.loads(call.body)["amount"]}).encode()
    kept = {k: v for k, v in parse_qsl(call.body.decode()) if k in ("payment_intent", "amount")}
    return urlencode(kept).encode()
