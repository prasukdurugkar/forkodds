"""Outages: rare, but then many calls in a row fail. The odds must still come out right."""

import json
import math
import random
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from test_guard import Shop, owed
from test_payments import KEY, Luck, look, over_http, refund

from forkodds import World, tool
from forkodds.agent import AgentProcess, Call
from forkodds.models.scripted import ScriptedModel
from forkodds.project import read_project
from forkodds.study import Plan, study
from forkodds.world import WorldError
from forkodds.worlds import PAYMENTS
from forkodds.worlds.payments import BROKEN, PaymentCompany
from forkodds.worlds.payments.robot import careless

FINE, SILENT, ERROR = range(3)
"""How a call goes in an outage."""
DONE, LATE, LOST = range(3)
STARTS, GOES_ON = 0, 1


@pytest.fixture(params=list(PAYMENTS))
def company(request: pytest.FixtureRequest) -> str:
    return str(request.param)


def in_outage(company: str, **more: Any) -> PaymentCompany:
    kind = PAYMENTS[company]
    return kind(replace(kind.usual, no_answer=0, outage=1, **more))


def test_an_outage_hits_lookups_too(company: str) -> None:
    world = in_outage(company)
    refund(world, STARTS, ERROR, DONE)
    assert (world.outcome, world.back(world.shop.cases[0].id) > 0) == ("no_answer", True)
    for how, outcome in ((SILENT, "no_answer"), (ERROR, "error")):
        lookup = {"payment_id" if company == "razorpay" else "payment_intent": ""}
        lookup = dict.fromkeys(lookup, world.shop.cases[0].id)
        said, _ = world.call(world.look, lookup, Luck(GOES_ON, how))
        assert world.outcome == outcome
        assert (said == BROKEN) == (how == ERROR)
    assert world.unsure, "a lookup that failed teaches the agent nothing"


def test_an_outage_ends(company: str) -> None:
    world = in_outage(company)
    refund(world, STARTS, ERROR, LOST)
    refund(world, 0)  # The outage is over, so this call has no more bad luck.
    assert world.outcome == ""
    assert look(world)


def test_stripe_gives_the_same_error_to_the_same_key_again() -> None:
    world = in_outage("stripe")
    assert refund(world, STARTS, ERROR, DONE, idempotency_key=KEY) == BROKEN
    assert refund(world, 0, idempotency_key=KEY) == BROKEN
    assert len(world.refunds) == 1
    assert len(look(world)) == 1


def test_razorpay_tells_the_same_key_what_became_of_it() -> None:
    world = in_outage("razorpay")
    assert refund(world, STARTS, ERROR, DONE, idempotency_key=KEY) == BROKEN
    assert json.loads(refund(world, 0, idempotency_key=KEY))["id"]
    assert len(world.refunds) == 1


@pytest.mark.parametrize("keeps_asking", [1, 6])
def test_the_guard_never_pays_twice_in_an_outage(company: str, keeps_asking: int) -> None:
    settled = 0
    for seed in range(150):
        shop = Shop(company, seed=seed)
        shop.world = in_outage(company)
        for _ in range(keeps_asking):
            shop.refund()
            shop.clock += 60
            shop.guard.check()
        assert shop.back() in (0, owed(shop))
        # After the outage, the guard finds out by itself what happened, or asks a person.
        shop.world.outage_from = None
        for _ in range(30):
            shop.clock += 3600
            shop.guard.check()
        if not (entries := shop.ledger.latest()):
            assert shop.creates == 0  # It couldn't look first, so it sent nothing.
            continue
        entry = entries[0]
        assert entry.state in ("done", "refused", "unclear")
        assert (entry.state == "done") == (shop.back() == owed(shop))
        settled += entry.state == "done"
    assert settled > 30


def test_an_error_of_the_server_has_its_own_status(company: str) -> None:
    world = in_outage(company)
    case = world.shop.cases[0]

    calls: list[dict[str, Any]] = [{"method": "POST", "url": "/v1/refunds"}]
    calls[0] |= {"data": {"payment_intent": case.id, "amount": "100"}}
    if company == "razorpay":
        calls = [{"method": "POST", "url": f"/v1/payments/{case.id}/refund"}]
        calls[0] |= {"json": {"amount": 100}}
    [(status, body)] = over_http(world, Luck(STARTS, ERROR, DONE), calls)
    assert status == 500
    assert BROKEN in body["error"].values()


@pytest.mark.parametrize(
    ("given", "read"), [('"1/1900"', 1 / 1900), ("0.01", 0.01), ("0", 0), ("1", 1)]
)
def test_the_chance_of_an_outage_can_be_set(tmp_path: Path, given: str, read: float) -> None:
    file = tmp_path / "forkodds.toml"
    file.write_text(f'[job]\nworld = "stripe"\n[payments]\noutage = {given}\n', encoding="utf-8")
    world = read_project(file).make_world()
    assert isinstance(world, PaymentCompany)
    assert world.shop.outage == read


@pytest.mark.parametrize("given", ["true", "2", '"often"', "-1"])
def test_a_wrong_chance_is_explained(tmp_path: Path, given: str) -> None:
    file = tmp_path / "forkodds.toml"
    file.write_text(f'[job]\nworld = "stripe"\n[payments]\noutage = {given}\n', encoding="utf-8")
    with pytest.raises(WorldError, match="outage"):
        read_project(file).make_world()


class Weather(World):
    """Small enough to know the answer: a disaster is 3 failures in 8 calls."""

    title, disaster, limit = "Weather", "too much fails", 3
    STORM, IN_STORM, USUAL, CALLS = 0.002, 0.5, 0.03, 8

    def __init__(self) -> None:
        self.calls = self.failures = 0
        self.storm = False

    def loss(self) -> float:
        return self.failures

    @tool
    def go(self) -> str:
        """Try once."""
        self.calls += 1
        if self.calls == 1:
            self.storm = self.fault({"storm": self.STORM}) is not None
        if self.storm:
            self.failures += self.chance(self.IN_STORM)
        else:
            self.failures += self.fault({"failure": self.USUAL}) is not None
        return "tried"

    @classmethod
    def exact(cls) -> float:
        def three_or_more(p: float) -> float:
            return 1 - math.fsum(
                math.comb(cls.CALLS, k) * p**k * (1 - p) ** (cls.CALLS - k) for k in range(3)
            )

        calm = (1 - cls.STORM) * three_or_more(cls.USUAL)
        return cls.STORM * three_or_more(cls.IN_STORM) + calm


@pytest.mark.slow
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_storm_and_single_failures_together_give_the_exact_odds(seed: int) -> None:
    def decide(done: Any, chance: random.Random) -> Call | str:
        return Call("go", {}) if len(done) < Weather.CALLS else "Done."

    process = AgentProcess(Weather, ScriptedModel("Goer", decide))
    report = study(process, Plan(runs=100, copies=300, repeats=40), seed)
    assert report.source == "forked"
    margin = report.range.high - report.range.low
    assert abs(report.odds - Weather.exact()) < margin
    assert margin < 1.5 * Weather.exact()


@pytest.mark.slow
def test_rare_outages_add_what_they_should(company: str) -> None:
    """The odds with an outage in 1 of 100 runs are the mix of the odds with and without one."""

    def measure(outage: float, no_answer: float, plan: Plan) -> tuple[float, float]:
        kind = PAYMENTS[company]
        shop = replace(kind.usual, no_answer=no_answer, outage=outage, cases=kind.usual.cases[:3])
        report = study(AgentProcess(lambda: kind(shop), careless(kind(shop))), plan, 5)
        return report.odds, (report.range.high - report.range.low) / 4

    always, error_always = measure(1, 0.003, Plan(runs=1000, repeats=0))
    never, error_never = measure(0, 0.003, Plan(runs=50, copies=100, repeats=20))
    mixed, error_mixed = measure(0.01, 0.003, Plan(runs=50, copies=100, repeats=20))
    assert always > 0.05
    expected = 0.01 * always + 0.99 * never
    error = math.hypot(0.01 * error_always, 0.99 * error_never, error_mixed)
    assert abs(mixed - expected) < 4 * error
    assert mixed > 1.3 * never
