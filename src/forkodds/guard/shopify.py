"""What the guard has to know about Shopify.

Shopify has one address for everything, and the agent writes its own GraphQL. So the guard reads
the request: questions go through as they are, and of all changes only ``refundCreate`` does. The
guard sends its own version of that, with its own key, and afterwards asks Shopify for just the
fields that the agent wanted to see. So the agent gets the answer in the shape that it expects,
also when the refund went out long before.

Shopify remembers a key for 24 hours. A refund has no place for hidden notes, so the guard's mark
goes at the end of the note that people see.
"""

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar

from graphql import (
    DocumentNode,
    FieldNode,
    FragmentDefinitionNode,
    FragmentSpreadNode,
    GraphQLError,
    Node,
    OperationDefinitionNode,
    OperationType,
    VariableNode,
    parse,
    print_ast,
    value_from_ast_untyped,
)

from forkodds.guard.companies import (
    Answer,
    Asked,
    BadRequest,
    Call,
    Company,
    Payment,
    claim_from,
)

VERSION = "2026-10"
MOST = 30
"""Of an order's refunds. More would cost too much of what Shopify allows for one question."""
MONEY = "presentmentMoney { amount currencyCode }"
REFUND = f"""id createdAt note
transactions(first: 5) {{ nodes {{ kind status amountSet {{ {MONEY} }} }} }}"""
FIND = f"""query ($id: ID!) {{
  order(id: $id) {{ id createdAt totalReceivedSet {{ {MONEY} }} }}
}}"""
LIST = f"""query ($id: ID!) {{
  order(id: $id) {{ id refunds(first: {MOST}) {{ {REFUND} }} }}
}}"""
CREATE = f"""mutation ($input: RefundInput!, $key: String!) {{
  refundCreate(input: $input) @idempotent(key: $key) {{
    refund {{ {REFUND} }}
    userErrors {{ field message }}
  }}
}}"""
MARK = re.compile(r"fo-[0-9a-f]{32}")
CLAIM = re.compile(r"\bclaim:\s*([\w#./-]{1,100})", re.IGNORECASE)
ORDER = "gid://shopify/Order/"
MAY_SEND = (
    "orderId", "note", "notify", "currency", "transactions", "refundLineItems", "shipping",
    "refundDuties", "discrepancyReason",
)  # fmt: skip
BUSY = "currently in progress"


class Shopify(Company):
    name = "Shopify"
    address = ""  # Each shop has its own.
    key_names = ("SHOPIFY_ACCESS_TOKEN",)
    other_key_names = ("SHOPIFY_CLIENT_ID", "SHOPIFY_CLIENT_SECRET")
    remembers = 23 * 3600.0  # An hour less than Shopify promises.
    account_header = ""
    key_header = ""
    whom = "this order"
    agent_key_header = "X-Shopify-Access-Token"
    creates = re.compile(r"/admin/api/([0-9]{4}-[0-9]{2}|unstable)/graphql\.json")
    lookups = ()
    most = MOST
    tool: ClassVar[str] = "create_refund"

    def hello(self, accounts: Sequence[str]) -> Call:
        return _ask('query { orders(first: 1, query: "name:0") { nodes { id } } }', {})

    # What the agent wrote.

    def looks(self, body: bytes, kind: str) -> bytes | None:
        document, operation, variables, given = _read(body, kind)
        if operation.operation != OperationType.QUERY:
            return None
        # Written again, so that Shopify reads exactly what the guard has read.
        sent = {"query": print_ast(document), "variables": variables}
        if given.get("operationName"):
            sent["operationName"] = given["operationName"]
        return json.dumps(sent, ensure_ascii=False).encode()

    def asked(self, path: str, body: bytes, kind: str, headers: Mapping[str, str]) -> Asked:
        document, operation, variables, _ = _read(body, kind)
        field = _only_refund(operation)
        values = {argument.name.value: argument.value for argument in field.arguments or ()}
        try:
            given = value_from_ast_untyped(values["input"], _with_usual(operation, variables))
        except (KeyError, GraphQLError):
            given = None
        if not isinstance(given, dict):
            raise BadRequest("refundCreate needs an input.")
        for key in given:
            if key == "allowOverRefunding" and not given[key]:
                continue
            if key not in MAY_SEND:
                raise BadRequest(f"The guard doesn't pass on {str(key)[:60]}.")
        given.pop("allowOverRefunding", None)
        order = str(given.get("orderId", ""))
        if not re.fullmatch(rf"{ORDER}[0-9]{{1,30}}", order):
            raise BadRequest(f"orderId must look like {ORDER}123.")
        note = str(given.get("note") or "")
        if MARK.search(note):
            given["note"] = MARK.sub("", note).strip()
        said = CLAIM.search(note)
        more = {"input": {k: v for k, v in given.items() if v is not None}}
        return Asked(
            order.removeprefix(ORDER),
            _amount(given, order),
            more,
            claim_from(said[1].rstrip(".") if said else ""),
            wanted=_wanted(document, field, variables),
        )

    # What the guard asks.

    def find(self, payment: str) -> Call:
        return _ask(FIND, {"id": f"{ORDER}{payment}"})

    def refunds_of(self, payment: str, since: float) -> Call:
        return _ask(LIST, {"id": f"{ORDER}{payment}"})

    def read_payment(self, found: Mapping[str, Any]) -> Payment:
        order = found["data"]["order"]
        if order is None:
            raise BadRequest("Shopify has no order with this orderId.")
        paid = order["totalReceivedSet"]["presentmentMoney"]
        made = datetime.fromisoformat(order["createdAt"]).timestamp()
        id = str(order["id"]).removeprefix(ORDER)
        return Payment(id, _cents(paid["amount"]), str(paid["currencyCode"]), made, ())

    def items(self, listed: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        return [_plain(refund) for refund in listed["data"]["order"]["refunds"]]

    def create(self, payment: str, amount: int, more: Mapping[str, Any], key: str) -> Call:
        given = dict(more.get("input") or {})
        note = f"{given.get('note') or ''} [{key}]".strip()
        return _ask(CREATE, {"input": {**given, "note": note}, "key": key})

    def stamp_of(self, refund: Mapping[str, Any]) -> str:
        found = MARK.findall(str(refund.get("note") or ""))
        return found[-1] if found else ""

    def claim_of(self, refund: Mapping[str, Any]) -> str:
        found = CLAIM.search(str(refund.get("note") or ""))
        return claim_from(found[1].rstrip(".")) if found else ""

    def about(self, more: Mapping[str, Any]) -> str:
        return str((more.get("input") or {}).get("note") or "")

    # What Shopify says. It answers errors with status 200 too.

    def read_answer(self, answer: Answer) -> Answer:
        body = answer.body
        if not isinstance(body, Mapping) or answer.status >= 300:
            return answer
        if problems := body.get("errors"):
            return Answer(_status(problems), body)
        data = body.get("data")
        for made in data.values() if isinstance(data, Mapping) else ():
            if not isinstance(made, Mapping):
                continue
            if made.get("refund"):
                return Answer(200, _plain(made["refund"]))
            if refused := made.get("userErrors"):
                busy = any(BUSY in str(each.get("message")) for each in refused)
                return Answer(409 if busy else 422, {"userErrors": refused})
        return answer  # Without a refund in it, the guard doesn't count it as sent.

    def show(self, refund: Mapping[str, Any], asked: Asked) -> Call | None:
        if not asked.wanted.get("query"):
            return None
        return _ask(asked.wanted["query"], {**asked.wanted["variables"], "forkodds": refund["id"]})

    def reply(self, kept: Any, shown: Answer | None, asked: Asked) -> Any:
        """The answer in the shape that the agent asked for."""
        found = shown.body.get("data") if shown and isinstance(shown.body, Mapping) else None
        found = found if isinstance(found, Mapping) else {}
        problems = kept.get("userErrors") if isinstance(kept, Mapping) else None
        payload: dict[str, Any] = {}
        for name, what in asked.wanted["fields"].items():
            if what == "userErrors":
                payload[name] = problems or []
            elif what == "__typename":
                payload[name] = "RefundCreatePayload"
            elif problems:
                payload[name] = None
            elif what == "refund":
                # If Shopify doesn't answer this time, what the guard knows must do.
                payload[name] = found.get(name) or dict(kept)
            else:
                payload[name] = (found.get(name) or {}).get("order")
        return {"data": {asked.wanted["name"]: payload}}

    def refusal(self, text: str, code: str, status: int) -> Answer:
        # Shopify answers with 200 as well, and its libraries hide the text of any other status.
        problem = {"message": text, "extensions": {"code": code}}
        refused = {"refund": None, "order": None, "userErrors": [{"field": None, "message": text}]}
        body = {"errors": [problem], "data": {"refundCreate": refused}}
        return Answer(status if status in (401, 413) else 200, body)


def _ask(query: str, variables: Mapping[str, Any]) -> Call:
    body = json.dumps({"query": query, "variables": variables}, ensure_ascii=False).encode()
    return Call("POST", f"/admin/api/{VERSION}/graphql.json", "", body, "application/json")


def _read(
    body: bytes, kind: str
) -> tuple[DocumentNode, OperationDefinitionNode, dict[str, Any], dict[str, Any]]:
    """The request, and the one operation in it that Shopify would run."""
    if "json" not in kind:
        raise BadRequest("Send the query as JSON.")
    try:
        given = json.loads(body)
        document = parse(given["query"], max_tokens=5_000)
    except GraphQLError as problem:
        raise BadRequest(f"The query can't be read: {problem.message}") from None
    except (ValueError, KeyError, TypeError):
        raise BadRequest('Send JSON with a "query" in it.') from None
    except RecursionError:
        raise BadRequest("The query is too deep.") from None
    name = given.get("operationName")
    operations = [d for d in document.definitions if isinstance(d, OperationDefinitionNode)]
    if name:
        operations = [o for o in operations if o.name and o.name.value == name]
    if len(operations) != 1:
        raise BadRequest("Send one operation at a time, or say which one with operationName.")
    variables = given.get("variables") or {}
    if not isinstance(variables, dict):
        raise BadRequest("variables must be an object.")
    return document, operations[0], variables, given


def _only_refund(operation: OperationDefinitionNode) -> FieldNode:
    fields = operation.selection_set.selections
    first = fields[0] if len(fields) == 1 else None
    if operation.operation != OperationType.MUTATION or not isinstance(first, FieldNode):
        raise BadRequest("The guard only lets one refundCreate through at a time.")
    if first.name.value != "refundCreate":
        raise BadRequest(
            f"The guard only lets refunds and questions through, so {first.name.value[:60]} was "
            "not sent to Shopify."
        )
    if any(d.name.value in ("skip", "include") for d in first.directives or ()):
        raise BadRequest("The guard doesn't pass on @skip or @include for a refund.")
    return first


def _with_usual(operation: OperationDefinitionNode, variables: Mapping[str, Any]) -> dict[str, Any]:
    """The variables, and what the query itself sets for those that weren't sent."""
    usual = {
        each.variable.name.value: value_from_ast_untyped(each.default_value)
        for each in operation.variable_definitions or ()
        if each.default_value
    }
    return usual | dict(variables)


def _amount(given: Mapping[str, Any], order: str) -> int:
    moves = given.get("transactions")
    if not moves or not isinstance(moves, list):
        raise BadRequest(
            "Without transactions, Shopify returns no money, and still says that it worked. Send "
            "the amount in transactions."
        )
    total = 0
    for move in moves:
        if not isinstance(move, dict) or move.get("kind") != "REFUND":
            raise BadRequest("Each transaction must be an object with the kind REFUND.")
        if move.get("orderId") != order:
            raise BadRequest("Each transaction must have the same orderId as the refund.")
        total += _cents(move.get("amount"))
    return total


def _cents(amount: object) -> int:
    try:
        cents = Decimal(str(amount)) * 100
        if cents.is_finite() and 0 <= cents < 10**12 and cents == cents.to_integral_value():
            return int(cents)
    except InvalidOperation:
        pass
    raise BadRequest("amount must be a number with at most two decimals, such as 24.00.")


def _wanted(
    document: DocumentNode, field: FieldNode, variables: Mapping[str, Any]
) -> dict[str, Any]:
    """Which fields the agent wants to see, and a question to Shopify that gets just those."""
    fields: dict[str, str] = {}
    parts = []
    for each in field.selection_set.selections if field.selection_set else ():
        what = each.name.value if isinstance(each, FieldNode) else ""
        if what not in ("refund", "order", "userErrors", "__typename"):
            raise BadRequest("Ask refundCreate for refund, order and userErrors only.")
        assert isinstance(each, FieldNode)
        name = each.alias.value if each.alias else what
        if name in fields:
            raise BadRequest(f"{name} is there twice.")
        fields[name] = what
        if what in ("refund", "order") and each.selection_set:
            inside = print_ast(each.selection_set)
            inside = inside if what == "refund" else f"{{ order {inside} }}"
            parts.append(f"{name}: node(id: $forkodds) {{ ... on Refund {inside} }}")
    own = {"name": field.alias.value if field.alias else "refundCreate", "fields": fields}
    if not parts:
        return own
    query = "\n".join(parts)
    fragments = {
        d.name.value: d for d in document.definitions if isinstance(d, FragmentDefinitionNode)
    }
    used, names = _uses(parse(f"{{ {query} }}"), fragments)
    declared = {
        each.variable.name.value: print_ast(each)
        for definition in document.definitions
        if isinstance(definition, OperationDefinitionNode)
        for each in definition.variable_definitions or ()
    }
    if not names <= declared.keys() or "forkodds" in declared:
        raise BadRequest("The query uses a variable that it doesn't declare.")
    head = ", ".join(["$forkodds: ID!", *(declared[name] for name in sorted(names))])
    text = "\n".join([f"query ({head}) {{ {query} }}", *(print_ast(f) for f in used)])
    kept = {name: variables[name] for name in names if name in variables}
    return {**own, "query": text, "variables": kept}


def _uses(
    start: Node, fragments: Mapping[str, FragmentDefinitionNode]
) -> tuple[list[FragmentDefinitionNode], set[str]]:
    """The fragments and variables that a part of a query needs."""
    used: dict[str, FragmentDefinitionNode] = {}
    names: set[str] = set()
    open_: list[Node] = [start]
    while open_:
        for node in _inside(open_.pop()):
            if isinstance(node, VariableNode):
                names.add(node.name.value)
            elif isinstance(node, FragmentSpreadNode) and node.name.value not in used:
                if node.name.value not in fragments:
                    raise BadRequest(f"The query has no fragment {node.name.value[:60]}.")
                used[node.name.value] = fragments[node.name.value]
                open_.append(used[node.name.value])
    return list(used.values()), names - {"forkodds"}


def _inside(node: Node) -> Iterator[Node]:
    yield node
    for key in node.keys:
        value = getattr(node, key, None)
        for each in value if isinstance(value, list | tuple) else (value,):
            if isinstance(each, Node):
                yield from _inside(each)


def _plain(refund: Mapping[str, Any]) -> dict[str, Any]:
    """A refund like other companies show it. What counts is the money that moved, or will."""
    listed = refund.get("transactions")
    if isinstance(listed, Mapping):
        nodes = listed.get("nodes") or [e.get("node") for e in listed.get("edges") or ()]
    else:
        nodes = listed or []
    moves = [each for each in nodes if isinstance(each, Mapping)]
    good = [move for move in moves if move.get("status") not in ("FAILURE", "ERROR")]
    amount = 0
    for move in good:
        money = (move.get("amountSet") or {}).get("presentmentMoney") or {}
        amount += _cents(money.get("amount") or 0)
    return {
        "id": str(refund.get("id") or "?"),
        "note": refund.get("note") or "",
        "createdAt": refund.get("createdAt"),
        "amount": amount,
        "status": "failed" if moves and not good else "succeeded",
    }


def _status(problems: Any) -> int:
    """What an error means for the money. Only some prove that nothing was done."""
    codes = set()
    for each in problems if isinstance(problems, list) else ():
        inside = each.get("extensions") if isinstance(each, Mapping) else None
        codes.add(str((inside or {}).get("code") or ""))
    if codes == {"THROTTLED"}:
        return 429
    if not codes or codes & {"", "INTERNAL_SERVER_ERROR", "TIMEOUT", "THROTTLED"}:
        return 500
    return 403 if codes == {"ACCESS_DENIED"} else 400
