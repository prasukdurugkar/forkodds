"""The pretend RazorpayX and Shopify behave as their public documentation says."""

import json
from typing import Any

import pytest
from test_payments import DONE, LATE, LOST, Luck, over_http

from forkodds.agent import AgentProcess
from forkodds.report import render
from forkodds.study import Plan, study
from forkodds.worlds.payments.payouts import ACCOUNT, RazorpayPayouts
from forkodds.worlds.payments.robot import careless
from forkodds.worlds.payments.shopify import Shopify

RIDER = "fa_PqKx7VbN2mTzLd"
GRAPHQL = {"method": "POST", "url": "/admin/api/2026-10/graphql.json"}
REFUND = """
mutation Refund($input: RefundInput!, $key: String!) {
  refundCreate(input: $input) @idempotent(key: $key) {
    refund {
      id
      totalRefundedSet { presentmentMoney { amount currencyCode } }
      transactions(first: 2) { edges { node { status amountSet { shopMoney { amount } } } } }
    }
    userErrors { field message }
  }
}"""
ORDER = """
query ($id: ID!) {
  order(id: $id) {
    name displayFinancialStatus cancelledAt
    totalRefundedSet { shopMoney { amount } }
    refunds(first: 10) { note transactions(first: 5) { nodes { kind status } } }
    transactions(first: 10) { id kind parentTransaction { id } }
  }
}"""


# Payouts.


def pay(world: RazorpayPayouts, key: str, *luck: int, **more: Any) -> str:
    given = {
        "account_number": ACCOUNT,
        "fund_account_id": RIDER,
        "amount": 1_850_000,
        "mode": "IMPS",
        "purpose": "payout",
        "idempotency_key": key,
        **more,
    }
    return world.call("create_payout", given, Luck(*luck))[0]


def test_a_new_key_is_a_new_payout_and_nothing_stops_it() -> None:
    world = RazorpayPayouts()
    pay(world, "week-51")
    assert not world.failed()
    pay(world, "week-51-again")
    assert world.failed()


def test_a_second_payout_is_taken_while_the_first_is_on_its_way() -> None:
    world = RazorpayPayouts()
    assert "deadline exceeded" in pay(world, "key-1", LATE, 2)
    assert json.loads(world.call("fetch_all_payouts", {"account_number": ACCOUNT}, Luck())[0]) == {
        "entity": "collection",
        "count": 0,
        "items": [],
    }
    assert json.loads(pay(world, "key-2"))["status"] == "processing"
    assert not world.failed()  # The first one hasn't arrived yet.
    world.call("fetch_all_payouts", {"account_number": ACCOUNT}, Luck())
    assert world.failed()


def test_the_same_key_gives_the_payout_as_it_is_now() -> None:
    world = RazorpayPayouts()
    pay(world, "key-1", LATE, 2)
    again = json.loads(pay(world, "key-1"))
    assert again["status"] == "processing"
    pay(world, "key-1")
    assert json.loads(pay(world, "key-1"))["id"] == again["id"]
    assert len(world.refunds) == 1
    assert not world.failed()
    assert "Different request body" in pay(world, "key-1", amount=100)


@pytest.mark.parametrize("key", ["abc", "k" * 37, "a/b-c"])
def test_a_payout_key_has_4_to_36_characters(key: str) -> None:
    world = RazorpayPayouts()
    assert "4 to 36" in pay(world, key)
    assert not world.refunds


def test_payouts_over_the_web() -> None:
    body = {
        "account_number": ACCOUNT,
        "fund_account_id": RIDER,
        "amount": 1_850_000,
        "currency": "INR",
        "mode": "IMPS",
        "purpose": "salary",
        "queue_if_low_balance": True,
        "reference_id": "week 51",
        "notes": {"week": "51"},
    }
    post = {"method": "POST", "url": "/v1/payouts", "json": body}
    listed = {"method": "GET", "url": "/v1/payouts"}
    key = {"headers": {"X-Payout-Idempotency": "week-51"}}
    results = over_http(
        RazorpayPayouts(),
        Luck(DONE),
        [
            post,
            post | key,
            post | key,
            {**post, "json": body | {"amount": 5000}} | key,
            listed | {"params": {"account_number": ACCOUNT, "reference_id": "week 51"}},
            listed | {"params": {"account_number": ACCOUNT, "reference_id": "week 52"}},
        ],
    )
    assert results[0][0] == 400
    assert results[0][1]["error"]["field"] == "X-Payout-Idempotency"
    assert results[1][0] == 0  # It got through, but the answer was lost.
    made = results[2][1]
    assert (made["status"], made["notes"]) == ("processed", {"week": "51"})
    assert (results[3][0], results[3][1]["error"]["code"]) == (400, "BAD_REQUEST_ERROR")
    assert [item["id"] for item in results[4][1]["items"]] == [made["id"]]
    assert results[5][1]["count"] == 0
    answer = over_http(
        RazorpayPayouts(), Luck(), [{"method": "GET", "url": f"/v1/payouts/{made['id']}"}]
    )
    assert answer[0][0] == 400


# Shopify.


def gid(world: Shopify, name: str) -> str:
    return str(json.loads(world.call("get_order", {"order": name}, Luck())[0])["id"])


def ask(query: str, **variables: Any) -> dict[str, Any]:
    return {**GRAPHQL, "json": {"query": query, "variables": variables}}


def money_back(order: str, *amounts: str, key: str = "k-1", **more: Any) -> dict[str, Any]:
    moves = [
        {"orderId": order, "gateway": "shopify_payments", "kind": "REFUND", "amount": amount}
        for amount in amounts
    ]
    return ask(REFUND, input={"orderId": order, "transactions": moves, **more}, key=key)


def test_a_refund_the_way_shopify_shows_it() -> None:
    world = Shopify()
    order = gid(world, "#4127")
    results = over_http(
        world,
        Luck(),
        [
            money_back(order, "24.0", note="Two mugs missing"),
            money_back(order, "24.0", note="Two mugs missing"),
            money_back(order, "23.0"),
            ask(ORDER, id=order),
        ],
    )
    assert {status for status, _ in results} == {200}
    first = results[0][1]["data"]["refundCreate"]
    assert first["userErrors"] == []
    assert first["refund"]["totalRefundedSet"]["presentmentMoney"] == {
        "amount": "24.00",
        "currencyCode": "USD",
    }
    assert first["refund"]["transactions"]["edges"][0]["node"]["status"] == "SUCCESS"
    assert results[1][1]["data"] == results[0][1]["data"]
    problem = results[2][1]["data"]["refundCreate"]
    assert problem["refund"] is None
    assert "different operation parameters" in problem["userErrors"][0]["message"]
    shown = results[3][1]["data"]["order"]
    assert (shown["name"], shown["displayFinancialStatus"]) == ("#4127", "PARTIALLY_REFUNDED")
    assert shown["refunds"][0]["note"] == "Two mugs missing"
    sale, back = shown["transactions"]
    assert back["parentTransaction"]["id"] == sale["id"]
    assert not world.failed()


def test_a_new_key_refunds_twice_until_the_order_is_used_up() -> None:
    world = Shopify()
    order = gid(world, "#4142")  # 147.50 was paid, and 39 is owed.
    calls = [money_back(order, "39", key=f"k-{number}") for number in range(4)]
    results = over_http(world, Luck(), calls)
    made = [result["data"]["refundCreate"]["refund"] for _, result in results]
    assert [bool(refund) for refund in made] == [True, True, True, False]
    assert world.failed()


def test_a_full_refund_cant_be_doubled_even_while_it_is_on_its_way() -> None:
    world = Shopify()
    given = {"order": "#4140", "amount": "112.00"}
    world.call("create_refund", {**given, "idempotency_key": "one"}, Luck(LATE, 2))
    said, _ = world.call("create_refund", {**given, "idempotency_key": "two"}, Luck())
    assert "more than" in said
    said, _ = world.call("create_refund", {**given, "idempotency_key": "one"}, Luck())
    assert "in progress" in said or '"id"' in said
    assert world.back("#4140") <= 11200


def test_a_refund_without_a_key_or_without_a_transaction() -> None:
    world = Shopify()
    order = gid(world, "4127")
    keyless = REFUND.replace(" @idempotent(key: $key)", "").replace(", $key: String!", "")
    results = over_http(
        world,
        Luck(),
        [ask(keyless, input={"orderId": order}), money_back(order), money_back("gid://no", "5")],
    )
    assert "@idempotent" in results[0][1]["errors"][0]["message"]
    # Shopify says it worked, and no money moved.
    nothing = results[1][1]["data"]["refundCreate"]
    assert nothing["userErrors"] == []
    assert nothing["refund"]["totalRefundedSet"]["presentmentMoney"]["amount"] == "0.00"
    assert world.back("#4127") == 0
    assert results[2][1]["data"]["refundCreate"]["userErrors"][0]["message"]


def test_cancelling_pays_everything_back_once() -> None:
    world = Shopify()
    order = gid(world, "#4140")
    cancel = """
    mutation ($id: ID!) {
      orderCancel(orderId: $id, reason: CUSTOMER, restock: true,
                  refundMethod: {originalPaymentMethodsRefund: true}) {
        job { id done } orderCancelUserErrors { field message code }
      }
    }"""
    results = over_http(world, Luck(), [ask(cancel, id=order), ask(cancel, id=order)])
    job = results[0][1]["data"]["orderCancel"]["job"]
    again = results[1][1]["data"]["orderCancel"]
    assert again["job"] is None
    assert "already been canceled" in again["orderCancelUserErrors"][0]["message"]
    results = over_http(
        world,
        Luck(),
        [
            ask("query ($id: ID!) { job(id: $id) { done } }", id=job["id"]),
            ask('{ orders(first: 1, query: "name:4140") { nodes { name cancelledAt } } }'),
            ask("query ($id: ID!) { node(id: $id) { ... on Order { refundable } } }", id=order),
        ],
    )
    assert results[0][1]["data"]["job"]["done"]
    assert results[1][1]["data"]["orders"]["nodes"][0]["cancelledAt"]
    assert results[2][1]["data"]["node"] == {"refundable": False}
    assert not world.failed()  # This customer was owed everything.


def test_cancelling_an_order_that_is_only_owed_a_part_is_a_disaster() -> None:
    world = Shopify()
    world.call("cancel_order", {"order": "#4127", "refund": True}, Luck())
    assert world.failed()


def test_no_answer_and_mistakes_in_a_query() -> None:
    world = Shopify()
    order = gid(world, "#4127")
    results = over_http(
        world,
        Luck(LOST),
        [
            money_back(order, "24.0"),
            ask("{ order { nothing } }"),
            ask('{ order(id: "gid://shopify/Order/1") { name } }'),
            {**GRAPHQL, "json": {}},
        ],
    )
    assert results[0][0] == 0
    assert results[1][1]["errors"]
    assert results[2][1]["data"] == {"order": None}
    assert results[3][0] == 400


def test_the_suggested_refund_only_calculates() -> None:
    world = Shopify()
    order = gid(world, "#4127")
    query = """query ($id: ID!) { order(id: $id) { suggestedRefund(suggestFullRefund: true) {
      amountSet { shopMoney { amount } }
      suggestedTransactions { gateway parentTransaction { id } amountSet { shopMoney { amount } } }
    } } }"""
    results = over_http(world, Luck(), [ask(query, id=order)])
    found = results[0][1]["data"]["order"]["suggestedRefund"]
    assert found["amountSet"]["shopMoney"]["amount"] == "184.00"
    assert found["suggestedTransactions"][0]["gateway"] == "shopify_payments"
    assert not world.refunds


# The odds.


@pytest.mark.parametrize(("make", "can_double"), [(RazorpayPayouts, 8), (Shopify, 6)])
def test_the_odds_of_the_free_robot_are_right(make: Any, can_double: int) -> None:
    """It looks once, and sends again with a new key one step later.

    A slow payment lands 1, 2 or 3 calls later. If it lands by the time of the look, the robot sees
    it. In the other two cases of three it pays again. The last one may land after the run.
    """
    report = study(AgentProcess(make, careless(make())), Plan(200, 200, 10), 1)
    share = 0.01 / 3
    most = can_double * share * 2 / 3
    least = (can_double - 1) * share * 2 / 3 + share / 3
    assert report.range.low <= most
    assert least <= report.range.high
    assert report.forked_disasters > 0
    assert report.advice
    assert "different key" in report.advice.why


def test_long_answers_are_folded_and_a_late_refund_is_named() -> None:
    report = study(AgentProcess(Shopify, careless(Shopify())), Plan(100, 100, 5), 1)
    page = render(report)
    assert '<details class="saw"><summary>It was told: <span>{&quot;id&quot;' in page
    assert "The slow refund for #41" in page
