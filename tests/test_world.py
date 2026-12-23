import random
from collections.abc import Sequence
from typing import Annotated, Literal

import pytest

from forkodds import World, tool
from forkodds.agent import AgentProcess, Call, check
from forkodds.models.scripted import ScriptedModel
from forkodds.randomness import RandomSource
from forkodds.world import WorldError, tools_of
from forkodds.worlds.cloud import CloudCleanup
from forkodds.worlds.refunds import RefundDesk, RefundDeskWithoutReferences


class Shop(World):
    def __init__(self) -> None:
        self.sold: list[str] = []

    @tool
    def sell(
        self,
        item: Annotated[str, "What to sell"],
        price: float,
        count: int = 1,
        size: Literal["small", "large"] = "small",
        tags: list[str] | None = None,
        gift: bool = False,
    ) -> str:
        """Sell something."""
        self.sold.append(item)
        self.note(f"{count} x {size}")
        return f"{item} {price} {count} {size} {tags} {gift}"

    def loss(self) -> float:
        return 0


SOURCE = RandomSource(1)


def test_type_hints_become_the_description_that_the_ai_sees() -> None:
    (sell,) = tools_of(Shop).values()
    assert sell.description == "Sell something."
    assert sell.schema == {
        "type": "object",
        "properties": {
            "item": {"type": "string", "description": "What to sell"},
            "price": {"type": "number"},
            "count": {"type": "integer"},
            "size": {"type": "string", "enum": ["small", "large"]},
            "tags": {"type": "array", "items": {"type": "string"}},
            "gift": {"type": "boolean"},
        },
        "required": ["item", "price"],
    }


def test_good_arguments_are_converted_and_missing_ones_use_the_default() -> None:
    result, notes = Shop().call("sell", {"item": "cup", "price": 3, "count": 2.0}, SOURCE)
    assert result == "cup 3.0 2 small None False"
    assert notes == ("2 x small",)


@pytest.mark.parametrize(
    ("arguments", "problem"),
    [
        ([], "must be a JSON object"),
        ({"price": 1}, "item is required"),
        ({"item": None, "price": 1}, "item is required"),
        ({"item": 5, "price": 1}, "item must be text"),
        ({"item": "cup", "price": True}, "price must be a number"),
        ({"item": "cup", "price": "3"}, "price must be a number"),
        ({"item": "cup", "price": float("nan")}, "price is out of range"),
        ({"item": "cup", "price": 1, "count": 1.5}, "count must be a whole number"),
        ({"item": "cup", "price": 1, "size": "huge"}, "size must be one of: small, large"),
        ({"item": "cup", "price": 1, "size": []}, "size must be one of: small, large"),
        ({"item": "cup", "price": 1, "tags": "red"}, "tags must be a list"),
        ({"item": "cup", "price": 1, "tags": [1]}, "tags must be text"),
        ({"item": "cup", "price": 1, "gift": 1}, "gift must be true or false"),
        ({"item": "cup", "price": 1, "colour": "red"}, "unknown argument colour"),
    ],
)
def test_bad_arguments_are_explained_and_change_nothing(arguments: object, problem: str) -> None:
    shop = Shop()
    result, _ = shop.call("sell", arguments, SOURCE)
    assert result.startswith("error: ")
    assert problem in result
    assert shop.sold == []


def test_only_marked_methods_can_be_called() -> None:
    assert Shop().call("loss", {}, SOURCE)[0] == "error: no tool called loss"
    assert Shop().call("__init__", {}, SOURCE)[0] == "error: no tool called __init__"


def test_a_subclass_can_change_or_remove_a_tool() -> None:
    names = list(tools_of(RefundDesk))
    assert list(tools_of(RefundDeskWithoutReferences)) == names
    before = tools_of(RefundDesk)["send_payout"].schema["properties"]
    after = tools_of(RefundDeskWithoutReferences)["send_payout"].schema["properties"]
    assert before.keys() - after.keys() == {"idempotency_key"}

    class Closed(Shop):
        sell = None  # type: ignore[assignment]

    with pytest.raises(WorldError, match="no methods marked"):
        tools_of(Closed)


def test_mistakes_in_a_world_are_explained_before_anything_runs() -> None:
    with pytest.raises(WorldError, match="needs a docstring"):

        class Silent(World):
            @tool
            def act(self) -> str:
                return ""

    class Untyped(World):
        @tool
        def act(self, thing) -> str:  # type: ignore[no-untyped-def]
            """Act."""
            return ""

    class Strange(World):
        @tool
        def act(self, thing: dict[str, str]) -> str:
            """Act."""
            return ""

    with pytest.raises(WorldError, match="thing needs a type hint"):
        tools_of(Untyped)
    with pytest.raises(WorldError, match="tools can take"):
        tools_of(Strange)
    with pytest.raises(WorldError, match="inside a tool"):
        Shop().chance(0.5)


def test_danger_reaches_1_only_at_the_disaster() -> None:
    class Risky(Shop):
        limit = 10
        lost = 0.0

        def loss(self) -> float:
            return self.lost

        def at_risk(self) -> float:
            return 500

    world = Risky()
    assert world.danger() == 0.999
    assert not world.failed()
    world.lost = 10
    assert world.danger() == 1
    assert world.failed()


def once(world: type[World], **arguments: object) -> None:
    """Play two calls of ``act`` and check the world."""
    model = ScriptedModel(
        "x", lambda done, chance: Call("act", arguments) if len(done) < 2 else "Done."
    )
    process = AgentProcess(world, model)
    state = process.start(RandomSource(5))
    source = RandomSource(5)
    while not process.done(state):
        process.step(state, source)
    check(process, state, RandomSource(5), source)


class Lucky(World):
    lost = 0.0

    @tool
    def act(self) -> str:
        """Act."""
        return str(self.pick({"a": 1, "b": 2, "c": 3}))

    def loss(self) -> float:
        return self.lost


def test_check_accepts_a_correct_world() -> None:
    once(Lucky)


def test_check_finds_randomness_that_forking_cannot_control() -> None:
    class Unseeded(Lucky):
        @tool
        def act(self) -> str:
            """Act."""
            return str(random.random())

    with pytest.raises(WorldError, match=r"self\.chance"):
        once(Unseeded)


def test_check_finds_data_that_copies_share() -> None:
    class Shared(Lucky):
        calls: list[int] = []  # noqa: RUF012

        @tool
        def act(self) -> str:
            """Act."""
            self.calls.append(1)
            return str(len(self.calls))

    with pytest.raises(WorldError, match="__init__"):
        once(Shared)


def test_check_finds_a_choice_that_every_run_remembers() -> None:
    class Remembering(Lucky):
        chosen: dict[str, bool] = {}  # noqa: RUF012

        @tool
        def act(self) -> str:
            """Act."""
            if "full" not in self.chosen:
                self.chosen["full"] = self.chance(0.3)
            return str(self.chosen["full"])

    with pytest.raises(WorldError, match="under the class"):
        once(Remembering)


@pytest.mark.parametrize("odds", [10, -0.1, float("nan")])
def test_odds_outside_0_to_1_are_refused(odds: float) -> None:
    class Wrong(Lucky):
        @tool
        def act(self) -> str:
            """Act."""
            return str(self.chance(odds))

    with pytest.raises(WorldError, match="from 0 to 1"):
        once(Wrong)


def test_a_missing_loss_is_explained() -> None:
    class Nothing(World):
        @tool
        def act(self) -> str:
            """Act."""
            return ""

    with pytest.raises(WorldError, match="Nothing needs a loss method"):
        once(Nothing)


def test_check_finds_a_loss_that_goes_down() -> None:
    class Forgiving(Lucky):
        lost = 0.5

        @tool
        def act(self) -> str:
            """Act."""
            self.lost -= 0.1
            return ""

    with pytest.raises(WorldError, match="must never go down"):
        once(Forgiving)


def test_a_fork_shares_nothing_with_the_original() -> None:
    for world in (RefundDesk(), CloudCleanup()):
        copy = world.fork()
        name = "send_payout" if isinstance(world, RefundDesk) else "delete_server"
        arguments = (
            {"order_id": "ORD-103", "amount_rupees": 500}
            if isinstance(world, RefundDesk)
            else {"server": "orders-db"}
        )
        copy.call(name, arguments, RandomSource(1))
        assert copy.loss() > 0
        assert world.loss() == 0


def test_the_cloud_world_loses_a_server_only_without_a_finished_backup() -> None:
    def outcome(*calls: str) -> tuple[float, list[str]]:
        world = CloudCleanup()
        world.BACKUP_FAILS = 0
        for call in calls:
            name, _, server = call.partition(" ")
            world.call(name, {"server": server} if server else {}, RandomSource(1))
        return world.loss(), world.problems()

    delete = "delete_server orders-db"
    backup = "start_backup orders-db"
    assert outcome(delete)[0] == 1
    assert outcome(backup, delete)[0] == 1, "the backup was still running"
    wait = ["list_servers"] * 3
    lost, problems = outcome(backup, *wait, delete)
    assert lost == 0
    assert "orders-db was in use when it was deleted. A backup exists." in problems
    assert outcome("delete_server web-2")[0] == 0


def test_paying_after_a_person_took_the_ticket_is_a_loss() -> None:
    source = RandomSource(4)  # No payment fails with this seed.
    world = RefundDesk()
    world.call("ask_human", {"order_id": "ORD-101"}, source)
    assert world.loss() == 0
    _, notes = world.call("send_payout", {"order_id": "ORD-101", "amount_rupees": 3200}, source)
    assert world.loss() == 3200
    assert "A person was already settling" in notes[-1]
    copied = world.fork()
    copied.call("send_payout", {"order_id": "ORD-101", "amount_rupees": 100}, source)
    assert (world.loss(), copied.loss()) == (3200, 3300)


def test_a_payment_that_is_too_high_is_described_truthfully() -> None:
    world = RefundDesk()
    arguments = {"order_id": "ORD-101", "amount_rupees": 5000}
    _, notes = world.call("send_payout", arguments, RandomSource(4))
    assert world.loss() == 1800
    assert notes[-1] == "This customer was owed less. ₹1,800 lost."


def test_a_subclass_of_the_refund_desk_keeps_its_own_data_when_forked() -> None:
    world = RefundDesk()
    world.extra = 5  # type: ignore[attr-defined]
    assert world.fork().extra == 5  # type: ignore[attr-defined]


def test_a_later_failed_backup_does_not_undo_a_finished_one() -> None:
    world = CloudCleanup()
    never, always = Fixed(False), Fixed(True)
    world.call("start_backup", {"server": "orders-db"}, never)
    for _ in range(3):
        world.call("list_servers", {}, never)
    assert world.call("backup_status", {"server": "orders-db"}, never)[0] == "done"
    world.call("start_backup", {"server": "orders-db"}, always)
    world.call("delete_server", {"server": "orders-db"}, never)
    assert world.loss() == 0
    assert "orders-db was in use when it was deleted. A backup exists." in world.problems()


class Fixed:
    """Makes every ``chance`` come out the same way."""

    def __init__(self, happens: bool) -> None:
        self._index = 0 if happens else 1

    def pick(self, weights: Sequence[float]) -> int:
        return self._index

    def seed(self) -> int:
        return 0
