"""Ready-made worlds, by the name used on the command line."""

from forkodds.world import World
from forkodds.worlds.cloud import CloudCleanup
from forkodds.worlds.payments import PaymentCompany
from forkodds.worlds.payments.calcom import CalCom
from forkodds.worlds.payments.payouts import RazorpayPayouts
from forkodds.worlds.payments.razorpay import Razorpay
from forkodds.worlds.payments.shopify import Shopify
from forkodds.worlds.payments.stripe import Stripe
from forkodds.worlds.payments.woocommerce import WooCommerce
from forkodds.worlds.refunds import RefundDesk, RefundDeskWithoutReferences
from forkodds.worlds.support import RazorpayDesk

PAYMENTS: dict[str, type[PaymentCompany]] = {"razorpay": Razorpay, "stripe": Stripe}
"""Pretend payment companies. A settings file can give them other payments and failures."""

COMPANIES: dict[str, type[PaymentCompany]] = PAYMENTS | {
    "razorpay-payouts": RazorpayPayouts,
    "shopify": Shopify,
    "woocommerce": WooCommerce,
    "cal-com": CalCom,
}
"""With other systems in which the same thing can be done twice. The page doesn't know these."""

READY_MADE: dict[str, type[World]] = {
    "refunds": RefundDesk,
    "refunds-no-reference": RefundDeskWithoutReferences,
    "cloud-cleanup": CloudCleanup,
    **COMPANIES,
    "support": RazorpayDesk,
}
