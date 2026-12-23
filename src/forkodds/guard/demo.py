"""The guard with a pretend payment company, for trying it out. No key, and no real money."""

import json
import math
import random
import threading
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any
from urllib.parse import parse_qsl, urlencode

from forkodds.gateway import ToolAnswer, ToolRequest, call_api, read_body
from forkodds.guard import MARK, CannotDecide, Guard
from forkodds.guard.companies import Answer, Call
from forkodds.guard.rules import Rules, show
from forkodds.worlds import COMPANIES
from forkodds.worlds.payments.payouts import ACCOUNT, RazorpayPayouts
from forkodds.worlds.payments.shopify import GATEWAY, Shopify


class PretendCompany:
    """Answers the guard like the real company would. It can be told to stay silent once."""

    def __init__(self, company: str) -> None:
        kind = COMPANIES[company]
        self.world = kind(replace(kind.usual, no_answer=0))
        self.silent = False
        """The next refund goes through, but its answer gets lost."""
        self.world.fault = self._fault  # type: ignore[method-assign, assignment]
        self.tools = self.world.tools()
        if isinstance(self.world, RazorpayPayouts):
            self.world.opened = int(time.time())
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
    usual = COMPANIES[company].usual
    owed = sorted(case.refund for case in usual.cases)
    above = _round_up(owed[-2])
    ask_above = above if above < owed[-1] else owed[-2]
    day = _round_up(sum(owed) * 2)
    accounts = (ACCOUNT,) if company == "razorpay-payouts" else ()
    return Rules(
        company, usual.currency, round(ask_above * 100), round(day * 100), accounts=accounts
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
        call = self._call(payment, amount)
        sent = {"content-type": call.kind}
        self.company.silent = silent
        if through_guard:
            answer: Answer | None = guard.handle(
                self.AGENT, call.method, call.path, "", call.body, sent
            )
        else:
            answer = self.company(call)
        self.company.silent = False
        return {"said": self._words(answer), "did": answer.headers.get(MARK, "") if answer else ""}

    def _call(self, payment: str, amount: int) -> Call:
        """What a simple agent sends."""
        if self._kind.renews:
            # RazorpayX insists on a key, so a careless agent makes up a new one for each try.
            more = {"fund_account_id": payment, "mode": "IMPS", "purpose": "payout"}
            call = self._kind.create(payment, amount, more, str(uuid.uuid4()))
            body = {k: v for k, v in json.loads(call.body).items() if k != "notes"}
            return self._kind.on_account(replace(call, body=json.dumps(body).encode()), ACCOUNT)
        if isinstance(self.company.world, Shopify):
            order = self.company.world.order(payment)
            money = {"amount": f"{amount / 100:.2f}", "gateway": GATEWAY, "kind": "REFUND"}
            given = {"orderId": order["id"], "transactions": [{**money, "orderId": order["id"]}]}
            number = order["id"].rpartition("/")[2]
            return self._kind.create(number, amount, {"input": given}, str(uuid.uuid4()))
        call = self._kind.create(payment, amount, {}, "")
        return replace(call, body=_without_notes(call), headers={})

    def _words(self, answer: Answer | None) -> str:
        name = self._kind.name
        if answer is None:
            return f"{name} gave no answer. The agent can't know whether the money went out."
        answer = self._kind.read_answer(answer)
        if answer.status < 300:
            thing = self._kind.thing.capitalize()
            return f"{thing} {answer.body.get('id', '')} of {self._amount(answer)}."
        problems = answer.body.get("errors") or answer.body.get("userErrors") or [{}]
        problem = answer.body.get("error") or problems[0]
        return str(problem.get("message") or problem.get("description") or "It was turned down.")

    def _amount(self, answer: Answer) -> str:
        return show(int(answer.body.get("amount") or 0), self.rules.currency)


def _without_notes(call: Call) -> bytes:
    """Only what a simple agent sends: the payment and the amount."""
    if "json" in call.kind:
        return json.dumps({"amount": json.loads(call.body)["amount"]}).encode()
    kept = {k: v for k, v in parse_qsl(call.body.decode()) if k in ("payment_intent", "amount")}
    return urlencode(kept).encode()
