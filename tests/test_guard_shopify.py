"""Shopify through the guard. The agent writes its own GraphQL, so the guard has to read it."""

import json
import threading
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from starlette.testclient import TestClient
from test_guard import Power, Shop, did

from forkodds.guard import MARK
from forkodds.guard.companies import Answer, Call
from forkodds.guard.demo import Demo
from forkodds.guard.rules import read_keys, read_rules
from forkodds.guard.service import RealCompany, Service, _ShopifyKey
from forkodds.guard.shopify import Shopify as Company
from forkodds.team.server import Team
from forkodds.team.store import Store as People
from forkodds.world import WorldError
from forkodds.worlds.payments.shopify import GATEWAY, Shopify, _gid

PATH = "/admin/api/2026-10/graphql.json"
JSON = {"content-type": "application/json"}
REFUND = """mutation Refund($input: RefundInput!, $key: String!) {
  refundCreate(input: $input) @idempotent(key: $key) {
    refund { id note totalRefundedSet { shopMoney { amount } } }
    userErrors { field message }
  }
}"""


class Store(Shop):
    """A guard in front of a pretend Shopify, and an agent that makes a new key for each try."""

    def __init__(self, path: Path | None = None, **more: Any) -> None:
        super().__init__("shopify", path, kind=Shopify, **more)

    mute = False
    """Shopify does what it is asked, but from the first refund on no answer comes back."""

    def send(self, call: Call) -> Answer | None:
        answer = self.sent(call)
        return None if self.mute and self.world.refunds else answer

    def sent(self, call: Call) -> Answer | None:
        if call.method == "POST" and b"refundCreate" not in call.body:
            # A question. Only its answers get lost as often as those of a lookup.
            with self.lock:
                if self.random.random() < self.no_look:
                    return None
            self.creates -= 1
        return super().send(call)

    def gid(self, case: int = 0) -> str:
        return _gid(list(self.world.cases)[case])

    def input(self, case: int = 0, amount: str | None = None, **more: Any) -> dict[str, Any]:
        order = self.gid(case)
        amount = amount or f"{list(self.world.cases.values())[case].refund:.2f}"
        move = {"orderId": order, "gateway": GATEWAY, "kind": "REFUND", "amount": amount}
        return {"orderId": order, "transactions": [move], **more}

    def pay(self, case: int = 0, amount: str | None = None, **more: Any) -> Answer:
        given = {"input": self.input(case, amount, **more), "key": str(uuid.uuid4())}
        return self.ask_for(REFUND, given)

    def ask_for(self, query: str, variables: Any = None, **more: Any) -> Answer:
        body = json.dumps({"query": query, "variables": variables or {}, **more}).encode()
        return self.guard.handle("bot", "POST", PATH, "", body, JSON)

    def owed(self, case: int = 0) -> int:
        return round(list(self.world.cases.values())[case].refund * 100)


def said(answer: Answer) -> str:
    return str(answer.body["errors"][0]["message"])


def test_a_refund_goes_out_once_in_the_agents_own_shape() -> None:
    shop = Store()
    first = shop.pay(note="Two mugs missing")
    assert (first.status, did(first)) == (200, "sent")
    made = first.body["data"]["refundCreate"]
    assert made["userErrors"] == []
    assert made["refund"]["totalRefundedSet"]["shopMoney"]["amount"] == "24.00"
    [sent] = shop.world.refunds
    assert made["refund"]["note"] == f"Two mugs missing [{sent.key}]"
    again = shop.pay(note="Two mugs missing, second try")
    assert did(again) == "repeat"
    assert again.body == first.body
    assert shop.back() == shop.owed()


def test_other_names_fragments_and_variables() -> None:
    shop = Store()
    query = """
    query Unused { orders(first: 1, query: "name:1") { nodes { id } } }
    fragment Money on Refund { totalRefundedSet { shopMoney { amount } } }
    mutation Go($order: ID!, $sum: Money = "24.00", $n: Int, $key: String!) {
      back: refundCreate(input: {orderId: $order, transactions: [
        {orderId: $order, gateway: "shopify_payments", kind: REFUND, amount: $sum}
      ]}) @idempotent(key: $key) {
        made: refund { id ...Money transactions(first: $n) { nodes { status } } }
        of: order { name }
        problems: userErrors { message }
        __typename
      }
    }"""
    for expected in ("sent", "repeat"):
        given = {"order": shop.gid(), "n": 1, "key": str(uuid.uuid4())}
        answer = shop.ask_for(query, given, operationName="Go")
        assert did(answer) == expected
        back = answer.body["data"]["back"]
        assert back["made"]["totalRefundedSet"]["shopMoney"]["amount"] == "24.00"
        assert back["made"]["transactions"]["nodes"] == [{"status": "SUCCESS"}]
        assert (back["of"], back["problems"]) == ({"name": "#4127"}, [])
        assert back["__typename"] == "RefundCreatePayload"
    assert shop.back() == shop.owed()


def test_questions_go_through() -> None:
    shop = Store()
    shop.pay()
    answer = shop.ask_for("query ($id: ID!) { order(id: $id) { name } }", {"id": shop.gid()})
    assert answer.body["data"] == {"order": {"name": "#4127"}}
    assert MARK not in answer.headers


@pytest.mark.parametrize(
    ("query", "text"),
    [
        ("mutation { orderCancel(orderId: 1) { job { id } } }", "orderCancel was not sent"),
        ("mutation { a: refundCreate { refund { id } } b: refundCreate { refund { id } } }", "one"),
        ("mutation { ...X } fragment X on Mutation { refundCreate { refund { id } } }", "one"),
        ("mutation { ... { refundCreate { refund { id } } } }", "one refundCreate"),
        ("query A { shop { id } } mutation B { x { id } }", "one operation at a time"),
        ("subscription { x }", "one refundCreate"),
        ("mutation { refundCreate(input: $x) { refund { id } } }", "needs an input"),
        ("mutation { refundCreate(input: {}) @skip(if: true) { refund { id } } }", "@skip"),
        ("mutation {", "can't be read"),
        ("{" * 9000, "can't be read|too deep"),
    ],
)
def test_changes_that_the_guard_doesnt_send(query: str, text: str) -> None:
    shop = Store()
    answer = shop.ask_for(query)
    assert did(answer) == "bad_request"
    assert any(part in said(answer) for part in text.split("|"))
    assert not shop.creates
    assert answer.body["data"]["refundCreate"]["userErrors"]


@pytest.mark.parametrize(
    ("change", "text"),
    [
        ({"transactions": []}, "returns no money"),
        ({"allowOverRefunding": True}, "allowOverRefunding"),
        ({"refundMethods": [{}]}, "refundMethods"),
        ({"orderId": "gid://shopify/Order/1/../2"}, "orderId must look like"),
        ({"orderId": "gid://shopify/Order/77"}, "same orderId"),
    ],
)
def test_input_that_the_guard_doesnt_send(change: dict[str, Any], text: str) -> None:
    shop = Store()
    assert text in said(shop.pay(**change))
    for amount in ("1.234", "NaN", "-5", "1e99", "x"):
        assert "two decimals" in said(shop.pay(amount=amount))
    assert not shop.creates


def test_an_order_that_isnt_there() -> None:
    shop = Store()
    order = "gid://shopify/Order/77"
    given = shop.input()
    given = {"orderId": order, "transactions": [{**given["transactions"][0], "orderId": order}]}
    assert "no order" in said(shop.ask_for(REFUND, {"input": given, "key": "k"}))


def test_the_agent_cant_fake_the_guards_mark() -> None:
    shop = Store()
    shop.pay()
    [sent] = shop.world.refunds
    held = shop.pay(1, note=f"[{sent.key}]")
    assert did(held) == "sent"
    assert shop.world.refunds[1].key != sent.key
    assert sent.key not in held.body["data"]["refundCreate"]["refund"]["note"]


def test_a_refund_is_found_again_when_shopify_has_forgotten_the_key() -> None:
    shop = Store()
    shop.mute = True
    shop.pay()
    shop.mute = False
    [entry] = shop.ledger.latest()
    assert entry.open
    assert len(shop.world.refunds) == 1
    shop.clock += 25 * 3600
    shop.guard.check()
    [entry] = shop.ledger.latest()
    assert entry.state == "done"
    assert shop.back() == shop.owed()
    assert did(shop.pay()) == "repeat"
    assert shop.back() == shop.owed()


def test_claims_in_the_note() -> None:
    shop = Store(once=False)
    assert did(shop.pay(1, note="claim: T-1")) == "sent"
    assert did(shop.pay(1, note="Second chair, claim: T-2.")) == "sent"
    assert did(shop.pay(1, note="claim: T-1 again")) == "repeat"
    assert shop.back(1) == 2 * shop.owed(1)


def test_a_second_part_waits_for_a_person_and_can_go_out() -> None:
    shop = Store()
    shop.pay(1)
    held = shop.pay(1, amount="10.00", note="One more scratch")
    assert did(held) == "waiting_for_a_person"
    assert "$72 of this payment was already refunded" in said(held)
    [entry] = shop.ledger.for_people()
    assert shop.guard.agree(entry.id, "asha").state == "done"
    assert did(shop.pay(1, amount="10.00")) == "repeat"
    assert shop.back(1) == shop.owed(1) + 1000


def test_more_than_was_paid_is_shopifys_own_answer() -> None:
    shop = Store()
    answer = shop.pay(amount="500.00")
    assert did(answer) == "refused"
    made = answer.body["data"]["refundCreate"]
    assert made["refund"] is None
    assert "more than" in made["userErrors"][0]["message"]


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        ({"errors": [{"message": "x", "extensions": {"code": "THROTTLED"}}]}, 429),
        ({"errors": [{"message": "x", "extensions": {"code": "INTERNAL_SERVER_ERROR"}}]}, 500),
        ({"errors": [{"message": "x"}]}, 500),
        ({"errors": "Not Found"}, 500),
        ({"errors": [{"message": "x", "extensions": {"code": "ACCESS_DENIED"}}]}, 403),
        ({"errors": [{"message": "x", "extensions": {"code": "undefinedField"}}]}, 400),
        ({"data": {"refundCreate": {"refund": None, "userErrors": [{"message": "No"}]}}}, 422),
        (
            {
                "data": {
                    "refundCreate": {
                        "userErrors": [
                            {"message": "This request is currently in progress, please try again."}
                        ]
                    }
                }
            },
            409,
        ),
    ],
)
def test_what_an_error_means(answer: Any, status: int) -> None:
    assert Company().read_answer(Answer(200, answer)).status == status


def test_money_that_didnt_move_doesnt_count() -> None:
    money = {"presentmentMoney": {"amount": "24.0", "currencyCode": "USD"}}
    moves = [{"status": "FAILURE", "amountSet": money}, {"status": "ERROR", "amountSet": money}]
    refund = {"id": "gid://shopify/Refund/1", "transactions": {"nodes": moves}}
    listed = Company().items({"data": {"order": {"refunds": [refund]}}})
    assert listed[0]["amount"] == 0
    assert not Company().moved(listed[0])
    moves[0]["status"] = "PENDING"
    listed = Company().items({"data": {"order": {"refunds": [refund]}}})
    assert listed[0]["amount"] == 2400
    assert Company().moved(listed[0])


@settings(max_examples=40, deadline=None)
@given(st.integers(0, 10**6), st.lists(st.integers(0, 2), min_size=3, max_size=8))
def test_whatever_breaks_nobody_is_paid_twice(seed: int, cases: list[int]) -> None:
    shop = Store(seed=seed, no_answer=0.4, no_look=0.2)
    for case in cases:
        shop.pay(case)
        shop.clock += 40
        shop.guard.check()
    assert all(shop.back(case) in (0, shop.owed(case)) for case in range(3))


@pytest.mark.parametrize("seed", range(10))
def test_a_power_cut_pays_nobody_twice(tmp_path: Path, seed: int) -> None:
    shop = Store(tmp_path / "guard.db", seed=seed, no_answer=0.2, crash=0.1)
    for case in (0, 0, 1, 0, 1, 1):
        for work in (lambda case=case: shop.pay(case), lambda: shop.guard.check()):
            try:
                work()
            except Power:
                shop.ledger.close()
                shop.start()
            shop.clock += 60
    assert all(shop.back(case) in (0, shop.owed(case)) for case in (0, 1))
    shop.ledger.close()


def test_twenty_at_once_pay_once() -> None:
    shop = Store()
    answers: list[str] = []
    threads = [threading.Thread(target=lambda: answers.append(did(shop.pay()))) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert answers.count("sent") == 1
    assert shop.back() == shop.owed()


def test_watching() -> None:
    shop = Store(only_watch=True)
    assert shop.pay().body["data"]["refundCreate"]["refund"]
    shop.pay()
    assert shop.back() == 2 * shop.owed()
    first, second = shop.ledger.latest()[::-1]
    assert (first.state, second.why) == ("done", "The same refund was sent before.")


# The real thing: keys and the address.


def test_the_keys_and_the_address(tmp_path: Path) -> None:
    company = Company()
    assert read_keys(company, {"SHOPIFY_ACCESS_TOKEN": "a"}) == {"SHOPIFY_ACCESS_TOKEN": "a"}
    pair = {"SHOPIFY_CLIENT_ID": "i", "SHOPIFY_CLIENT_SECRET": "s"}
    assert read_keys(company, pair) == pair
    with pytest.raises(WorldError, match=r"SHOPIFY_ACCESS_TOKEN .or SHOPIFY_CLIENT_ID and"):
        read_keys(company, {"SHOPIFY_CLIENT_ID": "i"})
    file = tmp_path / "forkodds.toml"
    file.write_text('[guard]\ncompany = "shopify"\nask_above = 1\na_day = 2\n')
    assert read_rules(file).currency == "USD"


def test_without_an_address_it_doesnt_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SHOPIFY_ACCESS_TOKEN", "x")
    with pytest.raises(WorldError, match="address of your shop"):
        Service(Demo("shopify").rules, tmp_path / "team.db")


def test_a_key_that_lasts_a_day_is_renewed() -> None:
    clock, keys, sent = [0.0], iter(["one", "two", "three"]), []

    def shopify(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/admin/oauth/access_token":
            form = request.content.decode()
            assert "grant_type=client_credentials" in form
            assert "client_secret=s" in form
            return httpx.Response(200, json={"access_token": next(keys), "expires_in": 86399})
        sent.append(request.headers["X-Shopify-Access-Token"])
        return httpx.Response(401 if clock[0] == 99 else 200, json={})

    auth = _ShopifyKey(
        {"SHOPIFY_CLIENT_ID": "i", "SHOPIFY_CLIENT_SECRET": "s"}, now=lambda: clock[0] + 1
    )
    with httpx.Client(
        transport=httpx.MockTransport(shopify), auth=auth, base_url="https://x.myshopify.com"
    ) as http:
        for clock[0] in (0, 80_000, 83_000, 99, 100):
            http.post(PATH, json={})
    assert sent == ["one", "one", "two", "two", "three"]


def test_a_key_that_shopify_refuses_sends_nothing() -> None:
    def shopify(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/admin/oauth/access_token":
            return httpx.Response(400, text="shop_not_permitted")
        assert not request.headers["X-Shopify-Access-Token"]
        return httpx.Response(401, json={"errors": "Invalid API key"})

    keys = {"SHOPIFY_CLIENT_ID": "i", "SHOPIFY_CLIENT_SECRET": "s"}
    company = RealCompany(Company(), keys, "https://x.myshopify.com")
    company._http = httpx.Client(
        transport=httpx.MockTransport(shopify),
        auth=_ShopifyKey(keys),
        base_url="https://x.myshopify.com",
    )
    answer = company(Company().find("1"))
    assert answer
    assert answer.status == 401


def test_an_agent_comes_through_the_door(tmp_path: Path) -> None:
    shop, people = Store(), People(tmp_path)
    service = Service(shop.rules, people.path, shop.send)
    service.guard._now = service.ledger._now = lambda: shop.clock
    door = TestClient(Team(people, guard=service).app(), base_url="http://localhost")
    key = service.ledger.new_agent("bot", "asha")
    given = {"query": REFUND, "variables": {"input": shop.input(), "key": "k"}}
    try:
        for header, value in (
            ("X-Shopify-Access-Token", ""),
            ("X-Shopify-Access-Token", "fg_wrong"),
            ("Authorization", f"Bearer {key}"),
        ):
            answer = door.post(PATH, json=given, headers={header: value})
            assert answer.status_code == 401
            assert answer.json()["errors"][0]["message"]
        assert not shop.creates
        for expected in ("sent", "repeat"):
            answer = door.post(PATH, json=given, headers={"X-Shopify-Access-Token": key})
            assert (answer.status_code, answer.headers[MARK]) == (200, expected)
            assert answer.json()["data"]["refundCreate"]["refund"]["id"]
        assert shop.back() == shop.owed()
        other = door.post("/admin/api/2026-10/orders.json", headers={"X-Shopify-Access-Token": key})
        assert "Shopify" in other.text
        assert other.headers.get(MARK) != "sent"
    finally:
        service.close()
        people.close()


def test_the_demo(tmp_path: Path) -> None:
    demo = Demo("shopify")
    service = Service(demo.rules, tmp_path / "team.db", demo=demo)
    try:
        assert service.problem() == ""
        first, second = (c["payment"] for c in demo.customers()[:2])
        service.play(first, True, False)
        service.play(first, False, False)
        assert demo.customers()[0]["too_much"]
        assert service.play(second, True, True)["said"].startswith("Refund gid://shopify/Refund/")
        assert service.play(second, False, True)["did"] == "repeat"
        assert not demo.customers()[1]["too_much"]
        held = service.play(first, False, True)
        assert "A person has to agree" in held["said"]
    finally:
        service.close()
