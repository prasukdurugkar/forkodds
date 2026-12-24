"""The guard must never let a refund go out twice, whatever breaks and whoever asks."""

import json
import random
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from forkodds.gateway import ToolAnswer, ToolRequest, call_api, read_body
from forkodds.guard import MARK, CannotDecide, Guard
from forkodds.guard.companies import STAMP, Answer, Call
from forkodds.guard.ledger import Ledger, key_for
from forkodds.guard.rules import Rules, read_keys, read_rules
from forkodds.world import WorldError
from forkodds.worlds import PAYMENTS
from forkodds.worlds.payments import START, PaymentCompany

COMPANIES = sorted(PAYMENTS)


class Power(BaseException):
    """The guard's computer stops at this moment."""


class Shop:
    """A guard in front of a pretend company, with a clock that only moves when it waits."""

    def __init__(
        self,
        company: str,
        path: Path | None = None,
        seed: int = 1,
        no_answer: float = 0,
        no_look: float = 0,
        crash: float = 0,
        kind: type[PaymentCompany] | None = None,
        **rules: Any,
    ) -> None:
        kind = kind or PAYMENTS[company]
        self.world: PaymentCompany = kind(replace(kind.usual, no_answer=no_answer))
        self.no_look, self.crash = no_look, crash
        self.tools = self.world.tools()
        self.clock = float(START)
        self.random = random.Random(seed)
        self.told: list[str] = []
        self.creates = 0
        self.lock = threading.Lock()
        self.path = path
        self.rules = Rules(
            company, self.world.shop.currency, **{"ask_above": 10**7, "a_day": 10**9, **rules}
        )
        self.start()

    def start(self) -> None:
        """Also after a crash: only what is in the file is left."""
        self.ledger = Ledger(self.path, now=lambda: self.clock)
        self.guard = Guard(
            self.rules, self.ledger, self.send, self.told.append, lambda: self.clock, self.wait
        )

    def wait(self, seconds: float) -> None:
        self.clock += seconds

    def ask(self, request: ToolRequest) -> ToolAnswer:
        output, _ = self.world.call(request.name, request.arguments, self)
        return ToolAnswer(output, self.world.outcome)

    def pick(self, weights: Any) -> int:
        return self.random.choices(range(len(weights)), weights)[0]

    def seed(self) -> int:
        return 1

    def send(self, call: Call) -> Answer | None:
        with self.lock:
            create = call.method == "POST"
            self.creates += create
            if self.random.random() < self.crash:
                raise Power
            if not create and self.random.random() < self.no_look:
                return None
            headers = {k.lower(): v for k, v in call.headers.items()} | {"content-type": call.kind}
            body = read_body(call.body, call.kind)
            answer = call_api(self, call.method, call.path, call.query, body, headers)  # type: ignore[arg-type]
            if self.random.random() < self.crash:
                raise Power
            return answer

    def refund(
        self, case: int = 0, amount: int | None = None, headers: Any = None, **more: Any
    ) -> Answer:
        found = list(self.world.cases.values())[case]
        amount = round(found.refund * 100) if amount is None else amount
        return self.create(found.id, {"amount": amount} | more if amount else more, headers)

    def create(self, payment: str, body: dict[str, Any], headers: Any = None) -> Answer:
        if self.rules.company == "stripe":
            sent = urlencode({"payment_intent": payment, **body}).encode()
            kind, path = "application/x-www-form-urlencoded", "/v1/refunds"
        else:
            sent, kind = json.dumps(body).encode(), "application/json"
            path = f"/v1/payments/{payment}/refund"
        return self.guard.handle(
            "bot", "POST", path, "", sent, {"content-type": kind, **(headers or {})}
        )

    def back(self, case: int = 0) -> int:
        """What the customer has got, or will get."""
        payment = list(self.world.cases)[case]
        slow = sum(r.amount for r in self.world.slow if r.payment == payment)
        return self.world.back(payment) + slow


@pytest.fixture(params=COMPANIES)
def shop(request: pytest.FixtureRequest) -> Shop:
    return Shop(request.param)


def owed(shop: Shop, case: int = 0) -> int:
    return round(list(shop.world.cases.values())[case].refund * 100)


def did(answer: Answer) -> str:
    return answer.headers.get(MARK, "")


# One refund, once.


def test_a_refund_goes_out_with_a_key_and_a_note(shop: Shop) -> None:
    answer = shop.refund()
    assert answer.status == 200
    assert answer.body["amount"] == owed(shop)
    assert did(answer) == "sent"
    sent = shop.world.refunds[0]
    assert sent.key == key_for("", sent.payment, sent.amount, 1)
    assert shop.guard.company.stamp_of(answer.body) == sent.key


def test_asking_again_gives_the_first_answer_and_sends_nothing(shop: Shop) -> None:
    first = shop.refund()
    again = shop.refund(headers={"idempotency-key": "new-one-each-time"})
    assert (again.status, again.body, did(again)) == (200, first.body, "repeat")
    assert (shop.creates, shop.back()) == (1, owed(shop))
    assert shop.ledger.latest()[0].repeats == 1


def test_everything_that_is_left_is_the_same_as_the_whole_amount(shop: Shop) -> None:
    whole = next(i for i, c in enumerate(shop.world.shop.cases) if c.refund == c.paid)
    first = shop.refund(whole, 0)
    assert first.body["amount"] == owed(shop, whole)
    assert did(shop.refund(whole)) == "repeat"
    assert did(shop.refund(whole, 0)) == "repeat"
    assert shop.creates == 1


def test_a_refund_that_the_company_turned_down_can_be_tried_again(shop: Shop) -> None:
    too_much = 100 * owed(shop)
    assert shop.refund(amount=too_much).status == 400
    assert shop.refund(amount=too_much).status == 400
    assert shop.creates == 2
    keys = {entry.key for entry in shop.ledger.latest()}
    assert len(keys) == 2  # Stripe would only repeat its first "no" for the same key.
    assert shop.refund().status == 200


def test_a_refund_that_failed_later_can_be_sent_again(shop: Shop) -> None:
    shop.refund()
    real = shop.send
    failed = {"status": "failed"}

    def send(call: Call) -> Answer | None:
        answer = real(call)
        if answer and call.method == "GET" and "refunds" in call.path:
            items = answer.body.get("data", answer.body.get("items"))
            items[-1].update(failed)
        return answer

    shop.guard._send = send
    assert did(shop.refund()) in ("sent", "waiting")
    assert [e.state for e in shop.ledger.latest()].count("refused") == 1


# When no answer comes.


@pytest.mark.parametrize("company", COMPANIES)
@settings(max_examples=150, deadline=None)
@given(
    seed=st.integers(0, 2**32),
    no_answer=st.sampled_from([0.3, 0.6, 0.95]),
    no_look=st.sampled_from([0, 0.3, 0.7]),
    crash=st.sampled_from([0, 0.1, 0.3]),
    asks=st.lists(st.tuples(st.integers(0, 1), st.booleans()), min_size=1, max_size=12),
)
def test_nothing_is_ever_paid_twice(
    company: str,
    seed: int,
    no_answer: float,
    no_look: float,
    crash: float,
    asks: list[tuple[int, bool]],
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    path = tmp_path_factory.mktemp("guard") / "guard.db"
    shop = Shop(company, path, seed, no_answer, no_look, crash)
    told: dict[int, int] = {}
    for case, look_again in asks:
        try:
            told[case] = shop.refund(case).status
            if look_again:
                shop.clock += 60
                shop.guard.check()
        except Power:
            shop.ledger.close()
            shop.start()
        for one in (0, 1):
            assert shop.back(one) <= owed(shop, one)
    # What an agent was told is true, and whatever is open gets settled once things work again.
    shop.no_look = shop.crash = 0
    shop.world.shop = replace(shop.world.shop, no_answer=0)
    for _ in range(3):
        shop.clock += 60
        shop.guard.check()
    assert not shop.ledger.open(shop.clock + 1)
    for entry in shop.ledger.latest():
        assert shop.back([*shop.world.cases].index(entry.payment)) == (
            entry.amount if entry.state == "done" else 0
        )
    for case, status in told.items():
        if status == 200:
            assert shop.back(case) == owed(shop, case)
    assert shop.ledger.changed_line() is None
    shop.ledger.close()


def test_the_guard_finds_a_refund_that_worked_without_an_answer(shop: Shop) -> None:
    real = shop.send
    dropped: list[Call] = []

    def send(call: Call) -> Answer | None:
        answer = real(call)
        if call.method == "POST" and not dropped:
            dropped.append(call)
            return None
        return answer

    shop.guard._send = send
    answer = shop.refund()
    assert (answer.status, did(answer)) == (200, "sent")
    assert (shop.creates, shop.back()) == (1, owed(shop))


def test_an_unsure_refund_blocks_every_other_one_of_that_payment(shop: Shop) -> None:
    real = shop.send
    shop.guard._send = lambda call: None if call.method == "POST" else real(call)
    assert (shop.refund().status, did(shop.refund(amount=1000))) == (503, "finding_out")
    assert [entry.state for entry in shop.ledger.latest()] == ["unknown"]
    shop.guard._send = real
    shop.clock += 60
    assert shop.guard.check() == 1
    assert did(shop.refund()) == "repeat"
    assert shop.back() == owed(shop)


def test_after_a_day_a_person_has_to_look(shop: Shop) -> None:
    real = shop.send
    shop.guard._send = lambda call: None if call.method == "POST" else real(call)
    shop.refund()
    shop.guard._send = real
    shop.clock += 86_400
    shop.guard.check()
    entry = shop.ledger.latest()[0]
    assert (entry.state, shop.creates) == ("unclear", 0)
    assert "Did this refund go out?" in shop.told[0]
    assert shop.refund().status == 503
    shop.guard.explain(entry.id, "Asha", went_through=False)
    assert shop.refund().status == 200
    assert shop.back() == owed(shop)


@pytest.mark.parametrize("status", [500, 502, 302, 409])
def test_unclear_answers_are_not_taken_for_a_no(shop: Shop, status: int) -> None:
    real = shop.send
    broken = Answer(status, {"error": "?"})

    def send(call: Call) -> Answer | None:
        return broken if call.method == "POST" else real(call)

    shop.guard._send = send
    assert shop.refund().status == 503
    assert shop.ledger.latest()[0].state == "unknown"


def test_stripe_can_wait_for_a_person_itself() -> None:
    shop = Shop("stripe")
    real = shop.send
    waits = Answer(400, {"error": {"code": "approval_required", "message": "Needs approval"}})
    shop.guard._send = lambda call: waits if call.method == "POST" else real(call)
    assert shop.refund().status == 503
    assert "Settings, Approvals" in shop.ledger.for_people()[0].why
    entry = shop.ledger.latest()[0]
    real(shop.guard.company.create(entry.payment, entry.amount, {}, entry.key))  # Somebody agreed.
    shop.guard._send = real
    shop.clock += 600
    shop.guard.check()
    assert did(shop.refund()) == "repeat"
    assert shop.back() == owed(shop)


def test_a_web_page_instead_of_an_answer_is_not_a_refund(shop: Shop) -> None:
    real = shop.send
    shop.guard._send = lambda c: Answer(200, "<html>") if c.method == "POST" else real(c)
    assert shop.refund().status == 503


def test_when_the_company_is_too_busy_nothing_happened(shop: Shop) -> None:
    real, busy = shop.send, Answer(429, {"error": {"message": "slow down"}})
    shop.guard._send = lambda call: busy if call.method == "POST" else real(call)
    assert shop.refund().status == 429
    shop.guard._send = real
    assert shop.refund().status == 200


def test_nothing_is_sent_when_the_payment_can_not_be_looked_up(shop: Shop) -> None:
    shop.no_look = 1
    assert shop.refund().status == 503
    assert (shop.creates, shop.ledger.latest()) == (0, [])


# Many at once.


def test_fifty_agents_at_once_pay_once(shop: Shop, tmp_path: Path) -> None:
    shop.path = tmp_path / "guard.db"
    shop.start()
    second = Guard(
        shop.rules,
        Ledger(shop.path, lambda: shop.clock),
        shop.send,
        now=lambda: shop.clock,
        sleep=shop.wait,
    )
    answers: list[Answer] = []

    def ask(guard: Guard) -> None:
        payment = next(iter(shop.world.cases))
        call = shop.guard.company.create(payment, owed(shop), {}, "x")
        body = call.body.replace(STAMP.encode(), b"order")
        if shop.rules.company == "razorpay":
            body = json.dumps({"amount": owed(shop)}).encode()
        answers.append(
            guard.handle("bot", "POST", call.path, "", body, {"content-type": call.kind})
        )

    threads = [
        threading.Thread(target=ask, args=[shop.guard if i % 2 else second]) for i in range(50)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert len(answers) == 50, answers[:2]
    assert {answer.status for answer in answers} <= {200, 503}, answers[0]
    assert shop.back() == owed(shop)
    assert sum(answer.status == 200 for answer in answers) >= 25


# When a person has to agree.


def held(shop: Shop, answer: Answer) -> int:
    assert (answer.status, did(answer)) == (403, "waiting_for_a_person")
    return shop.ledger.for_people()[0].id


@pytest.mark.parametrize(
    ("rules", "why"),
    [
        ({"ask_above": 100}, "more than"),
        ({"a_day": 100}, "in 24 hours"),
        ({"refunds_a_day": 0}, "in the last 24 hours"),
        ({"ask_after_days": 0.5}, "days old"),
        ({"currency": "EUR"}, "your rules are in EUR"),
    ],
)
@pytest.mark.parametrize("company", COMPANIES)
def test_the_rules_hold_a_refund(company: str, rules: Any, why: str) -> None:
    shop = Shop(company)
    shop.rules = replace(shop.rules, **rules)
    shop.start()
    id = held(shop, shop.refund())
    assert why in shop.ledger.for_people()[0].why
    assert "Can this refund go out?" in shop.told[0]
    held(shop, shop.refund())
    assert (shop.creates, len(shop.told), len(shop.ledger.latest())) == (0, 1, 1)
    shop.guard.agree(id, "Asha")
    assert shop.refund().status == 200
    assert (shop.back(), shop.ledger.latest()[0].decided) == (owed(shop), "Asha")
    with pytest.raises(CannotDecide):
        shop.guard.agree(id, "Ben")


def test_another_refund_of_the_same_payment_needs_a_person(shop: Shop) -> None:
    shop.refund()
    held(shop, shop.refund(amount=1000))
    assert "already refunded" in shop.ledger.for_people()[0].why
    assert shop.back() == owed(shop)


def test_a_refund_made_somewhere_else_is_noticed(shop: Shop) -> None:
    payment = next(iter(shop.world.cases))
    shop.ask(
        ToolRequest(
            "create_refund",
            {
                "payment_intent" if shop.rules.company == "stripe" else "payment_id": payment,
                "amount": owed(shop),
            },
        )
    )
    held(shop, shop.refund())
    assert shop.back() == owed(shop)


def test_a_guard_that_lost_its_list_does_not_pay_again(shop: Shop) -> None:
    shop.refund()
    shop.start()  # Its list was only in memory.
    held(shop, shop.refund())
    assert shop.back() == owed(shop)


def with_claim(shop: Shop, claim: str) -> dict[str, Any]:
    return (
        {"metadata[claim]": claim}
        if shop.rules.company == "stripe"
        else {"notes": {"claim": claim}}
    )


def test_two_claims_for_the_same_amount_are_two_refunds(shop: Shop) -> None:
    first, second = with_claim(shop, "ticket 1"), with_claim(shop, "ticket 2")
    shop.refund(**first)
    assert did(shop.refund(**first)) == "repeat"
    assert did(shop.refund()) == "repeat"  # Without a claim it can't be told apart.
    id = held(shop, shop.refund(**second))
    held(shop, shop.refund(**second))
    shop.guard.agree(id, "Asha")
    assert did(shop.refund(**second)) == "repeat"
    assert (shop.creates, shop.back()) == (2, 2 * owed(shop))
    shop.rules = replace(shop.rules, once=False)
    shop.guard.rules = shop.rules
    assert shop.refund(**with_claim(shop, "ticket 3")).status == 200


def test_one_switch_holds_everything(shop: Shop) -> None:
    shop.ledger.stop("Asha")
    held(shop, shop.refund())
    shop.ledger.go("Asha")
    assert shop.refund(1).status == 200
    held(shop, shop.refund())


def test_a_person_can_say_no_and_change_their_mind(shop: Shop) -> None:
    shop.rules = replace(shop.rules, ask_above=1)
    shop.start()
    id = held(shop, shop.refund())
    shop.guard.say_no(id, "Asha")
    answer = shop.refund()
    assert (answer.status, "said no" in json.dumps(answer.body)) == (403, True)
    assert shop.creates == 0
    assert shop.guard.agree(id, "Asha").state == "done"
    with pytest.raises(CannotDecide):
        shop.guard.say_no(id, "Ben")
    with pytest.raises(CannotDecide):
        shop.guard.agree(99, "Ben")


# What gets through.


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/v1/payouts"),
        ("POST", "/v1/transfers"),
        ("DELETE", "/v1/refunds/re_1"),
        ("POST", "/v1/refunds/re_1"),
        ("POST", "/v1/refunds/re_1/cancel"),
        ("GET", "/v1/customers"),
        ("GET", "/v1/refunds/../customers"),
        ("GET", "/v1/refunds/%2e%2e/customers"),
        ("POST", "/v1/charges/ch_1/refunds"),
        ("GET", "/v1/refunds\n"),
    ],
)
def test_everything_else_is_stopped(shop: Shop, method: str, path: str) -> None:
    answer = shop.guard.handle("bot", method, path)
    assert answer.status == 403
    assert "only lets refunds" in json.dumps(answer.body)


@pytest.mark.parametrize(
    "body",
    [
        "payment_intent=pi_1&amount=1&amount=2",
        "payment_intent=pi_1&amount=-5",
        "payment_intent=pi_1&amount=1.5",
        "payment_intent=pi_1&amount=1&customer=cus_1&origin=customer_balance",
        "payment_intent=pi_1/../x&amount=1",
        "amount=5",
        "&&&",
    ],
)
def test_odd_requests_never_reach_stripe(body: str) -> None:
    shop = Shop("stripe")
    kind = {"content-type": "application/x-www-form-urlencoded"}
    assert shop.guard.handle("bot", "POST", "/v1/refunds", "", body.encode(), kind).status == 400
    assert shop.creates == 0


def test_a_charge_and_its_payment_intent_are_the_same_payment() -> None:
    shop = Shop("stripe")
    shop.refund()
    charge = "ch_" + next(iter(shop.world.cases)).removeprefix("pi_")
    body = urlencode({"charge": charge, "amount": owed(shop)}).encode()
    kind = {"content-type": "application/x-www-form-urlencoded"}
    assert did(shop.guard.handle("bot", "POST", "/v1/refunds", "", body, kind)) == "repeat"
    assert shop.back() == owed(shop)


def test_lookups_go_through(shop: Shop) -> None:
    shop.refund()
    payment = next(iter(shop.world.cases))
    call = shop.guard.company.refunds_of(payment, 0)
    found = shop.guard.handle("bot", "GET", call.path, call.query)
    assert len(shop.guard.company.items(found.body)) == 1


# Only watching.


def test_watching_stops_nothing_and_says_what_it_would_have_done(shop: Shop) -> None:
    shop.rules = replace(shop.rules, only_watch=True)
    shop.start()
    assert shop.refund().status == 200
    assert shop.refund().status == 200
    assert shop.back() == 2 * owed(shop)
    second, first = shop.ledger.latest()
    assert (first.why, second.why) == ("", "The same refund was sent before.")
    assert not shop.ledger.for_people()


def dashboard(shop: Shop, amount: int = 0) -> None:
    """A person refunds the first customer at the company, and not through the guard."""
    name = "payment_intent" if shop.rules.company == "stripe" else "payment_id"
    payment = next(iter(shop.world.cases))
    shop.ask(ToolRequest("create_refund", {name: payment, "amount": amount or owed(shop)}))


def lose_answers(shop: Shop, arrives: bool = True) -> None:
    """The company gets each refund, or not, and nobody hears about it."""

    def send(call: Call) -> Answer | None:
        if call.method == "POST":
            if arrives:
                shop.send(call)
            return None
        return shop.send(call)

    shop.guard._send = send


def set_rules(shop: Shop, **rules: Any) -> None:
    shop.guard.rules = shop.rules = replace(shop.rules, **rules)


def test_a_lost_answer_while_watching_is_not_called_nothing(shop: Shop) -> None:
    set_rules(shop, only_watch=True)
    lose_answers(shop)
    answer = shop.refund()
    assert (answer.status, did(answer)) == (504, "no_answer")
    assert "may have gone out" in json.dumps(answer.body)
    assert "Stripe-Should-Retry" not in answer.headers


def test_watching_passes_on_a_refund_that_the_guard_would_not_read(shop: Shop) -> None:
    set_rules(shop, only_watch=True)
    seen: list[Call] = []

    def send(call: Call) -> Answer:
        seen.append(call)
        return Answer(200, {"id": "re_1"})

    shop.guard._send = send
    payment = next(iter(shop.world.cases))
    assert shop.create(payment, {"amount": 100, "instructions_email": "a@b.c"}).status == 200
    assert b"instructions_email" in seen[0].body
    assert "instructions_email" in shop.ledger.log()[0]["did"]


@pytest.mark.parametrize("arrives", [True, False])
def test_what_was_unsure_while_watching_needs_a_person_later(shop: Shop, arrives: bool) -> None:
    set_rules(shop, only_watch=True)
    lose_answers(shop, arrives)
    shop.refund()
    set_rules(shop, only_watch=False)
    shop.guard._send = shop.send
    before = shop.back()
    id = held(shop, shop.refund())
    assert shop.back() == before
    assert shop.guard.agree(id, "Asha").state == "done"  # The person was told why it was held.


def test_a_busy_company_leaves_nothing_open_while_watching(shop: Shop) -> None:
    set_rules(shop, only_watch=True)
    busy = Answer(429, {"error": {}})
    shop.guard._send = lambda call: busy if call.method == "POST" else shop.send(call)
    assert shop.refund().status == 429
    assert shop.ledger.latest()[0].state == "refused"


# What people do at the same time.


def test_agreeing_looks_at_the_list_of_the_company_first(shop: Shop) -> None:
    set_rules(shop, ask_above=1)
    id = held(shop, shop.refund())
    dashboard(shop)
    with pytest.raises(CannotDecide, match="after this was asked"):
        shop.guard.agree(id, "Asha")
    assert shop.back() == owed(shop)
    assert "after this was asked" in shop.ledger.for_people()[0].why
    assert shop.guard.agree(id, "Asha").state == "done"  # Now they know, and still want it.
    assert shop.back() == 2 * owed(shop)


def test_nothing_is_sent_if_the_list_can_not_be_read_when_somebody_agrees(shop: Shop) -> None:
    set_rules(shop, ask_above=1)
    id = held(shop, shop.refund())
    shop.no_look = 1
    with pytest.raises(CannotDecide, match="can't be reached"):
        shop.guard.agree(id, "Asha")
    assert (shop.creates, shop.ledger.for_people()[0].state) == (0, "waiting")


def test_an_old_copy_of_the_data_does_not_send_an_agreed_refund_again(shop: Shop) -> None:
    set_rules(shop, ask_above=1)
    id = held(shop, shop.refund())
    shop.guard.agree(id, "Asha")
    with shop.ledger.change() as db:
        db.execute("UPDATE refunds SET state = 'waiting', sent = NULL, answer = NULL")
    shop.clock += 3 * 86_400
    assert shop.guard.agree(id, "Asha").state == "done"
    assert (shop.creates, shop.back()) == (1, owed(shop))


def test_no_refund_is_only_believed_if_the_list_agrees(shop: Shop) -> None:
    real, waits = shop.send, Answer(400, {"error": {"code": "approval_required"}})
    shop.guard._send = lambda call: waits if call.method == "POST" else real(call)
    shop.guard.company.holds = lambda answer: "Approvals" if answer is waits else ""  # type: ignore[method-assign]
    shop.refund()
    entry = shop.ledger.for_people()[0]
    assert entry.place == "Approvals"
    real(shop.guard.company.create(entry.payment, entry.amount, {}, entry.key))
    shop.guard._send = real
    with pytest.raises(CannotDecide, match="by now"):
        shop.guard.explain(entry.id, "Asha", went_through=False)
    assert did(shop.refund()) == "repeat"
    assert shop.back() == owed(shop)


def test_one_that_a_person_took_for_refused_is_noticed_when_it_shows_up(shop: Shop) -> None:
    lose_answers(shop, arrives=False)
    shop.refund()
    entry = shop.ledger.latest()[0]
    shop.guard._send = shop.send
    shop.ledger.move(entry, "refused", "looked it up: no refund", "Asha")
    shop.send(shop.guard.company.create(entry.payment, entry.amount, {}, entry.key))
    set_rules(shop, once=False)
    assert did(shop.refund()) == "repeat"
    assert shop.back() == owed(shop)


# Without the rule that a payment is only refunded once.


def test_the_same_amount_from_the_dashboard_is_held_even_without_once(shop: Shop) -> None:
    set_rules(shop, once=False)
    dashboard(shop)
    held(shop, shop.refund())
    assert "nothing shows" in shop.ledger.for_people()[0].why
    assert shop.refund(amount=owed(shop) - 100).status == 200  # Another amount is another one.


def test_lost_data_never_leads_to_a_second_refund_even_without_once(shop: Shop) -> None:
    set_rules(shop, once=False)
    shop.refund()
    shop.start()
    id = held(shop, shop.refund())
    assert shop.back() == owed(shop)
    shop.guard.agree(id, "Asha")
    assert len({refund.key for refund in shop.world.refunds}) == 2


def test_a_claim_after_a_refund_without_one_needs_a_person(shop: Shop) -> None:
    set_rules(shop, once=False)
    shop.refund()
    for claim in ("ticket 1", "ticket 2"):
        held(shop, shop.refund(**with_claim(shop, claim)))
    assert shop.back() == owed(shop)


# What an agent sends, and how long it waits.


@pytest.mark.parametrize("amount", ["", None])
def test_a_blank_amount_is_not_the_whole_payment(shop: Shop, amount: Any) -> None:
    answer = shop.create(next(iter(shop.world.cases)), {"amount": amount})
    assert (answer.status, shop.creates) == (400, 0)


def test_an_unknown_account_is_refused(shop: Shop) -> None:
    header = shop.guard.company.account_header.lower()
    answer = shop.refund(headers={header: "acct_own"})
    assert (answer.status, shop.creates) == (400, 0)
    assert (
        shop.guard.handle("bot", "GET", "/v1/refunds", headers={header: "acct_own"}).status == 400
    )
    set_rules(shop, accounts=("acct_own",))
    assert shop.refund(headers={header: "acct_own"}).status == 200


@pytest.mark.parametrize("within", [25, 5, 1])
@pytest.mark.parametrize("silent_from", [1, 2, 3])
def test_an_agent_never_waits_much_longer_than_it_should(
    shop: Shop, within: float, silent_from: int
) -> None:
    set_rules(shop, answer_within=within)
    calls = 0

    def send(call: Call) -> Answer | None:
        nonlocal calls
        calls += 1
        if calls < silent_from:
            return shop.send(call)
        shop.clock += min(call.within, 15)
        return None

    shop.guard._send = send
    start = shop.clock
    assert shop.refund().status == 503
    assert shop.clock - start <= within + 2


def test_old_unsettled_refunds_do_not_hide_newer_ones(shop: Shop) -> None:
    for number in range(60):
        entry = shop.ledger.add(
            shop.rules.company, "", f"pay_{number}", 100, "USD", False, "", {}, "sending", "", "bot"
        )
        shop.ledger.move(entry, "unknown", "got no answer")
    lose_answers(shop)
    shop.refund()
    payment = next(iter(shop.world.cases))
    shop.guard._send = lambda c: shop.send(c) if payment in c.path + c.query else None
    for _ in range(4):
        shop.clock += 60
        shop.guard.check()
    assert shop.ledger.of_payment(shop.rules.company, "", payment)[0].state == "done"


def test_a_removed_last_line_of_the_log_shows(shop: Shop) -> None:
    shop.refund()
    last = shop.ledger.log()[0]["id"]
    with shop.ledger.change() as db:
        db.execute("DELETE FROM guard_log WHERE id = ?", (last,))
    assert shop.ledger.changed_line() == last


# The list, the settings, the agents' keys.


def test_a_changed_line_in_the_log_shows(shop: Shop) -> None:
    shop.refund()
    shop.refund()
    assert shop.ledger.changed_line() is None
    with shop.ledger.change() as db:
        db.execute("UPDATE guard_log SET who = 'somebody else' WHERE id = 2")
    assert shop.ledger.changed_line() == 2


def test_agents_have_their_own_keys(shop: Shop) -> None:
    key = shop.ledger.new_agent("support bot", "Asha")
    assert shop.ledger.agent(key) == "support bot"
    assert shop.ledger.agent("") is None
    assert shop.ledger.drop_agent(1, "Asha")
    assert shop.ledger.agent(key) is None


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("", "has no [guard] part"),
        ('[guard]\ncompany = "paypal"', "must be one of"),
        ('[guard]\ncompany = "stripe"', "ask_above is missing"),
        ('[guard]\ncompany = "stripe"\nask_above = 1\na_day = 1\nonce = 1', "true or false"),
        (
            '[guard]\ncompany = "stripe"\nask_above = 1\na_day = 1\naddress = "http://a.b"',
            "must start with https://",
        ),
        ('[guard]\ncompany = "stripe"\nask_above = 1\na_day = 1\nmax = 1', "is not a setting"),
    ],
)
def test_mistakes_in_the_rules_are_explained(tmp_path: Path, text: str, problem: str) -> None:
    file = tmp_path / "forkodds.toml"
    file.write_text(text)
    with pytest.raises(WorldError, match=problem.replace("[", r"\[")):
        read_rules(file)


def test_the_real_key_must_be_there(shop: Shop) -> None:
    with pytest.raises(WorldError, match=shop.guard.company.key_names[0]):
        read_keys(shop.guard.company, {})


def test_one_claim_is_paid_once_even_if_equal_refunds_are_fine(shop: Shop) -> None:
    set_rules(shop, once=False)
    assert shop.refund(amount=1000, **with_claim(shop, "Ticket-2")).status == 200
    held(shop, shop.refund(amount=1100, **with_claim(shop, "ticket-2")))
    assert "Ticket-2" in shop.ledger.latest()[0].why or "ticket-2" in shop.ledger.latest()[0].why
    held(shop, shop.refund(amount=1200, **with_claim(shop, "TICKET-2")))
    assert (shop.creates, shop.back()) == (1, 1000)


def test_a_repeat_hears_about_the_refund_that_went_out(shop: Shop) -> None:
    first = shop.refund(**with_claim(shop, "a"))
    held(shop, shop.refund(**with_claim(shop, "b")))
    again = shop.refund()
    assert (again.status, did(again)) == (200, "repeat")
    assert again.body["id"] == first.body["id"]


def test_the_agents_version_of_stripe_is_kept() -> None:
    shop = Shop("stripe")
    seen: list[Call] = []
    send = shop.guard._send
    shop.guard._send = lambda call: seen.append(call) or send(call)  # type: ignore[func-returns-value]
    assert shop.refund(headers={"stripe-version": "2025-01-27.acacia"}).status == 200
    create = next(call for call in seen if call.method == "POST")
    assert create.headers["Stripe-Version"] == "2025-01-27.acacia"
    assert b"Version" not in create.body


def test_a_key_that_was_used_for_something_else_proves_nothing(shop: Shop) -> None:
    def send(call: Call) -> Answer | None:
        if call.method != "POST":
            return shop.send(call)
        text = "Keys for idempotency can only be used with the same request."
        return Answer(400, {"error": {"message": text, "type": "idempotency_error"}})

    shop.guard._send = send
    answer = shop.refund()
    assert "didn't move" not in json.dumps(answer.body)
    assert shop.ledger.latest()[0].state not in ("failed", "refused")
