"""What orders and bookings have in common: the system has no key that tells a second try apart.

One that was made twice can be cancelled again. It still counts as harm, because by then the
customer has two confirmations, and somebody may have packed the second order.
"""

import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any, ClassVar

from forkodds.world import AskTool
from forkodds.worlds.payments import BROKEN, PaymentCompany, Refund, Shop

Errors = Callable[[str], tuple[Any, int]]


class Placing(PaymentCompany):
    """A system in which an agent makes something for a customer, and can cancel it."""

    capped = one_at_a_time = waits_for_key = False
    guide = "ORDERS_AND_BOOKINGS"
    changes: ClassVar[tuple[str, ...]] = ()
    """The tools that change something that is already there."""

    def __init__(self, shop: Shop | None = None) -> None:
        super().__init__(shop)
        self.gone: set[str] = set()
        """What was cancelled."""
        self.harmed: set[str] = set()

    @property
    def keyless(self) -> str:  # type: ignore[override]
        return f"The public documentation of {self.brand} names no key"

    def active(self, payment: str) -> list[Refund]:
        return [r for r in self.refunds if r.payment == payment and r.id not in self.gone]

    def back(self, payment: str) -> int:
        return sum(made.amount for made in self.active(payment))

    def land(self, refund: Refund, note: str) -> None:
        super().land(refund, note)
        if self.back(refund.payment) > self.owed(refund.payment):
            self.harmed.add(refund.payment)

    def too_much(self, payment: str) -> str:
        return f"The customer now has more than one {self.thing}."

    def loss(self) -> float:
        return len(self.harmed)

    def problems(self) -> list[str]:
        short = sum(self.back(customer) < self.owed(customer) for customer in self.cases)
        who = f"1 {self.who[0]}" if short == 1 else f"{short} {self.who[1]}"
        return [f"{who} didn't get their {self.thing}"] if short else []

    def acts(self) -> Sequence[str]:
        return (self.create, *self.changes)

    def reference_of(self, tool: str) -> str:
        return ""


def created(
    tool: str, errors: Errors
) -> Callable[[AskTool, Mapping[str, str], Any], tuple[Any, int] | None]:
    """Answers a web request that makes something, with status 201."""

    def web(ask: AskTool, where: Mapping[str, str], body: Any) -> tuple[Any, int] | None:
        given = body if isinstance(body, Mapping) else {}
        outcome, output = ask(tool, {**given, **where})
        if outcome == "no_answer" and output != BROKEN:
            return None
        return errors(output) if outcome else (json.loads(output), 201)

    return web
