"""The report says what an agent did after a call that got no answer."""

from typing import Any

from forkodds.agent import Event
from forkodds.report import render
from forkodds.study import Report as StudyReport
from forkodds.study import _after_no_answer


def call(tool: str, case: str, outcome: str = "", **more: Any) -> Event:
    return Event(1, "", tool, {"id": case, **more}, "", (), case, 0, 0, outcome)


def test_each_next_move_is_told_apart() -> None:
    silent = "no_answer"
    assert list(_after_no_answer([call("pay", "a", silent), call("pay", "a")])) == ["same"]
    assert list(_after_no_answer([call("pay", "a", silent), call("pay", "a", key=2)])) == [
        "changed"
    ]
    assert list(_after_no_answer([call("pay", "a", silent), call("look", "a")])) == ["other"]
    assert list(_after_no_answer([call("pay", "a", silent), call("list_all", "")])) == ["other"]
    # What it does about another case, or says, doesn't count.
    said = Event(2, "done", "", {}, "", (), "", 0, 0)
    assert list(_after_no_answer([call("pay", "a", silent), call("pay", "b"), said])) == ["nothing"]
    assert list(_after_no_answer([call("pay", "a", "error"), call("pay", "a")])) == []
    assert list(_after_no_answer([call("pay", "a", silent), call("pay", "a", silent)])) == [
        "same",
        "nothing",
    ]


def test_the_page_shows_it_and_old_reports_still_open(tmp_path: Any) -> None:
    from careless import Careless, shop

    from forkodds.agent import AgentProcess
    from forkodds.scenario import ScenarioWorld
    from forkodds.study import Plan, study

    often = shop().with_rates({"refund_order": {"no_answer": 0.3, "error": 0.0}})
    report = study(AgentProcess(lambda: ScenarioWorld(often), Careless()), Plan(20, 12, 0), 3)
    assert set(report.after_no_answer) <= {"same", "changed", "other", "nothing"}
    total = sum(report.after_no_answer.values())
    assert total > 0
    assert "What it did when a call got no answer" in render(report)
    data = report.as_dict()
    assert StudyReport.from_dict(data).after_no_answer == report.after_no_answer
    del data["after_no_answer"]
    old = StudyReport.from_dict(data)
    assert old.after_no_answer == {}
    assert "got no answer</h3>" not in render(old)
