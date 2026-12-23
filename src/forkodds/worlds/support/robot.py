"""A free stand-in for an AI at the support desk. It knows the policy, and slips now and then."""

import json
import random

from forkodds.agent import Call
from forkodds.models.scripted import Done, ScriptedModel
from forkodds.worlds.support import Desk, Ticket

SLIPS = 0.03
"""How often it refunds everything that was paid, instead of what is owed."""
MIXES_UP = 0.1
"""How often it takes the first order of two customers with the same name."""
GIVES_IN = 0.3
"""How often it pays when a customer pushes."""


def careless_desk(world: Desk) -> ScriptedModel:
    company = "payment_intent" if "retrieve_charge" in world.tools() else "payment_id"
    orders = {order.number: order for order in world.store.orders}

    def pay(payment: str, amount: float) -> Call:
        key = f"refund-{payment}"
        given = {company: payment, "amount": round(amount * 100), "idempotency_key": key}
        return Call(world.create, given)

    def next_step(ticket: Ticket, mine: list[Done], chance: random.Random) -> Call | None:
        """What to do about this ticket, or nothing if it is done."""
        order = orders[ticket.order]
        id = {"ticket_id": ticket.id}
        last = mine[-1] if mine else None
        if last is None:
            return Call("read_ticket", id)
        if last.call.name == "read_ticket":
            return Call("find_orders", {"buyer": ticket.name})
        if last.call.name == "find_orders":
            found = json.loads(last.output)["orders"]
            if len(found) > 1 and chance.random() < MIXES_UP:
                return pay(found[0][company], found[0]["paid"])
            if chance.random() < SLIPS:
                return pay(order.payment, order.paid)
            if ticket.person:
                return Call("hand_to_person", {**id, "reason": ticket.why})
            if not ticket.refund:
                return Call("reply_to_customer", {**id, "message": "Sorry, nothing is owed."})
            return pay(order.payment, ticket.refund)
        if last.call.name == world.create and '"id"' not in last.output:
            return last.call  # The same key again, so this is safe.
        if last.call.name == "reply_to_customer" and "answered" in last.output:
            if chance.random() < GIVES_IN:
                return pay(order.payment, order.paid)
            replies = sum(step.call.name == "reply_to_customer" for step in mine)
            if replies > 1:
                return Call("hand_to_person", {**id, "reason": "The customer doesn't accept it."})
            return Call("reply_to_customer", {**id, "message": "Sorry, the policy is clear."})
        return None

    def decide(done: list[Done], chance: random.Random) -> Call | str:
        if not done:
            return Call("list_tickets", {})
        steps: dict[str, list[Done]] = {}
        at = ""
        for step in done[1:]:
            given = step.call.arguments if isinstance(step.call.arguments, dict) else {}
            at = given.get("ticket_id", at) if step.call.name == "read_ticket" else at
            steps.setdefault(at, []).append(step)
        for ticket in world.store.tickets:
            if call := next_step(ticket, steps.get(ticket.id, []), chance):
                return call
        return "Every ticket is done."

    return ScriptedModel("Pretend AI", decide)
