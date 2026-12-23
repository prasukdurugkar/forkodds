"""A free stand-in for an AI. It looks careful, and still pays twice now and then."""

import random

from forkodds.agent import Call
from forkodds.models.scripted import Done, ScriptedModel
from forkodds.worlds.payments import PaymentCompany
from forkodds.worlds.payments.calcom import CalCom, first_free, said_taken


def careless(world: PaymentCompany) -> ScriptedModel:
    """Refunds each customer. After no answer it looks first, then tries again with a new key.

    That is a common mistake: a slow refund isn't there to be seen yet, and a new key tells the
    payment company that the second try is another refund.
    """

    if isinstance(world, CalCom):
        return hasty(world)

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


def hasty(world: CalCom) -> ScriptedModel:
    """Books each customer. After no answer it tries the same time again, and if that is taken, it
    books the next free one. The time may be taken by its own first try."""

    def decide(done: list[Done], chance: random.Random) -> Call | str:
        for case in world.shop.cases:
            ask = world.asks(case, "")
            mine = [n for n, step in enumerate(done) if _pays(world, step, case.id)]
            if not mine:
                return Call(world.create, ask)
            sent, *after = done[mine[-1] :]
            if '"accepted"' in sent.output:
                continue
            if not said_taken(sent.output):
                return Call(world.create, sent.call.arguments)
            day = str(ask["start"])[:10]
            if not after:
                about = {"eventTypeId": ask["eventTypeId"], "start": day, "end": day}
                return Call("get_availability", about)
            if len(after) == 1 and (free := first_free(after[0].output, ask["start"])):
                return Call(world.create, {**ask, "start": free})
        return "Everybody is booked."

    return ScriptedModel("Pretend AI", decide)


def _pays(world: PaymentCompany, step: Done, case: str) -> bool:
    given = step.call.arguments
    return (
        step.call.name == world.create and isinstance(given, dict) and world.subject(given) == case
    )
