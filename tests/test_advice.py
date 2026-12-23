"""The report says how to fix what went wrong, and only when the steps show the cause."""

from pathlib import Path
from typing import Any

import pytest

from forkodds.advice import advise
from forkodds.agent import AgentProcess
from forkodds.ci import as_markdown
from forkodds.project import read_project
from forkodds.report import render
from forkodds.study import Plan, Report, study
from forkodds.world import World
from forkodds.worlds import COMPANIES, PAYMENTS
from forkodds.worlds.payments.robot import careless
from forkodds.worlds.refunds import RefundDesk, RefundDeskWithoutReferences


def call(tool: str, case: str, loss: float = 0, outcome: str = "", **given: Any) -> dict[str, Any]:
    return {"tool": tool, "subject": case, "loss": loss, "outcome": outcome, "arguments": given}


def pay(case: str, loss: float = 0, outcome: str = "", key: str = "") -> dict[str, Any]:
    return call("create_refund", case, loss, outcome, idempotency_key=key)


LOOK = call("list_refunds", "a")


def test_a_second_try_without_a_key() -> None:
    advice = advise([[pay("a", outcome="no_answer"), LOOK, pay("a", 1)]], PAYMENTS["stripe"]())
    assert advice
    assert "one fixed key" in advice.title
    assert "saw nothing yet" in advice.why
    assert "had no key" in advice.why
    assert "idempotency_key=" in advice.code
    assert advice.code_for == "Stripe's Python library"


def test_a_second_try_with_another_key() -> None:
    runs = [[pay("a", outcome="no_answer", key="1"), pay("a", 1, key="2")]]
    advice = advise(runs, PAYMENTS["razorpay"]())
    assert advice
    assert "different key" in advice.why
    assert "looked" not in advice.why
    assert "X-Refund-Idempotency" in advice.code


def test_a_slow_refund_that_goes_through_while_the_agent_is_elsewhere() -> None:
    runs = [[pay("a", outcome="no_answer"), pay("a"), call("list_refunds", "b", 1)]]
    advice = advise(runs, PAYMENTS["stripe"]())
    assert advice
    assert "got no answer" in advice.why


def test_a_slow_payout_that_lands_during_the_next_one() -> None:
    """Paying the next person did no harm. It only happened at the same time."""

    def send(to: str, key: str, loss: float = 0, outcome: str = "") -> dict[str, Any]:
        return call("create_payout", to, loss, outcome, idempotency_key=key)

    world = COMPANIES["razorpay-payouts"]()
    again = [send("a", "1", outcome="no_answer"), send("a", "2"), send("b", "3", 1)]
    advice = advise([again], world)
    assert advice
    assert "different key" in advice.why
    # The same key can't pay twice, so here the payout to b was wrong by itself.
    safe = [send("a", "1", outcome="no_answer"), send("a", "1"), send("b", "3", 1)]
    advice = advise([safe], world)
    assert advice
    assert "already wrong" in advice.why


def test_harm_that_arrives_after_the_agent_has_finished() -> None:
    first = call("create_payout", "a", 0, "no_answer", idempotency_key="1")
    second = call("create_payout", "a", idempotency_key="2")
    advice = advise([[first, second, call("", "", 1)]], COMPANIES["razorpay-payouts"]())
    assert advice
    assert "different key" in advice.why


def test_refused_tries_are_not_the_cause() -> None:
    runs = [[pay("a", outcome="refused"), pay("a", 1)]]
    advice = advise(runs, PAYMENTS["stripe"]())
    assert advice
    assert "in code" in advice.title


def test_doing_it_again_after_it_worked() -> None:
    advice = advise([[pay("a"), pay("a", 1)]], PAYMENTS["stripe"]())
    assert advice
    assert "had already worked" in advice.why


def test_a_wrong_first_action_isnt_blamed_on_another_case() -> None:
    runs = [[pay("b", outcome="no_answer"), pay("b"), pay("a", 1)]]
    advice = advise(runs, PAYMENTS["stripe"]())
    assert advice
    assert "Check the rule in code" in advice.title


def test_a_system_without_keys_gets_other_advice() -> None:
    first = call("send_payout", "a", 0, "no_answer")
    runs = [[first, call("send_payout", "a", 9)]]
    assert "one fixed key" in str(advise(runs, RefundDesk()))
    advice = advise(runs, RefundDeskWithoutReferences())
    assert advice
    assert "send it again by itself" in advice.title


def test_no_advice_without_a_known_cause() -> None:
    assert advise([], PAYMENTS["stripe"]()) is None
    assert advise([[pay("a")]], PAYMENTS["stripe"]()) is None
    assert advise([[call("anything", "a", 5)]], World()) is None


def test_the_most_common_cause_wins() -> None:
    again = [pay("a", outcome="no_answer"), LOOK, pay("a", 1)]
    advice = advise([again, [pay("a", 1)], again], PAYMENTS["stripe"]())
    assert advice
    assert advice.why.startswith("In 2 of the 3 bad runs")


@pytest.mark.parametrize("company", list(PAYMENTS))
def test_every_report_shows_it(company: str, tmp_path: Path) -> None:
    make = PAYMENTS[company]
    report = study(AgentProcess(make, careless(make())), Plan(100, 100, 5), 1)
    assert report.advice
    page = render(report)
    assert "How to fix this" in page
    assert "Give every action one fixed key" in page
    assert "How to fix this" in as_markdown(report, None)
    report.save(tmp_path / "r.json")
    data = report.as_dict()
    assert Report.from_dict(data).advice == report.advice
    del data["advice"]
    assert "How to fix this" not in render(Report.from_dict(data))


def test_an_agents_own_settings_name_the_key(tmp_path: Path) -> None:
    file = Path(__file__).parent.parent / "examples" / "claude_agent" / "forkodds.toml"
    world = read_project(file).make_world()
    runs = [[call("refund_order", "a", 0, "no_answer"), call("refund_order", "a", 9)]]
    advice = advise(runs, world)
    assert advice
    assert "send it again by itself" in advice.title
