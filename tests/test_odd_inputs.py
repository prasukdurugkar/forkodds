"""Odd input from an agent, a file or a person must never end a test, or make it say "passed"."""

import json
import math
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_cli import run
from test_payments import KEY, Luck, over_http
from test_traps import Coin, blank, live, scenario

from forkodds.estimators import Replicate
from forkodds.gateway import AiRequest, Gateway
from forkodds.live import MOST_STEPS, Connection
from forkodds.models.chat import text_in
from forkodds.project import read_project
from forkodds.statistics import Interval
from forkodds.study import _Study
from forkodds.versions import compare
from forkodds.watch import results_in, tools_in
from forkodds.world import WorldError
from forkodds.worlds import COMPANIES

ODD: dict[str, list[Any]] = {
    "string": ["", " ", "\0", "a" * 300, "9999-12-31T23:59:59Z", "0001-01-01T00:00:00Z"],
    "digits": ["-1", "NaN", "Infinity", "1e999999999", "٣"],
    "integer": [0, -1, 10**15, 10**400, 2.0],
    "number": [0, -1, 1.5, 10**400, math.inf, -math.inf, math.nan],
    "boolean": [True, False],
    "object": [{}, {"email": None}, {"email": 3}, {"a": [1]}],
    "array": [[], [1], [{}], [{"total": None}], [{"total": {"a": 1}}]],
}


@pytest.mark.parametrize("name", list(COMPANIES))
def test_no_odd_value_from_an_ai_ends_the_test(name: str) -> None:
    make = COMPANIES[name]
    first = make().shop.cases[0].id
    usual: dict[str, Any] = {
        "string": first,
        "integer": 100,
        "number": 1,
        "boolean": True,
        "object": {"email": first, "name": "x"},
        "array": [{"total": "1"}],
    }

    def kinds(schema: dict[str, Any]) -> list[str]:
        kind = schema.get("type", "string")
        found = [kind] if isinstance(kind, str) else [k for k in kind if k != "null"]
        return [*found, "digits"] if "string" in found else found

    for tool, about in make().tools().items():
        parts = about.schema["properties"]
        full = {k: v["enum"][0] if "enum" in v else usual[kinds(v)[0]] for k, v in parts.items()}
        needed = {key: full[key] for key in about.schema.get("required", ())}
        for start in (full, needed):
            for key, schema in parts.items():
                for odd in (value for kind in kinds(schema) for value in ODD[kind]):
                    world = make()
                    output, _ = world.call(tool, {**start, key: odd}, Luck())
                    assert output
                    assert world.loss() <= world.most_harm()


@pytest.mark.parametrize("amount", [-1850000, 0, 99])
def test_a_payout_below_the_minimum_is_refused(amount: int) -> None:
    world = COMPANIES["razorpay-payouts"]()
    asked = {
        "account_number": "4564563921750482",
        "fund_account_id": world.shop.cases[0].id,
        "currency": "INR",
        "mode": "IMPS",
        "purpose": "payout",
        "idempotency_key": KEY,
    }
    output, _ = world.call("create_payout", {**asked, "amount": amount}, Luck())
    assert "at least 100 paise" in output
    assert not world.refunds


def test_razorpays_web_address_refunds_everything_without_an_amount() -> None:
    world = COMPANIES["razorpay"]()
    case = world.shop.cases[0]
    call = {
        "method": "POST",
        "url": f"/v1/payments/{case.id}/refund",
        "json": {},
        "headers": {"X-Refund-Idempotency": KEY},
    }
    other = {**call, "headers": {}}
    first, again, third = over_http(world, Luck(), [call, call, other])
    assert first[0] == 200
    assert first[1]["amount"] == round(case.paid * 100)
    assert again == first
    assert (third[0], "fully refunded" in json.dumps(third[1])) == (400, True)
    assert "amount is required" in world.call("create_refund", {"payment_id": case.id}, Luck())[0]


def test_an_order_that_starts_cancelled_does_no_harm() -> None:
    world = COMPANIES["woocommerce"]()
    case = world.shop.cases[0]
    asked = world.asks(case, "")
    world.call("create_order", asked, Luck())
    world.call("create_order", {**asked, "status": "cancelled"}, Luck())
    assert world.loss() == 0
    assert (
        "can't be changed" in world.call("update_order", {"id": 7301, "line_items": []}, Luck())[0]
    )


def test_a_used_reference_is_no_answer_to_another_request() -> None:
    from forkodds.scenario import ScenarioWorld

    world = ScenarioWorld(scenario())

    def pay(amount: int) -> str:
        given = {"order_id": "A", "amount": amount, "request_id": "k"}
        return world.call("pay", given, Luck())[0]

    first = pay(100)
    assert pay(100) == first
    assert "already used for another request" in pay(9_999)
    assert world.loss() == 0


@pytest.fixture
def gateway() -> Any:
    gateway = Gateway()
    yield gateway
    gateway.close()


def test_an_agent_that_only_loops_over_its_tools_is_stopped(gateway: Gateway) -> None:
    from forkodds.randomness import RandomSource

    def poll(connection: Connection, do: Callable[..., Any]) -> None:
        do()
        while True:
            do("pay", amount=1, request_id="k").raise_for_status()

    process = live(gateway, scenario(), poll, Coin())
    state, source = process.start(RandomSource(1)), RandomSource(2)
    while not process.done(state):
        process.step(state, source)
    process.release(state)
    assert state.stopped == f"It used its tools {MOST_STEPS} times without asking its AI again."
    assert state.unfinished


def test_strange_messages_are_left_to_the_ai() -> None:
    for strange in (3, "x", {"a": 1}, [3, None, "x"], [{"role": "tool"}]):
        for body in ({"messages": strange, "tools": strange}, {"input": strange}):
            for api in ("openai", "responses", "anthropic"):
                request = AiRequest(api, body, {})
                assert not any(results_in(request).values())
                assert not tools_in(request)
    assert tools_in(AiRequest("openai", {"tools": [{"function": "x"}]}, {})) == set()
    assert text_in(["a", {"text": "b"}, {"c": 1}, 3]) == "ab"
    assert text_in(None) == ""


# The odds.


def conclude(ordinary: int, low: float) -> Any:
    report = blank(
        disasters=ordinary,
        odds=ordinary / 100,
        range=Interval(low, 0.06),
        forked_disasters=300,
    )
    test = object.__new__(_Study)
    test.report = report
    values = [0.0001, 0.00012, 0.00009, 0.0001, 0.00011]
    test._conclude([Replicate(v, 1, 10, (), (v,), (v, v, v)) for v in values])
    return report


def test_one_unlucky_run_does_not_set_the_headline() -> None:
    one, two = conclude(1, 0.00025), conclude(2, 0.0024)
    assert (one.source, two.source) == ("forked", "ordinary")
    assert one.odds == pytest.approx(0.000104)
    assert two.odds == 0.02
    for report in (one, two):
        assert report.range.low < 0.0001
        assert report.range.high == 0.06
        assert any("more often than the forks" in remark for remark in report.remarks)


def test_a_lopsided_range_is_no_proof_of_a_change() -> None:
    def saved(odds: float, low: float, high: float) -> dict[str, Any]:
        found = blank(odds=odds, range=Interval(low, high), source="forked").as_dict()
        return found | {"stress": False}

    before = saved(1 / 9300, 1 / 14000, 1 / 6000)
    unlucky = saved(1 / 100, 1 / 20000, 1 / 18)
    assert compare(before, unlucky).change == compare(unlucky, before).change == "unclear"
    worse = saved(1 / 1000, 1 / 1400, 1 / 700)
    assert (compare(before, worse).change, compare(worse, before).change) == ("worse", "better")
    stressed = worse | {"stress": True}
    assert compare(before, stressed).change == "unclear"
    assert "--stress" in compare(before, stressed).reasons[0]


# Files and commands.


def settings(folder: Path, text: str) -> Path:
    file = folder / "forkodds.toml"
    file.write_text(text, encoding="utf-8")
    return file


def test_a_limit_that_no_run_can_reach_is_refused(tmp_path: Path) -> None:
    for name, make in COMPANIES.items():
        most = make().most_harm()
        fine = settings(tmp_path, f'[job]\nworld = "{name}"\nlimit = {most:g}\n')
        assert read_project(fine).make_world().limit == most
        with pytest.raises(WorldError, match="can never be reached"):
            read_project(settings(tmp_path, f'[job]\nworld = "{name}"\nlimit = {most + 1:g}\n'))


@pytest.mark.parametrize("world", ['["razorpay"]', "{ a = 1 }", "3"])
def test_a_list_where_a_word_belongs(tmp_path: Path, world: str) -> None:
    with pytest.raises(WorldError, match=re.escape("job.world must be text")):
        read_project(settings(tmp_path, f"[job]\nworld = {world}\n"))


def test_files_in_the_ways_that_windows_saves_them(tmp_path: Path) -> None:
    text = '[job]\nworld = "razorpay"\ninstructions = "words.txt"\n'
    file, words = settings(tmp_path, text), tmp_path / "words.txt"
    for encoding in ("utf-8", "utf-8-sig", "utf-16"):
        file.write_text(text, encoding=encoding)
        words.write_text("Größe ₹", encoding=encoding)
        assert read_project(file).make_world().instructions == "Größe ₹"
    words.write_bytes("Größe".encode("latin-1"))
    with pytest.raises(WorldError, match="Save it again as UTF-8"):
        read_project(file)
    file.unlink()
    file.mkdir()
    with pytest.raises(WorldError, match="can't be read"):
        read_project(file)


@pytest.mark.parametrize(
    "wrong",
    [
        ("--runs-a-day", "0"),
        ("--runs-a-day", "-5"),
        ("--failure-runs", "0"),
        ("--compare-with", "part.json"),
        ("--report", "a\0b.html"),
        ("--report", "file.txt/x.html"),
    ],
)
def test_mistakes_are_found_before_the_test_and_not_after(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    wrong: tuple[str, str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("forkodds.cli.study", lambda *_: pytest.fail("the test was started"))
    (tmp_path / "part.json").write_text('{"odds": 0.1}', encoding="utf-8")
    (tmp_path / "file.txt").write_text("", encoding="utf-8")
    assert run(monkeypatch, "test", "refunds", "--ai", "pretend", *wrong) >= 2
    assert "Traceback" not in capsys.readouterr().err
