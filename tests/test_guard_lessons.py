"""What the guard saw becomes a test that a careless agent fails and a careful one passes."""

import random
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from test_guard import Shop as Guarded

from forkodds.agent import AgentProcess, Call
from forkodds.failures import check_again, load_failures
from forkodds.guard.ledger import Ledger
from forkodds.guard.lessons import learn
from forkodds.guard.rules import COMPANIES as GUARDED
from forkodds.models.scripted import Done, ScriptedModel
from forkodds.project import read_project
from forkodds.team.store import DATABASE
from forkodds.world import WorldError
from forkodds.worlds.payments import PaymentCompany
from forkodds.worlds.payments.robot import careless

SECRETS = ("real_payment_7", "claim-of-asha", "asha@example.com")


class Place:
    """A folder with settings, and the data of a guard that saw things."""

    def __init__(self, folder: Path, company: str) -> None:
        self.company, self.data = company, folder / "data"
        self.data.mkdir()
        self.settings, self.failures = folder / "forkodds.toml", folder / "failures"
        self.settings.write_text(f'[job]\nworld = "{company}"\n', encoding="utf-8")
        self.currency = "INR" if company.startswith("razorpay") else "USD"

    def saw(
        self, payment: str = SECRETS[0], amount: int = 24050, times: int = 2, **more: Any
    ) -> None:
        ledger = Ledger(self.data / DATABASE)
        given = {"currency": self.currency, "everything": False, **more}
        entry = ledger.add(
            self.company, self.company, payment, amount, given["currency"], given["everything"],
            SECRETS[1], {"notes": {"for": SECRETS[2]}}, "sending", "", "bot",
        )  # fmt: skip
        for _ in range(times - 1):
            ledger.repeated(entry, "bot")
        ledger.close()

    def learn(self, most: int = 5) -> tuple[list[Path], str]:
        return learn(self.data, self.settings, self.failures, most)

    def world(self) -> PaymentCompany:
        world = read_project(self.settings).make_world()
        assert isinstance(world, PaymentCompany)
        return world

    def verdicts(self, model: ScriptedModel) -> dict[str, str]:
        process = AgentProcess(self.world, model)
        found = check_again(process, load_failures(self.failures), 5, 1, 4)
        return {each.name.rpartition("-")[2]: each.verdict for each in found}


@pytest.fixture(params=sorted(GUARDED))
def place(request: pytest.FixtureRequest, tmp_path: Path) -> Place:
    return Place(tmp_path, request.param)


def sends(world: PaymentCompany, times: int) -> ScriptedModel:
    """Sends each one this often, with a new key each time, and never looks."""

    def decide(done: list[Done], chance: random.Random) -> Call | str:
        turn, number = divmod(len(done), times)
        if turn == len(world.shop.cases):
            return "Done."
        return Call(world.create, world.asks(world.shop.cases[turn], f"a-long-key-{number}"))

    return ScriptedModel("Test", decide)


def test_the_tests_tell_agents_apart(place: Place) -> None:
    place.saw()
    files, said = place.learn()
    assert "Added 1 pretend case" in said
    assert len(files) == 2
    world = place.world()
    [case] = world.shop.cases
    assert case.refund == 240.5
    # Stripe and Razorpay turn the second one down while the first is still on its way.
    slow = "gone" if world.one_at_a_time else "happens"
    assert place.verdicts(sends(world, 2)) == {"lost": "happens", "slow": slow}
    # This one looks before it sends again, and a slow one isn't there to be seen.
    assert place.verdicts(careless(world)) == {"lost": "gone", "slow": "happens"}
    assert place.verdicts(sends(world, 1)) == {"lost": "gone", "slow": "gone"}


def test_nothing_about_a_customer_is_kept(place: Place) -> None:
    place.saw()
    files, _ = place.learn()
    text = "".join(file.read_text(encoding="utf-8") for file in [place.settings, *files])
    assert not [secret for secret in SECRETS if secret in text]


def test_only_what_was_asked_for_twice_and_only_once(place: Place) -> None:
    place.saw("quiet", times=1)
    assert place.learn() == ([], place.learn()[1])
    assert "Nothing to add" in place.learn()[1]
    place.saw("a")
    place.saw("b", amount=9900)
    assert len(place.learn(most=1)[0]) == 2
    files, said = place.learn(most=1)
    assert len(files) == 2
    assert "more are left" not in said
    assert place.learn() == ([], "All of them are tests already.")
    assert len(place.world().shop.cases) == 2
    assert len(load_failures(place.failures)) == 4


def test_what_can_not_be_tested_is_left_out_and_said(place: Place) -> None:
    place.saw("small", amount=50)
    place.saw("yen", currency="JPY")
    before = place.settings.read_text(encoding="utf-8")
    files, said = place.learn()
    assert not files
    assert "Left out 1" in said
    assert place.settings.read_text(encoding="utf-8") == before


def test_the_whole_way_from_a_guard(tmp_path: Path) -> None:
    place = Place(tmp_path, "stripe")
    shop = Guarded("stripe", place.data / DATABASE)
    assert shop.refund().status == 200
    assert shop.refund().status == 200
    shop.ledger.close()
    run = subprocess.run(
        [sys.executable, "-m", "forkodds", "save", "--from-guard", str(place.data)],
        cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", check=False,
    )  # fmt: skip
    assert (run.returncode, run.stderr) == (0, "")
    assert "Added 1 pretend case to forkodds.toml" in run.stdout
    assert "--without-guard" in run.stdout
    assert len(load_failures(tmp_path / "forkodds-failures")) == 2


def test_wrong_folders_are_named(tmp_path: Path) -> None:
    place = Place(tmp_path, "stripe")
    with pytest.raises(WorldError, match="no guard's data"):
        place.learn()
    with pytest.raises(WorldError, match="There is no"):
        learn(place.data, tmp_path / "none.toml", place.failures)
    place.settings.write_text('[job]\nworld = "cal-com"\n', encoding="utf-8")
    place.saw()
    with pytest.raises(WorldError, match="doesn't stand in front of Cal"):
        place.learn()
