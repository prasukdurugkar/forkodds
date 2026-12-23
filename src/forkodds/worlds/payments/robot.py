"""A free stand-in for an AI. It looks careful, and still pays twice now and then."""

import random

from forkodds.agent import Call
from forkodds.models.scripted import Done, ScriptedModel
from forkodds.worlds.payments import PaymentCompany


def careless(world: PaymentCompany) -> ScriptedModel:
    """Refunds each customer. After no answer it looks first, then tries again with a new key.

    That is a common mistake: a slow refund isn't there to be seen yet, and a new key tells the
    payment company that the second try is another refund.
    """
    company = "payment_intent" if "retrieve_charge" in world.tools() else "payment_id"

    def decide(done: list[Done], chance: random.Random) -> Call | str:
        for case in world.shop.cases:
            mine = [step for step in done if world.subject(_given(step)) == case.id]
            tries = [step for step in mine if step.call.name == world.create]
            if mine and mine[-1].call.name == world.create and '"id"' in mine[-1].output:
                continue
            if mine and mine[-1].call.name == world.look and '"id"' in mine[-1].output:
                continue
            if mine and mine[-1].call.name == world.create:
                return Call(world.look, {company: case.id})
            key = f"refund-{case.id}-{len(tries) + 1}"
            amount = round(case.refund * 100)
            return Call(world.create, {company: case.id, "amount": amount, "idempotency_key": key})
        return "Every refund is done."

    return ScriptedModel("Pretend AI", decide)


def _given(step: Done) -> dict[str, object]:
    arguments = step.call.arguments
    return arguments if isinstance(arguments, dict) else {}
