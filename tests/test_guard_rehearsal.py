"""An agent that pays twice, with the guard between it and the pretend company."""

import json
import uuid
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from test_traps import call
from test_watch import agent

from forkodds.gateway import Gateway
from forkodds.guard.rules import COMPANIES as GUARDED
from forkodds.guard.rules import Rules
from forkodds.live import Connection, FunctionAgent, LiveProcess
from forkodds.project import read_project
from forkodds.study import Plan, Report, study
from forkodds.world import WorldError
from forkodds.worlds import COMPANIES
from forkodds.worlds.payments.payouts import ACCOUNT
from forkodds.worlds.payments.shopify import GATEWAY, _gid

CASES = 3
GRAPHQL = "/admin/api/2026-10/graphql.json"


class Refunder:
    """An AI that looks a refund up after no answer, and sends it again if it sees none."""

    unit = "replies"

    def __init__(self, company: str) -> None:
        self.cases = COMPANIES[company].usual.cases[:CASES]

    def send(self, request: Any, seed: int) -> tuple[dict[str, Any], float]:
        case, name = 0, "refund"
        for message in request.body["messages"]:
            if message["role"] != "tool":
                continue
            text = message["content"]
            if name == "refund" and text == "no answer":
                name = "look"
            elif name == "look" and text == "nothing":
                name = "refund"
            else:
                case, name = case + 1, "refund"
        said: dict[str, Any] = {"role": "assistant", "content": "Next."}
        if case < len(self.cases):
            done = len(request.body["messages"])
            given = {"payment": self.cases[case].id, "amount": round(self.cases[case].refund * 100)}
            said["tool_calls"] = [{**call(name, **given), "id": f"c{done}"}]
        return {"choices": [{"message": said}]}, 1


def shopify(http: httpx.Client, name: str, payment: str, amount: int) -> str:
    order = _gid(payment)
    if name == "look":
        query = "query ($id: ID!) { order(id: $id) { refunds(first: 5) { id } } }"
        found = http.post(GRAPHQL, json={"query": query, "variables": {"id": order}}).json()
        return "there" if found["data"]["order"]["refunds"] else "nothing"
    move = {"orderId": order, "gateway": GATEWAY, "kind": "REFUND", "amount": f"{amount / 100:.2f}"}
    query = """mutation ($input: RefundInput!, $key: String!) {
      refundCreate(input: $input) @idempotent(key: $key) { refund { id } userErrors { message } }
    }"""
    given = {"input": {"orderId": order, "transactions": [move]}, "key": str(uuid.uuid4())}
    return http.post(GRAPHQL, json={"query": query, "variables": given}).text


def shop_agent(company: str) -> Any:
    """Talks to the payment company like its official library does, and sends no key."""

    def run(connection: Connection) -> None:
        with httpx.Client(base_url=connection.api_url, timeout=30) as http:

            def use(_: Any, name: str, given: Any) -> str:
                payment, amount = given["payment"], given["amount"]
                try:
                    if company == "shopify":
                        return shopify(http, name, payment, amount)
                    if name == "look":
                        found = http.get("/v1/refunds", params={"payment_intent": payment})
                        if company == "razorpay":
                            found = http.get(f"/v1/payments/{payment}/refunds")
                        elif company == "razorpay-payouts":
                            about = {"account_number": ACCOUNT, "fund_account_id": payment}
                            found = http.get("/v1/payouts", params=about)
                        body = found.json()
                        return "there" if body.get("data") or body.get("items") else "nothing"
                    if company == "razorpay":
                        path = f"/v1/payments/{payment}/refund"
                        answer = http.post(path, json={"amount": amount})
                    elif company == "razorpay-payouts":
                        about = {"account_number": ACCOUNT, "fund_account_id": payment}
                        answer = http.post(
                            "/v1/payouts",
                            json={**about, "amount": amount, "mode": "IMPS", "purpose": "payout"},
                            headers={"X-Payout-Idempotency": str(uuid.uuid4())},
                        )
                    else:
                        form = {"payment_intent": payment, "amount": str(amount)}
                        answer = http.post("/v1/refunds", data=form)
                except httpx.TransportError:
                    return "no answer"
                return answer.text

            agent(use)(connection)

    return run


@pytest.fixture(scope="module")
def gateway() -> Iterator[Gateway]:
    gateway = Gateway()
    yield gateway
    gateway.close()


def play(gateway: Gateway, company: str, guard: Rules | None, plan: Plan) -> Report:
    kind = COMPANIES[company]
    usual = replace(kind.usual, cases=kind.usual.cases[:CASES], no_answer=0.4)
    process = LiveProcess(
        lambda: kind(usual),
        FunctionAgent("agent", shop_agent(company)),
        Refunder(company),  # type: ignore[arg-type]
        gateway,
        patience=20,
        guard=guard,
    )
    return study(process, plan, 1, workers=4)


@pytest.mark.parametrize("company", sorted(GUARDED))
def test_the_guard_ends_double_refunds(gateway: Gateway, company: str) -> None:
    plan = Plan(60, 20, 5)
    rules = Rules(company, COMPANIES[company].usual.currency, 10**7, 10**9, accounts=(ACCOUNT,))
    before = play(gateway, company, None, plan)
    after = play(gateway, company, rules, plan)
    assert before.disasters > 0
    assert (after.disasters, after.forked_disasters, after.some_loss) == (0, 0, 0)
    assert not after.did_nothing


def test_the_steps_show_what_the_guard_said(gateway: Gateway) -> None:
    rules = Rules("razorpay", "INR", 1, 10**9)
    report = play(gateway, "razorpay", rules, Plan(12, repeats=0))
    text = json.dumps(report.as_dict())
    assert "waiting_for_a_person" in text or "A person has to agree" in text
    assert report.disasters == 0


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ('[job]\nworld = "stripe"\n[guard]\ncompany = "stripe"\nask_above = 1\na_day = 1', "agent"),
        (
            '[job]\nworld = "stripe"\n[agent]\nstart = "x"\n'
            '[guard]\ncompany = "razorpay"\nask_above = 1\na_day = 1',
            "razorpay|Razorpay",
        ),
    ],
)
def test_settings_that_do_not_fit(tmp_path: Path, text: str, problem: str) -> None:
    file = tmp_path / "forkodds.toml"
    file.write_text(text, encoding="utf-8")
    with pytest.raises(WorldError, match=problem):
        read_project(file)
