"""Ready-made worlds, by the name used on the command line."""

from forkodds.world import World
from forkodds.worlds.cloud import CloudCleanup
from forkodds.worlds.payments import PaymentCompany
from forkodds.worlds.payments.razorpay import Razorpay
from forkodds.worlds.payments.stripe import Stripe
from forkodds.worlds.refunds import RefundDesk, RefundDeskWithoutReferences

PAYMENTS: dict[str, type[PaymentCompany]] = {"razorpay": Razorpay, "stripe": Stripe}
"""Pretend payment companies. A settings file can give them other payments and failures."""

READY_MADE: dict[str, type[World]] = {
    "refunds": RefundDesk,
    "refunds-no-reference": RefundDeskWithoutReferences,
    "cloud-cleanup": CloudCleanup,
    **PAYMENTS,
}
