"""Ready-made worlds, by the name used on the command line."""

from forkodds.world import World
from forkodds.worlds.cloud import CloudCleanup
from forkodds.worlds.payments import PaymentCompany
from forkodds.worlds.payments.payouts import RazorpayPayouts
from forkodds.worlds.payments.razorpay import Razorpay
from forkodds.worlds.payments.shopify import Shopify
from forkodds.worlds.payments.stripe import Stripe
from forkodds.worlds.refunds import RefundDesk, RefundDeskWithoutReferences
from forkodds.worlds.support import RazorpayDesk

PAYMENTS: dict[str, type[PaymentCompany]] = {"razorpay": Razorpay, "stripe": Stripe}
"""Pretend payment companies. A settings file can give them other payments and failures."""

COMPANIES: dict[str, type[PaymentCompany]] = PAYMENTS | {
    "razorpay-payouts": RazorpayPayouts,
    "shopify": Shopify,
}
"""With those that send money in another way. The page doesn't know these."""

GUARDED: dict[str, type[PaymentCompany]] = PAYMENTS | {"razorpay-payouts": RazorpayPayouts}
"""Those that the guard can stand in front of."""

READY_MADE: dict[str, type[World]] = {
    "refunds": RefundDesk,
    "refunds-no-reference": RefundDeskWithoutReferences,
    "cloud-cleanup": CloudCleanup,
    **COMPANIES,
    "support": RazorpayDesk,
}
