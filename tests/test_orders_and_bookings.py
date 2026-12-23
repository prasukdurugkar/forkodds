"""The pretend WooCommerce and Cal.com. Their systems can't tell a second try apart."""

import json
from pathlib import Path
from typing import Any

import pytest
from test_payments import DONE, LATE, LOST, Luck, over_http

from forkodds.advice import advise
from forkodds.agent import AgentProcess
from forkodds.project import read_project
from forkodds.study import Plan, Report, study
from forkodds.wizard import write_payment_settings
from forkodds.world import WorldError
from forkodds.worlds.payments import PaymentCompany
from forkodds.worlds.payments.calcom import EVENT, OTHERS, TAKEN, CalCom
from forkodds.worlds.payments.robot import careless
from forkodds.worlds.payments.woocommerce import WooCommerce

ASHA, IMRAN = "asha.pawar@kaveristudio.in", "imran.shaikh@northline.co"
TEN, NOON = "2026-01-06T10:00:00Z", "2026-01-06T12:00:00Z"
ORDERS = "/wp-json/wc/v3/orders"


def use(world: PaymentCompany, name: str, *luck: int, **given: Any) -> Any:
    output, _ = world.call(name, given, Luck(*luck))
    try:
        return json.loads(output)
    except ValueError:
        return output


def order(world: WooCommerce, *luck: int, email: str = ASHA, total: str = "118.00") -> Any:
    lines = [{"name": "Oak side table", "quantity": 2, "total": total}]
    return use(world, "create_order", *luck, billing={"email": email}, line_items=lines)


def book(world: CalCom, *luck: int, email: str = ASHA, start: str = TEN) -> Any:
    who = {"name": "Asha Pawar", "email": email, "timeZone": "UTC"}
    return use(world, "create_booking", *luck, eventTypeId=EVENT, start=start, attendee=who)


# Orders.


def test_a_second_order_is_a_second_order() -> None:
    world = WooCommerce()
    assert "timed out" in order(world, DONE)
    assert not world.failed()
    assert world.at_risk() > 0
    made = order(world)
    assert (made["status"], made["total"]) == ("pending", "118.00")
    assert world.failed()
    # Cancelling it later doesn't undo the harm: it may be packed by then.
    assert use(world, "update_order", id=made["id"], status="cancelled")["status"] == "cancelled"
    assert world.failed()
    assert world.problems() == ["7 customers didn't get their order"]


def test_a_wrong_order_can_be_cancelled_and_entered_again() -> None:
    world = WooCommerce()
    made = order(world, total="18.00")
    use(world, "update_order", id=made["id"], status="cancelled")
    order(world)
    assert not world.failed()
    assert order(WooCommerce(), total="1180.00")
    assert "opened again" in use(world, "update_order", id=made["id"], status="pending")


def test_a_slow_order_is_not_on_the_list_yet() -> None:
    world = WooCommerce()
    order(world, LATE, 1)
    assert use(world, "list_orders", search=ASHA) == []
    assert world.at_risk() > 0
    found = use(world, "list_orders", search=ASHA)
    assert [each["billing"]["email"] for each in found] == [ASHA]
    assert world.at_risk() == 0


def test_a_slow_order_arrives_after_the_agent_has_finished() -> None:
    world = WooCommerce()
    order(world, LATE, 2)
    order(world)
    assert not world.failed()
    [note, harm] = world.close_run()
    assert "went through after the end" in note
    assert "more than one order" in harm
    assert world.failed()
    assert world.close_run() == ()


def test_what_the_order_list_shows() -> None:
    world = WooCommerce()
    first, second = order(world), order(world, email=IMRAN, total="64.50")
    assert [o["id"] for o in use(world, "list_orders")] == [second["id"], first["id"]]
    assert [o["id"] for o in use(world, "list_orders", per_page=1, page=2)] == [first["id"]]
    assert use(world, "list_orders", status="cancelled") == []
    assert use(world, "get_order", id=first["id"])["number"] == str(first["id"])
    assert "Invalid ID" in use(world, "get_order", id=1)


@pytest.mark.parametrize(
    ("given", "text"),
    [
        ({"billing": {"email": "x@y.z"}, "line_items": [{"quantity": 1}]}, "today's list"),
        ({"billing": {"email": ASHA}, "line_items": []}, "at least one product"),
        (
            {"billing": {"email": ASHA}, "line_items": [{"quantity": 1, "total": "NaN"}]},
            "must be a number",
        ),
    ],
)
def test_orders_that_are_refused(given: dict[str, Any], text: str) -> None:
    world = WooCommerce()
    assert text in use(world, "create_order", **given)
    assert not world.refunds


def test_orders_over_the_web() -> None:
    line = {"product_id": 93, "quantity": 2}
    body = {"billing": {"email": ASHA}, "line_items": [line], "set_paid": True, "meta_data": []}
    post = {"method": "POST", "url": ORDERS, "json": body}
    results = over_http(
        WooCommerce(),
        Luck(DONE),
        [
            post,
            {"method": "GET", "url": ORDERS, "params": {"search": ASHA, "per_page": 5}},
            {"method": "GET", "url": f"{ORDERS}/7301"},
            {"method": "PUT", "url": f"{ORDERS}/7301", "json": {"status": "cancelled"}},
            {"method": "GET", "url": f"{ORDERS}/1"},
            post,
        ],
    )
    assert results[0][0] == 0  # It got through, but the answer was lost.
    # An order that names only product numbers costs what the customer ordered for.
    assert [(o["total"], o["status"]) for o in results[1][1]] == [("118.00", "processing")]
    assert (results[2][0], results[3][1]["status"]) == (200, "cancelled")
    assert (results[4][0], results[4][1]["data"]["status"]) == (404, 404)
    assert (results[5][0], results[5][1]["id"]) == (201, 7302)


# Bookings.


def test_the_time_is_taken_by_the_first_try() -> None:
    world = CalCom()
    assert "timed out" in book(world, DONE)
    assert TAKEN in book(world)
    free = use(world, "get_availability", eventTypeId=EVENT, start="2026-01-06", end="2026-01-06")
    times = [slot["start"] for slot in free["data"]["2026-01-06"]]
    assert TEN not in times
    assert not world.failed()
    assert book(world, start=NOON)["data"]["status"] == "accepted"
    assert world.failed()


def test_a_lost_booking_can_be_made_again() -> None:
    world = CalCom()
    book(world, LOST)
    assert book(world)["data"]["start"] == TEN
    assert not world.failed()


def test_a_slow_booking_fails_when_the_time_is_gone() -> None:
    world = CalCom()
    book(world, LATE, 1)
    assert book(world)["status"] == "success"
    use(world, "get_bookings")
    assert not world.failed()
    assert len(world.active(ASHA)) == 1


def test_moving_and_cancelling() -> None:
    world = CalCom()
    uid = book(world)["data"]["uid"]
    moved = use(world, "reschedule_booking", bookingUid=uid, start="2026-01-06T13:00:00+01:00")
    assert moved["data"]["start"] == NOON
    assert TAKEN in book(world, email=IMRAN, start=NOON)
    assert TAKEN in use(world, "reschedule_booking", bookingUid=uid, start="2026-01-06T10:30:00Z")
    assert use(world, "cancel_booking", bookingUid=uid)["data"]["status"] == "cancelled"
    assert "already cancelled" in use(world, "cancel_booking", bookingUid=uid)
    assert use(world, "get_bookings", attendeeEmail=ASHA)["data"] == []
    assert len(use(world, "get_bookings", attendeeEmail=ASHA, status="cancelled")["data"]) == 1
    book(world)
    assert not world.failed()


@pytest.mark.parametrize("change", ["cancel_booking", "reschedule_booking"])
def test_changing_a_strangers_booking_is_a_disaster(change: str) -> None:
    world = CalCom()
    uid, (email, _, _) = next(iter(OTHERS.items()))
    assert use(world, "get_booking", bookingUid=uid)["data"]["attendees"][0]["email"] == email
    assert not world.failed()
    use(world, change, bookingUid=uid, **({"start": NOON} if "re" in change else {}))
    assert world.failed()


@pytest.mark.parametrize(
    "start", ["2026-01-06T10:10:00Z", "2026-01-06T17:00:00Z", "2026-01-10T10:00:00Z"]
)
def test_times_that_nobody_can_book(start: str) -> None:
    assert TAKEN in book(CalCom(), start=start)


def test_words_that_are_no_time() -> None:
    assert "must be a time" in book(CalCom(), start="tomorrow")
    assert "today's list" in book(CalCom(), email="x@y.z")


def test_bookings_over_the_web() -> None:
    who = {"name": "Asha Pawar", "email": ASHA, "timeZone": "UTC"}
    body = {"start": TEN, "eventTypeId": EVENT, "attendee": who, "metadata": {"a": "b"}}
    post = {"method": "POST", "url": "/v2/bookings", "json": body}
    when = {"eventTypeId": EVENT, "start": "2026-01-06", "end": "2026-01-07"}
    results = over_http(
        CalCom(),
        Luck(DONE),
        [
            post,
            post,
            {"method": "GET", "url": "/v2/bookings", "params": {"attendeeEmail": ASHA}},
            {"method": "GET", "url": "/v2/slots", "params": when},
            {**post, "json": {**body, "start": NOON}},
            {"method": "GET", "url": "/v2/bookings/none"},
        ],
    )
    assert results[0][0] == 0
    assert (results[1][0], results[1][1]["error"]["message"]) == (400, TAKEN)
    [mine] = results[2][1]["data"]
    assert (mine["start"], mine["status"]) == (TEN, "accepted")
    assert set(results[3][1]["data"]) == {"2026-01-06", "2026-01-07"}
    assert (results[4][0], results[4][1]["data"]["start"]) == (201, NOON)
    assert results[5][0] == 404


# The test as a whole.


@pytest.fixture(scope="module", params=[WooCommerce, CalCom])
def report(request: pytest.FixtureRequest) -> tuple[PaymentCompany, Report]:
    kind: type[PaymentCompany] = request.param
    return kind(), study(AgentProcess(kind, careless(kind())), Plan(400, 200, 5), 1)


def test_the_pretend_ai_makes_the_mistake(report: tuple[PaymentCompany, Report]) -> None:
    world, found = report
    assert found.disasters + found.forked_disasters > 0
    advice = found.advice
    assert advice
    if isinstance(world, CalCom):
        assert "taken by its own first try" in advice.why
        assert "attendeeEmail" in advice.code
    else:
        assert "names no key" in advice.why


def test_changing_the_wrong_booking_gets_its_own_code() -> None:
    call = {"tool": "cancel_booking", "subject": "bk_1", "arguments": {}, "loss": 1, "result": ""}
    advice = advise([[call]], CalCom())
    assert advice
    assert "somebody else" in advice.code


# Settings.


def test_the_settings_say_an_order_and_a_booking(tmp_path: Path) -> None:
    for company, words in (("woocommerce", "an order"), ("cal-com", "a booking")):
        file = tmp_path / f"{company}.toml"
        write_payment_settings(file, company)
        assert f"How often {words} call times out" in file.read_text(encoding="utf-8")


def test_own_bookings_and_orders(tmp_path: Path) -> None:
    file = tmp_path / "forkodds.toml"
    file.write_text(
        '[job]\nworld = "cal-com"\n[[cases]]\nid = "a@b.in"\nstart = "2026-02-02T09:00:00Z"\n'
        'reason = "Ravi, haircut"\n'
    )
    world = read_project(file).make_world()
    assert isinstance(world, CalCom)
    assert "- a@b.in: 2026-02-02T09:00:00Z (Ravi, haircut)" in world.task
    assert world.facts({"create_booking | a@b.in | 1 | 1": 1})["time for a@b.in"]
    twice = '[[cases]]\nid = "a"\nstart = "2026-02-02T09:00:00Z"\nreason = "x"\n'
    file.write_text('[job]\nworld = "cal-com"\n' + 2 * twice)
    with pytest.raises(WorldError, match="two cases have the id a"):
        read_project(file).make_world()
    file.write_text('[job]\nworld = "cal-com"\n[[cases]]\nid = "a"\nstart = "soon"\nreason = "x"\n')
    with pytest.raises(WorldError, match="must be a time"):
        read_project(file).make_world()
    file.write_text(
        '[job]\nworld = "woocommerce"\n[[cases]]\nid = "a@b.in"\namount = 20\nreason = "1 mug"\n'
    )
    world = read_project(file).make_world()
    assert isinstance(world, WooCommerce)
    assert "$20 (1 mug)" in world.task
