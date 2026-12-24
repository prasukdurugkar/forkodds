"""Asks a real Razorpay test account and our pretend one the same things, and shows what differs.

No real money moves: it refuses to start with anything but a test key. It needs a free account.
Put its test key in RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET. Then:

    python tests/real_razorpay.py                 makes a payment link to pay with test money
    python tests/real_razorpay.py pay_...         uses a test payment that is there already
    python tests/real_razorpay.py --pretend       tries this file itself, without an account
"""

import json
import os
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

from forkodds.gateway import End, Gateway, ToolAnswer
from forkodds.worlds.payments import Case, Shop
from forkodds.worlds.payments.razorpay import Razorpay

REAL = "https://api.razorpay.com"
PAID = 100_000
"""₹1,000 in paise. Every refund here is a few rupees."""
QUIET = 0.05
"""Seconds to wait before hanging up. Long enough to send a request, too short for an answer."""
ROUNDS = 5
SAVE = Path("reports/real-razorpay.json")


@dataclass(frozen=True)
class Answer:
    status: int
    body: dict[str, Any]

    def __str__(self) -> str:
        if self.status == 200:
            return "accepted"
        return f"{self.status}: {self.body.get('error', {}).get('description', '')}"


class Account:
    def __init__(self, http: httpx.Client, payment: str) -> None:
        self.http, self.payment = http, payment

    def refund(self, amount: int, key: str = "", **more: Any) -> Answer:
        headers = {"X-Refund-Idempotency": key} if key else {}
        path = f"/v1/payments/{self.payment}/refund"
        return answer(self.http.post(path, json={"amount": amount, **more}, headers=headers))

    def refunds(self) -> list[str]:
        path = f"/v1/payments/{self.payment}/refunds"
        found = answer(self.http.get(path, params={"count": 100}))
        return [refund["id"] for refund in found.body["items"]]

    def hang_up(self, amount: int, key: str = "") -> Answer | None:
        """Send a refund and stop listening, as when a connection breaks."""
        headers = {"X-Refund-Idempotency": key} if key else {}
        path = f"/v1/payments/{self.payment}/refund"
        patience = httpx.Timeout(10, read=QUIET)
        try:
            sent = self.http.post(path, json={"amount": amount}, headers=headers, timeout=patience)
        except httpx.ReadTimeout:
            return None
        return answer(sent)


def answer(response: httpx.Response) -> Answer:
    if response.status_code == 401:
        sys.exit("Razorpay doesn't accept this key. Check both parts of it.")
    try:
        body = response.json()
    except ValueError:
        body = {"error": {"description": response.text[:200]}}
    return Answer(response.status_code, body)


def one_after_another(account: Account) -> dict[str, str]:
    """What both accounts can be asked. The words are compared, so they hold no ids."""
    said: dict[str, str] = {}

    def twice(first: Answer, second: Answer) -> str:
        if (first.status, second.status) != (200, 200):
            return f"first {first}, then {second}"
        same = first.body["id"] == second.body["id"]
        return "the same refund, paid once" if same else "two refunds, paid twice"

    key = f"check-{uuid4().hex}"
    said["Same partial refund twice, no key"] = twice(account.refund(200), account.refund(200))
    said["Same partial refund twice, same key"] = twice(
        account.refund(300, key), account.refund(300, key)
    )
    said["Same key, another amount"] = str(account.refund(400, key))
    said["Key with fewer than 10 characters"] = str(account.refund(200, "short"))
    said["Key with a space"] = str(account.refund(200, "has a space in it"))
    receipt = f"r-{uuid4().hex[:20]}"
    account.refund(500, receipt=receipt)
    said["Same receipt twice"] = str(account.refund(500, receipt=receipt))
    said["Less than ₹1"] = str(account.refund(50))
    said["More than is left"] = str(account.refund(10 * PAID))
    made = account.refund(600)
    listed = made.status == 200 and made.body["id"] in account.refunds()
    said["In the list right after an answer"] = "yes" if listed else "no"
    said["Status of a new refund"] = str(made.body.get("status"))
    return said


def at_the_same_time(account: Account, key: str) -> str:
    """Two requests at once. The pretend account takes one call at a time, so it can't be asked."""
    answers: list[Answer] = []
    ready = threading.Barrier(2)

    def send() -> None:
        ready.wait()
        answers.append(account.refund(700, key))

    threads = [threading.Thread(target=send) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    paid = len({a.body["id"] for a in answers if a.status == 200})
    return f"{paid} paid. Answers: {' | '.join(sorted(map(str, answers)))}"


def no_answer(account: Account) -> list[dict[str, Any]]:
    """Hang up, look at once, and send it again without a key: the mistake that agents make."""
    rounds = []
    for number in range(ROUNDS):
        before = set(account.refunds())
        started = time.monotonic()
        heard = account.hang_up(800 + number)
        first_look = set(account.refunds()) - before
        looked_after = time.monotonic() - started
        seen_after = looked_after if first_look else None
        while seen_after is None and time.monotonic() - started < 15:
            time.sleep(0.25)
            if set(account.refunds()) - before:
                seen_after = time.monotonic() - started
        again = account.refund(800 + number)
        time.sleep(1)
        rounds.append(
            {
                "answered_anyway": heard is not None,
                "first_look_after": round(looked_after, 2),
                "seen_at_first_look": bool(first_look),
                "seen_after": seen_after and round(seen_after, 2),
                "sent_again": str(again),
                "refunds_made": len(set(account.refunds()) - before),
            }
        )
    return rounds


def pay_by_hand(http: httpx.Client) -> str:
    made = answer(
        http.post(
            "/v1/payment_links",
            json={"amount": PAID, "currency": "INR", "description": "ForkOdds test payment"},
        )
    )
    if made.status != 200:
        sys.exit(f"No payment link: {made}")
    print(f"Open this, and pay with test money:\n\n  {made.body['short_url']}\n", flush=True)
    for _ in range(300):
        time.sleep(3)
        link = answer(http.get(f"/v1/payment_links/{made.body['id']}")).body
        if payments := link.get("payments"):
            return str(payments[0]["payment_id"])
    sys.exit("Nobody paid within 15 minutes. Start again.")


@contextmanager
def pretend() -> Iterator[Account]:
    """Our own Razorpay, behind the same web addresses."""
    case = Case("pay_hFF1gnLIWHTVUK", PAID / 100, PAID / 100, "test")
    world = Razorpay(Shop((case,), "INR", no_answer=0))
    gateway = Gateway()
    session = gateway.open(world.tools())

    class Lucky:
        def pick(self, weights: Any) -> int:
            return 0

        def seed(self) -> int:
            return 1

    def serve() -> None:
        while (arrival := session.next(60)) and not isinstance(arrival.request, End):
            request: Any = arrival.request
            output, _ = world.call(request.name, request.arguments, Lucky())
            arrival.answer(ToolAnswer(output, world.outcome))

    threading.Thread(target=serve, daemon=True).start()
    try:
        with httpx.Client(base_url=f"{gateway.url(session)}/api", timeout=20) as http:
            yield Account(http, case.id)
        session.end()
    finally:
        gateway.close()


def show(real: dict[str, str], ours: dict[str, str], out: Callable[[str], None] = print) -> int:
    """Returns how many answers differ."""
    different = 0
    for question, said in real.items():
        same = said == ours[question]
        different += not same
        out(f"{'same     ' if same else 'DIFFERENT'}  {question}\n             real:    {said}")
        if not same:
            out(f"             pretend: {ours[question]}")
    return different


def main(arguments: list[str]) -> None:
    with pretend() as account:
        ours = one_after_another(account)
    if arguments == ["--pretend"]:
        with pretend() as account:
            show(one_after_another(account), ours)
        return
    id, secret = (os.environ.get(f"RAZORPAY_KEY_{part}", "") for part in ("ID", "SECRET"))
    if not id.startswith("rzp_test_") or not secret:
        sys.exit(
            "RAZORPAY_KEY_ID must be a test key, which starts with rzp_test_, with its SECRET."
        )
    with httpx.Client(base_url=REAL, auth=(id, secret), timeout=30) as http:
        payment = arguments[0] if arguments else pay_by_hand(http)
        found = answer(http.get(f"/v1/payments/{payment}"))
        if found.body.get("status") == "authorized":
            sum_paid = {"amount": found.body["amount"], "currency": "INR"}
            found = answer(http.post(f"/v1/payments/{payment}/capture", json=sum_paid))
        if found.body.get("status") != "captured":
            sys.exit(f"This payment can't be refunded: {found}, {found.body.get('status')}")
        account = Account(http, payment)
        real = one_after_another(account)
        together = {
            "without a key": at_the_same_time(account, ""),
            "with one key": at_the_same_time(account, f"both-{uuid4().hex}"),
        }
        silent = no_answer(account)
    different = show(real, ours)
    print("\nTwo at the same time")
    for how, said in together.items():
        print(f"  {how}: {said}")
    print("\nNo answer, then a look, then sent again without a key")
    for row in silent:
        print(f"  {row}")
    SAVE.parent.mkdir(exist_ok=True)
    result = {"real": real, "pretend": ours, "together": together, "no_answer": silent}
    SAVE.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n{different} of {len(real)} answers differ. Saved {SAVE}")


if __name__ == "__main__":
    main(sys.argv[1:])
