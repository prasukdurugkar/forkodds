"""What the guard has to know about each payment company.

The rules for repeated requests come from the companies' public documentation:

- Stripe keeps a key for at least 24 hours. The same key then gives the first answer again, even
  when that was an error 500.
- Razorpay doesn't say how long it keeps a key. It also refuses a second refund of a payment with
  the same receipt, so the guard sends both.
- RazorpayX asks for a key with each payout, and calls a retry safe for 7 days. A new key means a
  new payout, even while the first is still on its way.
"""

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, ClassVar
from urllib.parse import parse_qsl, quote, urlencode

STAMP = "forkodds_guard"
"""The note on every refund that says which entry of the guard it belongs to."""
CLAIM = "claim"
"""The note in which an agent can say which claim a refund is for."""
MOST_LISTED = 100
ID = r"[A-Za-z0-9_]{1,100}"


class BadRequest(Exception):
    """The agent asked for something that the guard doesn't pass on. It sees the text."""


@dataclass(frozen=True)
class Call:
    """A request to the payment company, without the secret key."""

    method: str
    path: str
    query: str = ""
    body: bytes = b""
    kind: str = ""
    """The content type of the body."""
    headers: Mapping[str, str] = field(default_factory=dict)
    within: float = 15
    """In seconds. How long to wait for the answer."""


@dataclass(frozen=True)
class Answer:
    status: int
    body: Any
    headers: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Asked:
    """A refund that an agent asked for."""

    payment: str
    amount: int | None
    """In the smallest unit, such as cents. None means everything that is left."""
    more: Mapping[str, Any]
    """The other parts of the request, passed on as they are."""
    claim: str = ""
    """The company's own number for why the money goes back, such as a support ticket. Two refunds
    of the same amount with different claims are different refunds."""
    account: str = ""
    """Platforms act for other companies, which each have an account."""
    wanted: Mapping[str, Any] = field(default_factory=dict)
    """What the agent wants to see in the answer, where it can choose that."""


@dataclass(frozen=True)
class Payment:
    """What the company says about a payment."""

    id: str
    paid: int
    currency: str
    made: float
    refunds: tuple[Mapping[str, Any], ...]
    """Those that weren't turned down, whoever sent them. Of payouts, only those that a new one
    could be a repeat of."""
    known: tuple[str, ...] = ()
    """The numbers of all that weren't turned down."""
    crowded: bool = False
    """The company's list is longer than what the guard reads."""

    @property
    def back(self) -> int:
        return sum(int(refund.get("amount") or 0) for refund in self.refunds)

    @property
    def left(self) -> int:
        return max(0, self.paid - self.back)


class Company:
    """One payment company. Everything here is about its requests, never about our rules."""

    name: ClassVar[str]
    address: ClassVar[str]
    thing: ClassVar[str] = "refund"
    """What it sends, in words for people and agents."""
    whom: ClassVar[str] = "this payment"
    """What a refund belongs to. Two that belong to the same could be the same."""
    renews: ClassVar[bool] = False
    """The same amount is rightly sent again after some days, such as next week's pay."""
    key_names: ClassVar[tuple[str, ...]]
    """The environment variables with the real key."""
    remembers: ClassVar[float]
    """For how many seconds a repeated key is certainly recognised."""
    account_header: ClassVar[str]
    key_header: ClassVar[str]
    """Where an agent puts its own key."""
    other_key_names: ClassVar[tuple[str, ...]] = ()
    """These work instead of ``key_names``."""
    agent_key_header: ClassVar[str] = "Authorization"
    """Where the company's own library puts the key, and so where the agent's key is."""
    most: ClassVar[int] = MOST_LISTED
    """How much of the company's list the guard reads."""
    tool: ClassVar[str] = ""
    """The name of the refund in a pretend company, if its address does more than that."""
    passed_on: ClassVar[tuple[str, ...]] = ()
    """Headers of the agent that the company may see."""
    lookups: ClassVar[tuple[str, ...]]
    """What an agent may read."""
    creates: ClassVar[re.Pattern[str]]
    smallest: ClassVar[int] = 1

    def hello(self, accounts: Sequence[str]) -> Call:
        """A lookup that changes nothing, to see whether the company accepts the key."""
        return Call("GET", "/v1/refunds")

    def authorization(self, keys: Mapping[str, str]) -> tuple[str, str]:
        """The name and password for the company."""
        raise NotImplementedError

    def looks(self, body: bytes, kind: str) -> bytes | None:
        """Where one address does everything: the request, if it only asks something."""
        return None

    def read_answer(self, answer: Answer) -> Answer:
        """The answer to a refund, as if it came from a company that uses the status for errors."""
        return answer

    def show(self, refund: Mapping[str, Any], asked: Asked) -> Call | None:
        """Asks for the refund in the shape that the agent wants."""
        return None

    def reply(self, kept: Any, shown: Answer | None, asked: Asked) -> Any:
        """What the agent gets, from what the guard kept and what ``show`` brought."""
        return kept

    def about(self, more: Mapping[str, Any]) -> str:
        """What people should see next to the amount."""
        return str(more.get("narration") or "")

    def may_read(self, path: str) -> bool:
        return any(re.fullmatch(pattern, path) for pattern in self.lookups)

    def asked(self, path: str, body: bytes, kind: str, headers: Mapping[str, str]) -> Asked:
        raise NotImplementedError

    def find(self, payment: str) -> Call:
        """Look a payment up by any of its names."""
        raise NotImplementedError

    def refunds_of(self, payment: str, since: float) -> Call:
        """``since`` only counts for a company that renews."""
        raise NotImplementedError

    def read_payment(self, found: Mapping[str, Any]) -> Payment:
        """Without its refunds, which need another request."""
        raise NotImplementedError

    def items(self, listed: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        raise NotImplementedError

    def create(self, payment: str, amount: int, more: Mapping[str, Any], key: str) -> Call:
        raise NotImplementedError

    def stamp_of(self, refund: Mapping[str, Any]) -> str:
        raise NotImplementedError

    def claim_of(self, refund: Mapping[str, Any]) -> str:
        """The claim that a refund on the company's list is for."""
        raise NotImplementedError

    def moved(self, refund: Mapping[str, Any]) -> bool:
        """The money moved, or still will. A failed or cancelled refund leaves it where it was."""
        return refund.get("status") not in ("failed", "canceled", "cancelled")

    def holds(self, answer: Answer) -> str:
        """Where to look when the company itself waits for a person, and sends it afterwards."""
        return ""

    def refusal(self, text: str, code: str, status: int) -> Answer:
        """Say no in the company's own format, so that its library shows the agent the text."""
        raise NotImplementedError

    def on_account(self, call: Call, account: str) -> Call:
        if not account:
            return call
        return replace(call, headers={**call.headers, self.account_header: account})

    def account(self, headers: Mapping[str, str], query: str = "") -> str:
        """The account that a lookup is about."""
        account = headers.get(self.account_header.lower(), "")
        if account and not re.fullmatch(ID, account):
            raise BadRequest(f"{self.account_header} is not an account id.")
        return account


def amount_from(given: dict[str, Any]) -> int | None:
    """Take the amount out of a request. Only a missing one means everything that is left: an agent
    that leaves it blank made a mistake, and would send back the whole payment."""
    if "amount" not in given:
        return None
    text = str(amount := given.pop("amount"))
    if isinstance(amount, bool) or not re.fullmatch(r"[0-9]{1,12}", text):
        raise BadRequest("amount must be a whole number in the smallest unit, such as cents.")
    return int(text)


def claim_from(given: Any) -> str:
    return str(given or "").strip()[:200]


def _notes(given: Mapping[str, Any]) -> dict[str, Any]:
    notes = given.get("notes") or {}
    if not isinstance(notes, dict):
        raise BadRequest("notes must be an object.")
    if len(notes) > 14:
        raise BadRequest("The guard needs one of the 15 notes, so send at most 14.")
    return notes


def _payment_id(given: str) -> str:
    if not re.fullmatch(ID, given):
        raise BadRequest(f"“{given[:100]}” is not the id of a payment.")
    return given


VERSION = "Stripe-Version"
"""The header that says in which shape the agent's library wants its answers."""


class Stripe(Company):
    name = "Stripe"
    address = "https://api.stripe.com"
    key_names = ("STRIPE_API_KEY",)
    remembers = 23 * 3600.0  # An hour less than Stripe promises.
    account_header = "Stripe-Account"
    key_header = "Idempotency-Key"
    passed_on = (VERSION,)
    lookups = (
        r"/v1/refunds",
        rf"/v1/refunds/{ID}",
        rf"/v1/payment_intents/{ID}",
        rf"/v1/charges/{ID}",
    )
    creates = re.compile(r"/v1/refunds")
    may_send: ClassVar[tuple[str, ...]] = (
        "payment_intent", "charge", "amount", "reason", "refund_application_fee",
        "reverse_transfer",
    )  # fmt: skip

    def authorization(self, keys: Mapping[str, str]) -> tuple[str, str]:
        return keys["STRIPE_API_KEY"], ""

    def asked(self, path: str, body: bytes, kind: str, headers: Mapping[str, str]) -> Asked:
        if body and "x-www-form-urlencoded" not in kind:
            raise BadRequest("Send this request as a form, as Stripe's own libraries do.")
        try:
            pairs = parse_qsl(body.decode(), keep_blank_values=True, strict_parsing=bool(body))
        except ValueError:
            raise BadRequest("The form can't be read.") from None
        given: dict[str, str] = {}
        for key, value in pairs:
            known = key in self.may_send or re.fullmatch(r"metadata\[[^\[\]]{1,40}\]", key)
            if re.fullmatch(r"expand\[\d*\]", key):
                continue  # Only changes how much the answer says.
            if not known:
                raise BadRequest(f"The guard doesn't pass on {key[:60]}.")
            if key in given:
                raise BadRequest(f"{key} is there twice.")
            given[key] = value
        payment = given.pop("payment_intent", "") or given.get("charge", "")
        given.pop("charge", None)
        if not payment:
            raise BadRequest("Say which payment_intent or charge to refund.")
        given.pop(f"metadata[{STAMP}]", None)
        amount = amount_from(given)
        claim = claim_from(given.get(f"metadata[{CLAIM}]"))
        wanted = headers.get(VERSION.lower(), "")
        if re.fullmatch(r"[\w.;= -]{1,80}", wanted):
            given[VERSION] = wanted  # Kept, so that every try is the same request.
        return Asked(_payment_id(payment), amount, given, claim, self.account(headers))

    def find(self, payment: str) -> Call:
        kind = "payment_intents" if payment.startswith("pi_") else "charges"
        return Call("GET", f"/v1/{kind}/{payment}")

    def refunds_of(self, payment: str, since: float) -> Call:
        kind = "payment_intent" if payment.startswith("pi_") else "charge"
        return Call("GET", "/v1/refunds", urlencode({kind: payment, "limit": MOST_LISTED}))

    def read_payment(self, found: Mapping[str, Any]) -> Payment:
        # A charge usually belongs to a payment intent. Both names must lead to the same entry.
        whole = found.get("object") == "payment_intent"
        id = found["id"] if whole else found.get("payment_intent") or found["id"]
        paid = found.get("amount_received" if whole else "amount_captured") or 0
        currency = str(found["currency"]).upper()
        return Payment(str(id), int(paid), currency, float(found.get("created") or 0), ())

    def items(self, listed: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        return list(listed["data"])

    def create(self, payment: str, amount: int, more: Mapping[str, Any], key: str) -> Call:
        kind = "payment_intent" if payment.startswith("pi_") else "charge"
        more = dict(more)
        version = more.pop(VERSION, "")
        form = {kind: payment, "amount": amount, **more, f"metadata[{STAMP}]": key}
        kind_of_body = "application/x-www-form-urlencoded"
        headers = {"Idempotency-Key": key} | ({VERSION: version} if version else {})
        return Call("POST", "/v1/refunds", "", urlencode(form).encode(), kind_of_body, headers)

    def stamp_of(self, refund: Mapping[str, Any]) -> str:
        return str((refund.get("metadata") or {}).get(STAMP, ""))

    def claim_of(self, refund: Mapping[str, Any]) -> str:
        return claim_from((refund.get("metadata") or {}).get(CLAIM))

    def holds(self, answer: Answer) -> str:
        # Stripe has its own rules for keys that are marked as an agent's. The documentation names
        # this error, but not the exact place of the name.
        if 400 <= answer.status < 500 and '"approval_required"' in json.dumps(answer.body):
            return "Settings, Approvals"
        return ""

    def refusal(self, text: str, code: str, status: int) -> Answer:
        problem = {"message": text, "type": "invalid_request_error", "code": code}
        # Stripe's libraries send some failed requests again by themselves, unless told not to.
        return Answer(status, {"error": problem}, {"Stripe-Should-Retry": "false"})


class Razorpay(Company):
    name = "Razorpay"
    address = "https://api.razorpay.com"
    key_names = ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET")
    remembers = 23 * 3600.0
    account_header = "X-Razorpay-Account"
    key_header = "X-Refund-Idempotency"
    lookups: ClassVar[tuple[str, ...]] = (
        rf"/v1/payments/{ID}",
        rf"/v1/payments/{ID}/refunds",
        rf"/v1/payments/{ID}/refunds/{ID}",
        r"/v1/refunds",
        rf"/v1/refunds/{ID}",
        rf"/v1/orders/{ID}",
        rf"/v1/orders/{ID}/payments",
    )
    creates = re.compile(rf"/v1/payments/({ID})/refund")
    smallest = 100
    may_send: ClassVar[tuple[str, ...]] = ("amount", "speed", "notes", "receipt")

    def authorization(self, keys: Mapping[str, str]) -> tuple[str, str]:
        return keys["RAZORPAY_KEY_ID"], keys["RAZORPAY_KEY_SECRET"]

    def asked(self, path: str, body: bytes, kind: str, headers: Mapping[str, str]) -> Asked:
        found = self.creates.fullmatch(path)
        assert found
        given = self._given(body, kind)
        amount = amount_from(given)
        notes = _notes(given)
        more = {key: value for key, value in given.items() if value not in (None, "", {}, [])}
        claim = claim_from(notes.get(CLAIM))
        return Asked(_payment_id(found[1]), amount, more, claim, self.account(headers))

    def _given(self, body: bytes, kind: str) -> dict[str, Any]:
        given: Any = {}
        if body.strip():
            try:
                if "x-www-form-urlencoded" in kind:
                    given = dict(parse_qsl(body.decode(), keep_blank_values=True))
                else:
                    given = json.loads(body)
            except ValueError:
                raise BadRequest("The request is not valid JSON.") from None
        if not isinstance(given, dict):
            raise BadRequest("The request must be a JSON object.")
        for key in given:
            if key not in self.may_send:
                raise BadRequest(f"The guard doesn't pass on {str(key)[:60]}.")
        return given

    def find(self, payment: str) -> Call:
        return Call("GET", f"/v1/payments/{quote(payment)}")

    def refunds_of(self, payment: str, since: float) -> Call:
        return Call("GET", f"/v1/payments/{quote(payment)}/refunds", f"count={MOST_LISTED}")

    def read_payment(self, found: Mapping[str, Any]) -> Payment:
        paid = int(found["amount"]) if found.get("status") in ("captured", "refunded") else 0
        made = float(found.get("created_at") or 0)
        return Payment(str(found["id"]), paid, str(found["currency"]).upper(), made, ())

    def items(self, listed: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        return list(listed["items"])

    def create(self, payment: str, amount: int, more: Mapping[str, Any], key: str) -> Call:
        # A receipt of the agent itself is kept as a note, because the guard's stops repeats.
        given = dict(more)
        notes = dict(given.pop("notes", None) or {})
        own = given.pop("receipt", None)
        if own and len(notes) < 14:
            notes.setdefault("receipt", str(own)[:256])
        body = {"amount": amount, **given, "receipt": key, "notes": {**notes, STAMP: key}}
        text = json.dumps(body, ensure_ascii=False).encode()
        path = f"/v1/payments/{quote(payment)}/refund"
        return Call("POST", path, "", text, "application/json", {"X-Refund-Idempotency": key})

    def stamp_of(self, refund: Mapping[str, Any]) -> str:
        notes = refund.get("notes")
        stamp = notes.get(STAMP, "") if isinstance(notes, Mapping) else ""
        return str(stamp or refund.get("receipt") or "")

    def claim_of(self, refund: Mapping[str, Any]) -> str:
        notes = refund.get("notes")
        return claim_from(notes.get(CLAIM)) if isinstance(notes, Mapping) else ""

    def refusal(self, text: str, code: str, status: int) -> Answer:
        # Razorpay's library only knows a few codes, and hides the text of any other.
        problem = {"code": "BAD_REQUEST_ERROR", "description": text, "reason": code}
        return Answer(status, {"error": {**problem, "source": "guard", "metadata": {}}})


class RazorpayPayouts(Razorpay):
    """Money that a business sends, such as pay or vendor bills.

    What counts is the person, and not the bank account: somebody with a bank account and a UPI
    address has two fund accounts, and must not be paid once on each. The guard's ``account`` is
    the business account that the money comes from.
    """

    name = "RazorpayX"
    thing, whom, renews = "payout", "this person", True
    account_header = ""
    key_header = "X-Payout-Idempotency"
    lookups = (
        r"/v1/payouts",
        rf"/v1/payouts/{ID}",
        r"/v1/fund_accounts",
        rf"/v1/fund_accounts/{ID}",
    )
    creates = re.compile(r"/v1/payouts")
    may_send = (
        "account_number", "fund_account_id", "amount", "currency", "mode", "purpose",
        "queue_if_low_balance", "reference_id", "narration", "notes",
    )  # fmt: skip

    def hello(self, accounts: Sequence[str]) -> Call:
        return Call("GET", "/v1/payouts", urlencode({"account_number": accounts[0], "count": 1}))

    def asked(self, path: str, body: bytes, kind: str, headers: Mapping[str, str]) -> Asked:
        if b'"fund_account"' in body:
            raise BadRequest(
                "The guard only pays people who are saved already, so that nobody can slip in new "
                "bank details. Save the person as a fund account first, and send fund_account_id."
            )
        given = self._given(body, kind)
        amount = amount_from(given)
        if amount is None:
            raise BadRequest("Say how much to pay, as amount in paise.")
        account, to = str(given.pop("account_number", "")), str(given.get("fund_account_id", ""))
        if not account:
            raise BadRequest("Say which account_number the money comes from.")
        claim = claim_from(given.get("reference_id")) or claim_from(_notes(given).get(CLAIM))
        more = {key: value for key, value in given.items() if value not in (None, "", {}, [])}
        return Asked(_payment_id(to), amount, more, claim, account)

    def find(self, payment: str) -> Call:
        return Call("GET", f"/v1/fund_accounts/{quote(payment)}")

    def refunds_of(self, payment: str, since: float) -> Call:
        asked = {"contact_id": payment, "from": int(since), "count": MOST_LISTED}
        return Call("GET", "/v1/payouts", urlencode(asked))

    def read_payment(self, found: Mapping[str, Any]) -> Payment:
        made = float(found.get("created_at") or 0)
        return Payment(_payment_id(str(found["contact_id"])), 0, "INR", made, ())

    def create(self, payment: str, amount: int, more: Mapping[str, Any], key: str) -> Call:
        given = {"currency": "INR", **more}
        notes = {**(given.pop("notes", None) or {}), STAMP: key}
        text = json.dumps({"amount": amount, **given, "notes": notes}, ensure_ascii=False).encode()
        return Call("POST", "/v1/payouts", "", text, "application/json", {self.key_header: key})

    def stamp_of(self, refund: Mapping[str, Any]) -> str:
        notes = refund.get("notes")
        return str(notes.get(STAMP, "")) if isinstance(notes, Mapping) else ""

    def claim_of(self, refund: Mapping[str, Any]) -> str:
        return claim_from(refund.get("reference_id")) or super().claim_of(refund)

    def moved(self, refund: Mapping[str, Any]) -> bool:
        return refund.get("status") not in ("failed", "reversed", "cancelled", "rejected")

    def on_account(self, call: Call, account: str) -> Call:
        if call.path != "/v1/payouts" or not account:
            return call
        if call.method == "POST":
            body = {"account_number": account, **json.loads(call.body)}
            return replace(call, body=json.dumps(body, ensure_ascii=False).encode())
        kept = [(k, v) for k, v in parse_qsl(call.query) if k != "account_number"]
        return replace(call, query=urlencode([("account_number", account), *kept]))

    def account(self, headers: Mapping[str, str], query: str = "") -> str:
        named = [v for k, v in parse_qsl(query) if k.startswith("account_number")]
        if len(named) > 1:
            raise BadRequest("account_number is there twice.")
        return named[0] if named else ""
