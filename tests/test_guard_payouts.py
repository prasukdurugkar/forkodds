"""Payouts through the guard. Nothing at the company stops a second one, and nobody can undo it."""

import json
import random
import re
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_guard import Power, Shop, did

from forkodds.guard import CannotDecide
from forkodds.guard.companies import STAMP, Answer
from forkodds.guard.demo import Demo
from forkodds.guard.rules import read_rules
from forkodds.guard.service import Service
from forkodds.world import WorldError
from forkodds.worlds import COMPANIES
from forkodds.worlds.payments.payouts import ACCOUNT, RazorpayPayouts

DAY = 86_400


class Payer(Shop):
    """A guard in front of a pretend RazorpayX, with ways to pay like an agent does."""

    def __init__(self, path: Path | None = None, **more: Any) -> None:
        kind = COMPANIES["razorpay-payouts"]
        self.agent_keys = random.Random(5)
        super().__init__("razorpay-payouts", path, **{"accounts": (ACCOUNT,), **more}, kind=kind)

    def pay(self, case: int = 0, amount: int | None = None, **more: Any) -> Answer:
        found = list(self.world.cases.values())[case]
        body = {
            "account_number": ACCOUNT,
            "fund_account_id": found.id,
            "amount": round(found.refund * 100) if amount is None else amount,
            "currency": "INR",
            "mode": "IMPS",
            "purpose": "payout",
            **more,
        }
        return self.post({key: value for key, value in body.items() if value is not None})

    def post(self, body: dict[str, Any]) -> Answer:
        # The careless kind of agent: a new key for each try.
        key = f"try-{self.agent_keys.randrange(10**9)}"
        headers = {"content-type": "application/json", "x-payout-idempotency": key}
        sent = json.dumps(body).encode()
        return self.guard.handle("bot", "POST", "/v1/payouts", "", sent, headers)

    def owed(self, case: int = 0) -> int:
        return round(list(self.world.cases.values())[case].refund * 100)

    def outside(self, case: int = 0, **more: Any) -> None:
        """Somebody pays without the guard."""
        found = list(self.world.cases.values())[case]
        given = {"account_number": ACCOUNT, "fund_account_id": found.id, "mode": "IMPS"}
        self.world.respond(
            "create_payout",
            {**given, "purpose": "payout", "amount": self.owed(case), "idempotency_key": "by-hand"}
            | more,
        )


def test_a_payout_goes_out_once_with_the_guards_key_and_note() -> None:
    shop = Payer()
    first = shop.pay(reference_id="INV-1", narration="Week 51")
    assert (first.status, did(first)) == (200, "sent")
    assert first.body["reference_id"] == "INV-1"
    assert first.body["narration"] == "Week 51"
    [sent] = shop.world.refunds
    assert sent.key == sent.more["notes"][STAMP]
    assert len(sent.key) <= 36
    again = shop.pay(reference_id="INV-1", narration="Week 51")
    assert (did(again), again.body["id"]) == ("repeat", first.body["id"])
    assert shop.back() == shop.owed()


def test_a_new_key_or_other_words_make_no_new_payout() -> None:
    shop = Payer()
    shop.pay()
    assert did(shop.pay(narration="Second try", mode="NEFT")) == "repeat"
    assert shop.back() == shop.owed()


def test_a_made_up_reference_waits_for_a_person() -> None:
    shop = Payer()
    shop.pay(reference_id="try-1")
    held = shop.pay(reference_id="try-2")
    assert did(held) == "waiting_for_a_person"
    assert "already got ₹18,500 in the last 3 days" in held.body["error"]["description"]
    assert "Can this payout go out?" in shop.told[-1]
    assert shop.back() == shop.owed()


def test_next_weeks_pay_is_no_repeat() -> None:
    shop = Payer()
    first = shop.pay()
    shop.clock += 7 * DAY
    second = shop.pay()
    assert (did(first), did(second)) == ("sent", "sent")
    assert first.body["id"] != second.body["id"]
    assert shop.back() == 2 * shop.owed()


def test_the_same_invoice_is_never_paid_twice_however_late() -> None:
    shop = Payer()
    shop.pay(reference_id="INV-1")
    shop.clock += 60 * DAY
    assert did(shop.pay(reference_id="INV-1")) == "repeat"
    held = shop.pay(reference_id="INV-1", amount=50_000)
    assert did(held) == "waiting_for_a_person"
    assert "₹18,500 was already paid for INV-1" in held.body["error"]["description"]
    assert shop.back() == shop.owed()


def test_two_invoices_on_one_day_can_be_allowed() -> None:
    shop = Payer(once=False)
    assert did(shop.pay(reference_id="INV-1")) == "sent"
    assert did(shop.pay(reference_id="INV-2")) == "sent"
    # Without a reference nobody can tell this from a repeat, so the first answer comes again.
    assert did(shop.pay()) == "repeat"
    assert shop.back() == 2 * shop.owed()


def test_the_same_person_isnt_paid_by_bank_and_by_upi(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(RazorpayPayouts, "contact", lambda self, account: "cont_Asha")
    shop = Payer()
    amount = shop.owed(0)
    assert did(shop.pay(0)) == "sent"
    assert did(shop.pay(1, amount=amount, mode="UPI")) == "repeat"
    assert shop.back(1) == 0


def test_a_payout_made_by_hand_is_seen() -> None:
    shop = Payer()
    shop.outside()
    assert did(shop.pay()) == "waiting_for_a_person"
    other = Payer(once=False)
    other.outside(reference_id="INV-1")
    held = other.pay(reference_id="INV-1")
    assert "already paid for INV-1" in held.body["error"]["description"]


def test_a_person_can_agree_and_say_no() -> None:
    shop = Payer(ask_above=100)
    held = shop.pay()
    assert did(held) == "waiting_for_a_person"
    [entry] = shop.ledger.for_people()
    shop.outside()
    with pytest.raises(CannotDecide, match="was paid to this person after this was asked"):
        shop.guard.agree(entry.id, "asha")
    assert shop.guard.agree(entry.id, "asha").state == "done"
    shop.pay(1)
    [entry] = shop.ledger.for_people()
    assert shop.guard.say_no(entry.id, "asha").state == "denied"
    assert did(shop.pay(1)) == "denied"
    assert shop.back(1) == 0


def test_older_pay_doesnt_make_agreeing_ask_again() -> None:
    shop = Payer()
    shop.outside()
    shop.clock += 7 * DAY
    shop.guard.rules = replace(shop.rules, ask_above=100)
    shop.pay()
    [entry] = shop.ledger.for_people()
    assert shop.guard.agree(entry.id, "asha").state == "done"


@pytest.mark.parametrize("status", ["failed", "reversed", "rejected", "cancelled"])
def test_a_payout_that_came_back_can_be_sent_again(
    status: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop = Payer()
    first = shop.pay(reference_id="INV-1")
    shown = RazorpayPayouts.shown
    monkeypatch.setattr(
        RazorpayPayouts,
        "shown",
        lambda self, r: (
            shown(self, r)
            | ({"status": status} if shown(self, r)["id"] == first.body["id"] else {})
        ),
    )
    again = shop.pay(reference_id="INV-1")
    assert did(again) == "sent"
    assert again.body["id"] != first.body["id"]


@pytest.mark.parametrize(
    ("change", "text"),
    [
        ({"account_number": "999"}, "doesn't pay from the account 999"),
        ({"account_number": None}, "which account_number"),
        ({"fund_account_id": None}, "is not the id"),
        ({"fund_account_id": None, "fund_account": {"vpa": "x@upi"}}, "bank details"),
        ({"amount": None}, "is not the id|how much to pay"),
        ({"amount": 18.5}, "whole number"),
        ({"amount": 5}, "too small"),
        ({"scheduled_at": 1}, "doesn't pass on scheduled_at"),
        ({"notes": {str(i): "x" for i in range(15)}}, "at most 14"),
    ],
)
def test_what_the_guard_doesnt_send(change: dict[str, Any], text: str) -> None:
    shop = Payer()
    if change == {"amount": None}:
        answer = shop.post({"account_number": ACCOUNT, "fund_account_id": "fa_PqKx7VbN2mTzLd"})
    else:
        answer = shop.pay(**change)
    assert answer.status == 400
    assert re.search(text, answer.body["error"]["description"])
    assert not shop.creates


def test_lookups_only_of_the_named_accounts() -> None:
    shop = Payer()
    shop.pay()
    look = shop.guard.handle("bot", "GET", "/v1/payouts", f"account_number={ACCOUNT}")
    assert look.body["count"] == 1
    for query in ("account_number=999", f"account_number={ACCOUNT}&account_number=999"):
        assert shop.guard.handle("bot", "GET", "/v1/payouts", query).status == 400
    assert shop.guard.handle("bot", "POST", "/v1/payouts/pout_1/cancel").status == 403


@settings(max_examples=60, deadline=None)
@given(st.integers(0, 10**6), st.lists(st.integers(0, 2), min_size=3, max_size=9))
def test_whatever_breaks_nobody_is_paid_twice(seed: int, cases: list[int]) -> None:
    shop = Payer(None, seed=seed, no_answer=0.4, no_look=0.2)
    for case in cases:
        shop.pay(case)
        shop.clock += 40
        shop.guard.check()
    for case in range(3):
        assert shop.back(case) in (0, shop.owed(case))


@pytest.mark.parametrize("seed", range(12))
def test_a_power_cut_pays_nobody_twice(tmp_path: Path, seed: int) -> None:
    shop = Payer(tmp_path / "guard.db", seed=seed, no_answer=0.2, crash=0.15)
    for case in (0, 0, 1, 0, 1, 1):
        try:
            shop.pay(case)
        except Power:
            shop.ledger.close()
            shop.start()
        shop.clock += 60
        try:
            shop.guard.check()
        except Power:
            shop.ledger.close()
            shop.start()
    assert all(shop.back(case) in (0, shop.owed(case)) for case in (0, 1))
    shop.ledger.close()


def test_twenty_at_once_pay_once() -> None:
    shop = Payer()
    said: list[str] = []
    threads = [threading.Thread(target=lambda: said.append(did(shop.pay()))) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert said.count("sent") == 1
    assert shop.back() == shop.owed()


def test_watching_says_what_it_would_have_held() -> None:
    shop = Payer(only_watch=True)
    shop.pay()
    shop.pay()
    assert shop.back() == 2 * shop.owed()
    assert shop.ledger.latest()[0].why == "The same payout was sent before."


def test_a_folder_that_was_used_for_refunds_before(tmp_path: Path) -> None:
    path = tmp_path / "guard.db"
    old = Shop("razorpay", path, ask_above=1)
    old.refund()
    [held] = old.ledger.for_people()
    old.ledger.close()
    shop = Payer(path)
    assert not shop.ledger.for_people()
    assert not shop.ledger.latest()
    with pytest.raises(CannotDecide, match="no such payout"):
        shop.guard.agree(held.id, "asha")
    shop.ledger.close()


RULES = """[guard]
company = "razorpay-payouts"
ask_above = 1000
a_day = 20000
"""


def test_the_settings(tmp_path: Path) -> None:
    file = tmp_path / "forkodds.toml"
    file.write_text(f'{RULES}accounts = ["{ACCOUNT}"]\npayouts_a_day = 9\nagain_after_days = 6\n')
    rules = read_rules(file)
    assert (rules.currency, rules.refunds_a_day, rules.again_after_days) == ("INR", 9, 6)
    for more, text in (
        ("", "accounts must list|must list the account numbers"),
        (f'accounts = ["{ACCOUNT}"]\nask_after_days = 3', "old payments"),
        (f'accounts = ["{ACCOUNT}"]\nrefunds_a_day = 3', "refunds_a_day"),
    ):
        file.write_text(RULES + more)
        with pytest.raises(WorldError, match=text):
            read_rules(file)
    file.write_text('[guard]\ncompany = "stripe"\nask_above = 1\na_day = 1\nagain_after_days = 2\n')
    with pytest.raises(WorldError, match="only for payouts"):
        read_rules(file)


def test_the_demo_and_the_page(tmp_path: Path) -> None:
    demo = Demo("razorpay-payouts")
    service = Service(demo.rules, tmp_path / "team.db", demo=demo)
    try:
        assert service.problem() == ""
        first, second = (c["payment"] for c in demo.customers()[:2])
        service.play(first, True, False)
        service.play(first, False, False)
        assert demo.customers()[0]["too_much"]
        assert "clear answer" not in service.play(second, True, True)["said"]
        assert service.play(second, False, True)["did"] == "repeat"
        assert not demo.customers()[1]["too_much"]
        # The two that went around the guard are on the company's list.
        assert service.play(first, False, True)["did"] == "waiting_for_a_person"
        page = service.overview()
        assert page["thing"] == "payout"
        assert "the person was already paid in the last 3 days" in page["rules"]
    finally:
        service.close()
