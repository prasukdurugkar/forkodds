"""The company's own rules for refunds, from the [guard] part of a settings file."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from forkodds.guard.companies import Company, Razorpay, RazorpayPayouts, Stripe
from forkodds.guard.shopify import Shopify
from forkodds.settings import Section, read_toml
from forkodds.words import SIGNS
from forkodds.world import WorldError

COMPANIES: dict[str, type[Company]] = {
    "stripe": Stripe,
    "razorpay": Razorpay,
    "razorpay-payouts": RazorpayPayouts,
    "shopify": Shopify,
}
NAMES = {
    "stripe": "Stripe",
    "razorpay": "Razorpay",
    "razorpay-payouts": "RazorpayX payouts",
    "shopify": "Shopify",
}
LOCAL = ("127.0.0.1", "localhost", "::1")


@dataclass(frozen=True)
class Rules:
    """Amounts are in the smallest unit, such as cents."""

    company: str
    currency: str
    ask_above: int
    """A person has to agree to anything bigger."""
    a_day: int
    """All refunds of 24 hours together. After that, a person has to agree to each."""
    refunds_a_day: int = 200
    ask_after_days: float = 0
    """A person has to agree to refunds of payments older than this. 0 means any age is fine."""
    once: bool = True
    """A person has to agree to a second refund of the same payment."""
    again_after_days: float = 3
    """Only for payouts. After this many days, the same person can be paid again like the first
    time. Until then, the same amount without another reference is a repeat."""
    only_watch: bool = False
    """Pass everything on as it is, and only note what would have been stopped."""
    address: str = ""
    """Another address than the company's own, for trying the guard out."""
    tell: str = ""
    """The environment variable with a web address that gets a message when a person is needed."""
    page: str = ""
    """Where people open the page of the guard. It is added to those messages."""
    answer_within: float = 25
    """In seconds. How long an agent waits while the guard finds out what happened."""
    accounts: tuple[str, ...] = ()
    """Other companies' accounts that a platform refunds for. Any other account is refused."""

    def make_company(self) -> Company:
        return COMPANIES[self.company]()

    def show(self, amount: int) -> str:
        return show(amount, self.currency)


def show(amount: int, currency: str) -> str:
    if currency not in SIGNS:
        return f"{amount:,} of the smallest unit of {currency}"  # Yen, for one, has no cents.
    whole = f"{amount / 100:,.2f}".removesuffix(".00")
    return f"{SIGNS[currency]}{whole}"


def read_rules(file: Path) -> Rules:
    root = read_toml(file)
    if "guard" not in root:
        raise WorldError(f"{file.name} has no [guard] part. {EXAMPLE}")
    return rules_from(root.section("guard"))


def rules_from(s: Section) -> Rules:
    company = s.choice("company", NAMES)
    currency = s.text("currency", "INR" if company.startswith("razorpay") else "USD").upper()
    if currency not in SIGNS:
        known = ", ".join(SIGNS)
        raise s.wrong("currency", f"must be one of: {known}. Others aren't supported yet")
    address = s.text("address", "").rstrip("/")
    if address:
        parts = urlsplit(address)
        if parts.scheme != "https" and parts.hostname not in LOCAL:
            raise s.wrong("address", "must start with https://, because your key goes there")
    accounts = tuple(s.words("accounts", []))
    kind = COMPANIES[company]
    if kind.renews:
        if not accounts:
            raise s.wrong("accounts", "must list the account numbers that payouts may come from")
        if "ask_after_days" in s:
            raise s.wrong("ask_after_days", "is about old payments, so it can't be used here")
    elif "again_after_days" in s:
        raise s.wrong("again_after_days", "is only for payouts")
    rules = Rules(
        company=company,
        currency=currency,
        ask_above=round(s.number("ask_above", low=0) * 100),
        a_day=round(s.number("a_day", low=0) * 100),
        refunds_a_day=int(s.number(f"{kind.thing}s_a_day", 200, 0)),
        ask_after_days=s.number("ask_after_days", 0),
        once=_yes(s, "once", True),
        again_after_days=s.number("again_after_days", 3, 0, 25),
        only_watch=_yes(s, "only_watch", False),
        address=address,
        tell=s.text("tell", ""),
        page=s.text("page", "").rstrip("/"),
        answer_within=s.number("answer_within", 25, 1, 300),
        accounts=accounts,
    )
    s.done()
    return rules


def _yes(s: Section, key: str, usual: bool) -> bool:
    value = s.raw(key, usual)
    if not isinstance(value, bool):
        raise s.wrong(key, "must be true or false")
    return value


def read_keys(company: Company, environment: Mapping[str, str] = os.environ) -> dict[str, str]:
    for names in (company.key_names, company.other_key_names):
        if names and all(environment.get(name, "").strip() for name in names):
            return {name: environment[name].strip() for name in names}
    missing = [name for name in company.key_names if not environment.get(name, "").strip()]
    if company.other_key_names:
        missing[-1] += f" (or {' and '.join(company.other_key_names)})"
    if missing:
        raise WorldError(
            f"Set {' and '.join(missing)} where the guard runs. It keeps your {company.name} key, "
            "so that your agent never has it."
        )
    raise AssertionError(company.key_names)


EXAMPLE = """Add this, with your own numbers:

[guard]
company = "stripe"      # or "razorpay", "razorpay-payouts", "shopify"
currency = "USD"
ask_above = 100         # a person has to agree to a bigger refund
a_day = 2000            # and to every refund after this much in 24 hours
"""
