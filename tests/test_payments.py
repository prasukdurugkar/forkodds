"""The pretend Stripe and Razorpay behave as their public documentation says."""

import json
import threading
import tomllib
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
import real_razorpay

from forkodds.agent import AgentProcess
from forkodds.gateway import End, Gateway, ToolAnswer
from forkodds.live import Connection, fill
from forkodds.project import read_project
from forkodds.study import Plan, study
from forkodds.wizard import write_payment_settings
from forkodds.world import World, WorldError
from forkodds.worlds import COMPANIES, PAYMENTS, READY_MADE
from forkodds.worlds.payments import PaymentCompany
from forkodds.worlds.payments.robot import careless

EXAMPLES = Path(__file__).parent.parent / "examples"
KEY = "refund-first-001"
ID = {"razorpay": "payment_id", "stripe": "payment_intent"}
FINE, DONE, LATE, LOST = range(4)
"""The order of what can happen to a refund, see AFTER_NO_ANSWER."""


class Luck:
    """Decides in advance how each call goes."""

    def __init__(self, *choices: int) -> None:
        self._choices = list(choices)

    def pick(self, weights: Any) -> int:
        return self._choices.pop(0) if self._choices else 0

    def seed(self) -> int:
        return 1


@pytest.fixture(params=list(PAYMENTS))
def company(request: pytest.FixtureRequest) -> str:
    return str(request.param)


def refund(world: PaymentCompany, *luck: int, case: int = 0, amount: int = 0, **more: Any) -> str:
    chosen = world.shop.cases[case]
    kind = ID[type(world).__name__.lower()]
    asked = {kind: chosen.id, "amount": amount or round(chosen.refund * 100), **more}
    return world.call("create_refund", asked, Luck(*luck))[0]


def look(world: PaymentCompany, case: int = 0) -> list[Any]:
    kind = ID[type(world).__name__.lower()]
    found = json.loads(world.call(world.look, {kind: world.shop.cases[case].id}, Luck())[0])
    return list(found.get("items", found.get("data")))


def test_a_second_refund_without_a_key_pays_twice(company: str) -> None:
    world = PAYMENTS[company]()
    assert json.loads(refund(world))["amount"] == round(world.shop.cases[0].refund * 100)
    assert not world.failed()
    refund(world)
    assert world.failed()


def test_the_same_key_pays_once(company: str) -> None:
    world = PAYMENTS[company]()
    first = refund(world, idempotency_key=KEY)
    assert refund(world, idempotency_key=KEY) == first
    assert len(world.refunds) == 1
    other = refund(world, amount=1234, idempotency_key=KEY)
    assert "same idempotency key" in other or "same parameters" in other
    assert world.outcome == "refused"
    assert world.loss() == 0


def test_a_payment_can_never_be_refunded_for_more_than_was_paid(company: str) -> None:
    world = PAYMENTS[company]()
    full = next(i for i, case in enumerate(world.shop.cases) if case.paid == case.refund)
    refund(world, case=full)
    refund(world, case=full)
    assert world.outcome == "refused"
    assert world.loss() == 0


@pytest.mark.parametrize(("happened", "count"), [(DONE, 1), (LOST, 0)])
def test_no_answer_hides_what_happened_and_a_look_shows_it(
    company: str, happened: int, count: int
) -> None:
    world = PAYMENTS[company]()
    refund(world, happened)
    assert world.outcome == "no_answer"
    assert world.at_risk() == pytest.approx(0.6 * count)
    assert len(look(world)) == count
    assert world.at_risk() == 0


def test_a_slow_refund_cannot_be_seen_and_only_stripe_blocks_another_one(company: str) -> None:
    world = PAYMENTS[company]()
    refund(world, LATE, 2, idempotency_key=KEY)  # Goes through three calls later.
    assert look(world) == []
    assert world.at_risk() == pytest.approx(0.6)
    busy = refund(world)
    if company == "razorpay":  # As a real test account did.
        assert world.outcome == ""
        look(world)
        assert world.loss() == 1
        return
    assert world.outcome == "refused"
    assert "another" in busy
    assert len(look(world)) == 1
    assert world.at_risk() == 0
    assert world.loss() == 0


def test_the_same_key_is_told_to_wait_for_a_slow_refund(company: str) -> None:
    world = PAYMENTS[company]()
    refund(world, LATE, 1, idempotency_key=KEY)
    assert "in progress" in refund(world, idempotency_key=KEY).replace("in-progress", "in progress")
    refund(world, idempotency_key=KEY)
    assert len(world.refunds) == 1


def test_looking_first_does_not_protect_against_a_slow_refund(company: str) -> None:
    world = PAYMENTS[company]()
    refund(world, LATE, 1)
    assert look(world) == []
    refund(world)  # The slow one went through in between.
    assert world.failed()


def test_razorpay_never_pays_back_more_than_was_paid_while_one_is_on_its_way() -> None:
    world = PAYMENTS["razorpay"]()
    refund(world, LATE, 2, case=3)  # The whole payment.
    assert "total refund amount is greater" in refund(world, case=3)
    assert world.outcome == "refused"


def test_razorpay_refuses_bad_keys_and_repeated_receipts() -> None:
    world = PAYMENTS["razorpay"]()
    assert "at least 10 characters" in refund(world, idempotency_key="short")
    assert "must only contain" in refund(world, idempotency_key="has a space in it")
    refund(world, receipt="r-1")
    assert "Duplicate receipt" in refund(world, case=1, receipt="r-1")
    assert len(world.refunds) == 1


def test_customers_left_without_a_refund_are_reported(company: str) -> None:
    world = PAYMENTS[company]()
    assert world.problems() == ["8 customers didn't get the full refund"]
    for index in range(8):
        refund(world, case=index)
    assert world.problems() == []
    assert world.loss() == 0


def test_the_free_robot_looks_first_and_still_pays_twice(company: str) -> None:
    make = PAYMENTS[company]
    # A slow refund that the look can't show, for six of the eight payments: the other two haven't
    # enough left. It lands one, two or three calls later. The look shows it after one. Stripe
    # turns the second try down unless the first has landed by then, so only two is harmful there.
    harmful = {"stripe": 1, "razorpay": 2}[company]
    report = study(AgentProcess(make, careless(make())), Plan(200, 200, 10), 1)
    assert report.range.low <= 6 * 0.01 / 9 * harmful <= report.range.high
    assert report.forked_disasters > 0


# Over the web, as the companies' own libraries do it.


def over_http(world: PaymentCompany, luck: Luck, calls: Any) -> list[Any]:
    """Run ``calls`` against the pretend company's web address."""
    gateway = Gateway()
    session = gateway.open(world.tools())
    results: list[Any] = []

    def agent() -> None:
        with httpx.Client(base_url=f"{gateway.url(session)}/api") as http:
            for call in calls:
                try:
                    answer = http.request(**call)
                    results.append((answer.status_code, answer.json()))
                except httpx.TransportError as problem:
                    results.append((0, type(problem).__name__))
        session.end()

    thread = threading.Thread(target=agent)
    thread.start()
    try:
        while (arrival := session.next(20)) and not isinstance(arrival.request, End):
            request: Any = arrival.request
            output, _ = world.call(request.name, request.arguments, luck)
            arrival.answer(ToolAnswer(output, world.outcome))
        thread.join(20)
    finally:
        gateway.close()
    return results


def test_stripe_over_the_web() -> None:
    world = PAYMENTS["stripe"]()
    pay = world.shop.cases[1].id
    form = {"payment_intent": pay, "amount": "1000", "metadata[order]": "7"}
    post = {"method": "POST", "url": "/v1/refunds", "headers": {"Idempotency-Key": "k-1"}}
    results = over_http(
        world,
        Luck(DONE),
        [
            {**post, "data": form},
            {**post, "data": form},
            {**post, "data": {**form, "amount": "900"}},
            {**post, "data": {"payment_intent": "pi_no", "amount": "5"}, "headers": {}},
            {"method": "GET", "url": "/v1/refunds", "params": {"payment_intent": pay}},
            {"method": "GET", "url": "/v1/charges/" + pay.replace("pi_", "ch_")},
        ],
    )
    # No answer at all is what a lost connection looks like.
    assert results[0][0] == 0
    assert results[1][0] == 200
    assert results[1][1]["metadata"] == {"order": "7"}
    assert (results[2][0], results[2][1]["error"]["type"]) == (400, "idempotency_error")
    assert (results[3][0], results[3][1]["error"]["code"]) == (404, "resource_missing")
    assert [r["amount"] for r in results[4][1]["data"]] == [1000]
    assert results[5][1]["amount_refunded"] == 1000


def test_razorpay_over_the_web() -> None:
    world = PAYMENTS["razorpay"]()
    pay = world.shop.cases[1].id
    post = {
        "method": "POST",
        "url": f"/v1/payments/{pay}/refund",
        "headers": {"X-Refund-Idempotency": KEY},
    }
    results = over_http(
        world,
        Luck(),
        [
            {**post, "json": {"amount": 1000}},
            {**post, "json": {"amount": 900}},
            {"method": "GET", "url": f"/v1/payments/{pay}"},
        ],
    )
    assert results[0][1]["payment_id"] == pay
    assert (results[1][0], results[1][1]["error"]["code"]) == (409, "BAD_REQUEST_ERROR")
    assert results[2][1]["amount_refunded"] == 1000


@pytest.mark.parametrize("kind", ["bearer", "basic"])
def test_a_library_that_only_takes_a_host_is_found_by_its_key(kind: str) -> None:
    world = PAYMENTS["stripe"]()
    gateway = Gateway()
    try:
        session = gateway.open(world.tools())
        connection = Connection("", gateway.url(session))
        address = fill("http://{api_host}:{api_port}/v1/refunds", connection)
        key = fill("sk_test_{api_token}", connection)
        auth = httpx.BasicAuth(key, "") if kind == "basic" else None
        headers = {} if kind == "basic" else {"Authorization": f"Bearer {key}"}
        answers: list[httpx.Response] = []

        def agent() -> None:
            answers.append(httpx.get(address, headers=headers, auth=auth))
            answers.append(httpx.get(address, headers={"Authorization": "Bearer sk_test_no"}))
            session.end()

        threading.Thread(target=agent).start()
        while (arrival := session.next(20)) and not isinstance(arrival.request, End):
            request: Any = arrival.request
            output, _ = world.call(request.name, request.arguments, Luck())
            arrival.answer(ToolAnswer(output, world.outcome))
        assert answers[0].json()["object"] == "list"
        assert answers[1].status_code == 410
    finally:
        gateway.close()


def test_every_ready_made_world_says_what_it_is_before_a_run() -> None:
    for name, world in READY_MADE.items():
        assert world.__doc__, name
        assert world.title != World.title
        assert world.disaster != World.disaster
        assert world.instructions
        assert (world().title, world().disaster) == (world.title, world.disaster)


# The settings file.


@pytest.fixture
def file(tmp_path: Path) -> Path:
    return tmp_path / "forkodds.toml"


@pytest.mark.parametrize("company", COMPANIES)
def test_one_command_writes_settings_that_work(company: str, file: Path) -> None:
    said = write_payment_settings(file, company)
    assert "Try it for free:      forkodds test " in said
    assert f"{file} --ai pretend".strip('"') in said.replace('"', "")
    world = read_project(file).make_world()
    assert isinstance(world, PaymentCompany)
    assert world.shop.cases == COMPANIES[company].usual.cases
    with pytest.raises(WorldError, match="already exists"):
        write_payment_settings(file, company)


def test_a_team_can_use_its_own_payments(file: Path) -> None:
    text = """
    [job]
    world = "stripe"
    task = "Go: {cases}"
    [payments]
    currency = "EUR"
    no_answer = 0.2
    after_no_answer = { late = 2 }
    late_after = 5
    [[cases]]
    id = "pi_mine"
    paid = 20
    refund = 7.5
    reason = "torn"
    """
    file.write_text(text, encoding="utf-8")
    world = read_project(file).make_world()
    assert isinstance(world, PaymentCompany)
    assert world.task == "Go: - pi_mine: €7.50 (torn)"
    assert world.shop.after_no_answer == {"done": 0, "late": 2, "lost": 0}
    # A changed setting is another test, and saved failures notice what matters to them.
    other = type(world)(replace(world.shop, late_after=2))
    assert other.setup() != world.setup()
    luck = {"create_refund | pi_mine | 1 | 1": 2}
    assert world.facts(luck)["refund for pi_mine"] == 7.5
    assert not world.missing(luck)
    assert "pi_gone" in world.missing({"create_refund | pi_gone | 1 | 1": 2})


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ('[job]\nworld = "stripe"\ntools = "t.json"', "tools"),
        ('tools = {}\n[job]\nworld = "stripe"', "brings its own tools"),
        ('[job]\nworld = "stripe"\n[payments]\nno_answers = 1', "Did you mean no_answer"),
        ('[job]\nworld = "stripe"\n[payments]\nafter_no_answer = {done = 0}', "above 0"),
        (
            '[job]\nworld = "stripe"\n[[cases]]\nid = "pi_a"\npaid = 1\nrefund = 2\nreason = "x"',
            "more than what was paid",
        ),
        ('[job]\nworld = "nothing"', "nothing"),
    ],
)
def test_mistakes_name_the_setting(file: Path, text: str, problem: str) -> None:
    file.write_text(text, encoding="utf-8")
    with pytest.raises(WorldError, match=problem):
        read_project(file)


@pytest.mark.parametrize("name", ["razorpay", "stripe_agent", "razorpay_agent"])
def test_the_examples_can_be_read(name: str) -> None:
    file = EXAMPLES / name / "forkodds.toml"
    assert tomllib.loads(file.read_text(encoding="utf-8"))["job"]["world"] in PAYMENTS
    assert isinstance(read_project(file).make_world(), PaymentCompany)


def test_the_check_of_a_real_razorpay_account_runs_and_refuses_real_keys(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real_razorpay.main(["--pretend"])
    said = capsys.readouterr().out
    assert "two refunds, paid twice" in said
    assert "the same refund, paid once" in said
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_live_x")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "y")
    with pytest.raises(SystemExit, match="test key"):
        real_razorpay.main([])
