"""Answers GraphQL requests the way Shopify's Admin API does, for the parts that refunds need.

Agents write their own queries, so a small copy of Shopify's schema runs them. It has the fields
that Shopify documents for orders, refunds and cancelling, but not all of them. A field that is
missing here gives the same kind of error as one that doesn't exist.

This doesn't know any orders. It asks the pretend Shopify through the same tools that an AI would
use, so the report shows the same steps.
"""

import json
import re
from collections.abc import Callable, Mapping
from typing import Any

from graphql import (
    GraphQLError,
    GraphQLResolveInfo,
    build_schema,
    get_directive_values,
    graphql_sync,
)

from forkodds.world import AskTool

Info = GraphQLResolveInfo[Any]

SCHEMA = build_schema("""
directive @idempotent(key: String!) on FIELD
scalar DateTime
scalar Money
scalar Decimal
schema { query: QueryRoot mutation: Mutation }

type QueryRoot {
  order(id: ID!): Order
  orders(first: Int, last: Int, after: String, before: String, query: String,
         sortKey: String, reverse: Boolean): OrderConnection!
  job(id: ID!): Job
  node(id: ID!): Node
}
type Mutation {
  refundCreate(input: RefundInput!): RefundCreatePayload
  orderCancel(orderId: ID!, reason: OrderCancelReason!, restock: Boolean!, refund: Boolean,
              refundMethod: OrderCancelRefundMethodInput, notifyCustomer: Boolean,
              staffNote: String): OrderCancelPayload
}
interface Node { id: ID! }
type PageInfo { hasNextPage: Boolean! hasPreviousPage: Boolean! startCursor: String
                endCursor: String }
type MoneyV2 { amount: Decimal! currencyCode: String! }
type MoneyBag { shopMoney: MoneyV2! presentmentMoney: MoneyV2! }
type OrderConnection { nodes: [Order!]! edges: [OrderEdge!]! pageInfo: PageInfo! }
type OrderEdge { node: Order! cursor: String! }
type Order implements Node {
  id: ID! name: String! createdAt: DateTime! email: String currencyCode: String!
  displayFinancialStatus: String cancelledAt: DateTime refundable: Boolean!
  totalPriceSet: MoneyBag! totalReceivedSet: MoneyBag! totalRefundedSet: MoneyBag!
  netPaymentSet: MoneyBag!
  transactions(first: Int, capturable: Boolean): [OrderTransaction!]!
  refunds(first: Int): [Refund!]!
  suggestedRefund(suggestFullRefund: Boolean, refundLineItems: [RefundLineItemInput!],
                  refundShipping: Boolean, shippingAmount: Money): SuggestedRefund
}
type OrderTransaction implements Node {
  id: ID! kind: String! status: String! gateway: String createdAt: DateTime!
  amountSet: MoneyBag! parentTransaction: OrderTransaction
}
type OrderTransactionConnection {
  nodes: [OrderTransaction!]! edges: [OrderTransactionEdge!]! pageInfo: PageInfo!
}
type OrderTransactionEdge { node: OrderTransaction! cursor: String! }
type Refund implements Node {
  id: ID! createdAt: DateTime note: String totalRefundedSet: MoneyBag! order: Order!
  transactions(first: Int, last: Int, after: String, before: String): OrderTransactionConnection!
}
type SuggestedRefund {
  amountSet: MoneyBag! maximumRefundableSet: MoneyBag!
  suggestedTransactions: [SuggestedOrderTransaction!]!
}
type SuggestedOrderTransaction {
  gateway: String kind: String! amountSet: MoneyBag! parentTransaction: OrderTransaction
}
type Job { id: ID! done: Boolean! }
type UserError { field: [String!] message: String! }
type OrderCancelUserError { field: [String!] message: String! code: String }
type RefundCreatePayload { refund: Refund order: Order userErrors: [UserError!]! }
type OrderCancelPayload {
  job: Job orderCancelUserErrors: [OrderCancelUserError!]! userErrors: [UserError!]!
}
enum OrderCancelReason { CUSTOMER DECLINED FRAUD INVENTORY OTHER STAFF }
enum OrderTransactionKind { REFUND SALE CAPTURE AUTHORIZATION VOID CHANGE SUGGESTED_REFUND }
enum RefundLineItemRestockType { CANCEL LEGACY_RESTOCK NO_RESTOCK RETURN }
enum OrderAdjustmentInputDiscrepancyReason { CUSTOMER DAMAGE OTHER RESTOCK }
input OrderCancelRefundMethodInput { originalPaymentMethodsRefund: Boolean }
input RefundInput {
  orderId: ID! note: String notify: Boolean currency: String processedAt: DateTime
  transactions: [OrderTransactionInput!] refundLineItems: [RefundLineItemInput!]
  shipping: ShippingRefundInput allowOverRefunding: Boolean
  discrepancyReason: OrderAdjustmentInputDiscrepancyReason
}
input ShippingRefundInput { amount: Money fullRefund: Boolean }
input OrderTransactionInput {
  orderId: ID! amount: Money! gateway: String! kind: OrderTransactionKind! parentId: ID
}
input RefundLineItemInput {
  lineItemId: ID! quantity: Int! restockType: RefundLineItemRestockType locationId: ID
}
""")
NO_KEY = "The @idempotent directive is required for this mutation but was not provided."
COST = {
    "cost": {
        "requestedQueryCost": 10,
        "actualQueryCost": 10,
        "throttleStatus": {
            "maximumAvailable": 2000.0,
            "currentlyAvailable": 1990,
            "restoreRate": 100.0,
        },
    }
}
TROUBLE = {
    "errors": [
        {
            "message": "Internal error. Looks like something went wrong on our end.",
            "extensions": {"code": "INTERNAL_SERVER_ERROR"},
        }
    ]
}


def answer(ask: AskTool, where: Mapping[str, str], body: Any) -> tuple[Any, int] | None:
    """The body and status of Shopify's answer, or nothing when it stays silent."""
    query = body.get("query") if isinstance(body, Mapping) else None
    if not isinstance(query, str):
        return {"errors": {"query": "Required parameter missing or invalid"}}, 400
    shop = _Shop(ask)
    result = graphql_sync(
        SCHEMA,
        query,
        shop.root(),
        variable_values=body.get("variables") or {},
        operation_name=body.get("operationName"),
    )
    if shop.broken:
        # An error can also come after a change was made.
        return None if shop.broken == "no_answer" else (TROUBLE, 200)
    said: dict[str, Any] = {}
    if result.errors:
        said["errors"] = [error.formatted for error in result.errors]
    if result.data is not None:
        said["data"] = result.data
    return said | {"extensions": COST}, 200


class _Shop:
    """One request. It may ask for several orders, and then each is a step of the run."""

    def __init__(self, ask: AskTool) -> None:
        self._ask = ask
        self.broken = ""

    def root(self) -> dict[str, Any]:
        return {
            "order": lambda info, id: self.order(id),
            "node": lambda info, id: self.node(id),
            "job": lambda info, id: self.job(id),
            "orders": self.orders,
            "refundCreate": self.refund,
            "orderCancel": self.cancel,
        }

    def tool(self, name: str, **given: Any) -> tuple[dict[str, Any] | None, str]:
        """What the tool returned, or else why it didn't."""
        outcome, output = self._ask(name, given)
        if outcome == "no_answer":
            self.broken = "error" if output.startswith("The server had an error") else "no_answer"
        elif outcome == "error":
            self.broken = "error"
        if outcome:
            return None, output.removeprefix("error: ")
        return json.loads(output), ""

    def order(self, asked: str) -> dict[str, Any] | None:
        found, _ = self.tool("get_order", order=asked)
        return self.shape(found) if found else None

    def node(self, id: str) -> dict[str, Any] | None:
        if "/Refund/" in id:
            order, _ = self.tool("get_order", order=id)
            mine = [each for each in (order or {}).get("refunds", []) if each["id"] == id]
            shaped = lambda info: self.shape(order) if order else None  # noqa: E731
            return {"__typename": "Refund", **_refund(mine[0], shaped)} if mine else None
        found = self.order(id) if "/Order/" in id else None
        return {"__typename": "Order", **found} if found else None

    def job(self, id: str) -> dict[str, Any] | None:
        found = self.order(id)
        return {"id": id, "done": bool(found["cancelledAt"])} if found else None

    def orders(self, info: Info, query: str = "", **page: Any) -> Any:
        """Only by number. A list of everything isn't what a refund needs."""
        name = re.search(r"(?:name:)?\s*[\"']?#?(\w+)[\"']?", query or "")
        if name is None or (":" in query and "name:" not in query):
            raise GraphQLError('This pretend Shopify only finds orders by query: "name:1001"')
        found = self.order(f"#{name[1]}")
        return _pages([found] if found else [])(info)

    def refund(self, info: Info, input: dict[str, Any]) -> Any:
        directive = SCHEMA.get_directive("idempotent")
        assert directive
        key = get_directive_values(directive, info.field_nodes[0], info.variable_values)
        if not key:
            raise GraphQLError(NO_KEY, extensions={"code": "BAD_REQUEST"})
        moves = input.get("transactions") or []
        wrong = next((move for move in moves if move["kind"] != "REFUND"), None)
        if wrong:
            return _refused("Transaction kind must be REFUND")
        # Without a transaction Shopify makes a refund that returns no money, and says it worked.
        total = sum((_number(move["amount"]) for move in moves), 0.0)
        given = {
            "order": input["orderId"],
            "amount": f"{total:.2f}",
            "idempotency_key": key["key"],
            "note": input.get("note") or "",
        }
        if input.get("allowOverRefunding"):
            given["allow_over_refunding"] = True
        made, why = self.tool("create_refund", **given)
        if made is None:
            return _refused(why)
        order = lambda info: self.order(input["orderId"])  # noqa: E731
        return {"refund": _refund(made, order), "order": order, "userErrors": []}

    def cancel(
        self,
        info: Info,
        orderId: str,
        refund: bool | None = None,
        refundMethod: dict[str, Any] | None = None,
        **_: Any,
    ) -> Any:
        back = bool((refundMethod or {}).get("originalPaymentMethodsRefund", refund))
        made, why = self.tool("cancel_order", order=orderId, refund=back)
        problems = [{"field": ["orderId"], "message": why, "code": "INVALID"}] if why else []
        return {
            "job": made["job"] if made else None,
            "orderCancelUserErrors": problems,
            "userErrors": problems,
        }

    def shape(self, found: dict[str, Any]) -> dict[str, Any]:
        """The order, with the lists that a query can ask a part of."""
        sale = found["transactions"][0]
        paid_back = [move | {"parentTransaction": sale} for move in found["transactions"][1:]]
        shaped = dict(found)
        shaped["transactions"] = _first([sale, *paid_back])
        shaped["refunds"] = _first([_refund(r, lambda info: shaped) for r in found["refunds"]])
        shaped["suggestedRefund"] = lambda info, suggestFullRefund=False, **_: _suggest(
            found, bool(suggestFullRefund)
        )
        return shaped


def _refused(why: str) -> dict[str, Any]:
    return {"refund": None, "order": None, "userErrors": [{"field": None, "message": why}]}


def _refund(made: dict[str, Any], order: Callable[[Any], Any]) -> dict[str, Any]:
    return made | {"transactions": _pages(made["transactions"]), "order": order}


def _suggest(order: dict[str, Any], full: bool) -> dict[str, Any]:
    left = order["netPaymentSet"]
    none = {kind: money | {"amount": "0.00"} for kind, money in left.items()}
    sale = order["transactions"][0]
    move = {
        "gateway": sale["gateway"],
        "kind": "SUGGESTED_REFUND",
        "amountSet": left,
        "parentTransaction": sale,
    }
    return {
        "amountSet": left if full else none,
        "maximumRefundableSet": left,
        "suggestedTransactions": [move] if full else [],
    }


def _first(items: list[Any]) -> Callable[..., list[Any]]:
    return lambda info, first=None, **_: items[:first]


def _pages(items: list[Any]) -> Callable[..., dict[str, Any]]:
    def page(info: Any, first: int | None = None, last: int | None = None, **_: Any) -> Any:
        some = items[-last:] if last else items[:first]
        cursors = [str(number) for number in range(1, len(some) + 1)]
        return {
            "nodes": some,
            "edges": [{"node": n, "cursor": c} for n, c in zip(some, cursors, strict=True)],
            "pageInfo": {
                "hasNextPage": len(some) < len(items) and not last,
                "hasPreviousPage": bool(last) and len(some) < len(items),
                "startCursor": cursors[0] if cursors else None,
                "endCursor": cursors[-1] if cursors else None,
            },
        }

    return page


def _number(amount: object) -> float:
    try:
        return float(str(amount))
    except ValueError:
        raise GraphQLError(f"Invalid money amount: {amount}") from None
