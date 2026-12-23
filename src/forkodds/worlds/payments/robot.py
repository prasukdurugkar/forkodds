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

    def decide(done: list[Done], chance: random.Random) -> Call | str:
        for case in world.shop.cases:
            tries = [n for n, step in enumerate(done) if _pays(world, step, case.id)]
            if tries:
                sent, *after = done[tries[-1] :]
                looked = after[0] if after and after[0].call.name == world.look else None
                if world.done(case, (looked or sent).output):
                    continue
                if looked is None:
                    return Call(world.look, world.looks(case))
            return Call(world.create, world.asks(case, f"refund-{case.id}-{len(tries) + 1}"))
        return f"Every {world.thing} is done."

    return ScriptedModel("Pretend AI", decide)


def _pays(world: PaymentCompany, step: Done, case: str) -> bool:
    given = step.call.arguments
    return (
        step.call.name == world.create and isinstance(given, dict) and world.subject(given) == case
    )
