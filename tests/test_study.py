import json
import math
from pathlib import Path
from typing import Any

import pytest
from fake_ai import DOLLARS_PER_REPLY, careless, claude

from forkodds import World, tool
from forkodds.agent import AgentProcess, BudgetReached, Call, ModelFailed, Stopped
from forkodds.desk.robot import RobotShift, Rules
from forkodds.desk.scenarios import STANDARD
from forkodds.estimators import Estimate
from forkodds.models.scripted import ScriptedModel, refund_robot
from forkodds.report import headline, render, summary, verdict
from forkodds.statistics import Interval, proportion_interval
from forkodds.study import Plan, Progress, Report, study
from forkodds.world import WorldError
from forkodds.worlds.refunds import RefundDesk

SAME_REFERENCE = Rules("retry", "same", 0.05)


def robot_study(rules: Rules, plan: Plan, seed: int = 1) -> Report:
    return study(AgentProcess(RefundDesk, refund_robot(rules)), plan, seed)


@pytest.mark.slow
@pytest.mark.parametrize(
    "rules",
    [SAME_REFERENCE, Rules("check", "new", 0.05), Rules("wait", "same", 0.2)],
)
def test_the_whole_test_gives_the_exact_answer(rules: Rules) -> None:
    exact = RobotShift(STANDARD, rules).exact()
    report = robot_study(rules, Plan(runs=100, copies=150, repeats=40))
    assert report.source == "forked"
    # Four standard errors. The reported 95% range is about two on each side.
    margin = 2 * (report.range.high - report.range.low) / 2
    assert abs(report.odds - exact) < margin + 1e-12
    assert margin < 1.5 * exact, "the test must be precise enough to mean something"


def test_common_disasters_are_counted_and_not_forked() -> None:
    report = robot_study(Rules("retry", "new", 0.2), Plan(runs=300, copies=10, repeats=5))
    assert report.disasters >= 10
    assert report.source == "ordinary"
    assert report.forked_runs == 0
    assert report.odds == report.disasters / 300
    assert report.range.contains(report.odds)


def test_forking_can_be_turned_off() -> None:
    report = robot_study(SAME_REFERENCE, Plan(runs=50, repeats=0))
    assert (report.runs, report.forked_runs, report.source) == (50, 0, "ordinary")


def test_a_safe_agent_gets_an_upper_limit_and_not_a_promise() -> None:
    report = robot_study(Rules("human", "same", 0), Plan(runs=50, copies=10, repeats=5))
    assert report.odds == 0
    assert report.range.low == 0
    assert 0.05 < report.range.high < 0.08
    assert "rarer than 1 in" in headline(report)
    assert "doesn't prove" in summary(report)


def test_the_verdict_is_only_sure_when_the_whole_range_agrees() -> None:
    def judged(at_most: float) -> str | None:
        return robot_study(SAME_REFERENCE, Plan(50, 80, 10, at_most)).verdict

    assert judged(1 / 100) == "pass"
    assert judged(1 / 10_000_000) in ("fail", "unsure")
    report = robot_study(Rules("retry", "new", 0.2), Plan(300, 10, 5, 1 / 1000))
    assert report.verdict == "fail"
    assert "Failed" in str(verdict(report))
    assert robot_study(SAME_REFERENCE, Plan(10, 10, 5)).verdict is None


def test_the_same_seed_gives_the_same_report() -> None:
    plan = Plan(runs=40, copies=20, repeats=5)
    first, second = (robot_study(SAME_REFERENCE, plan, seed=7) for _ in range(2))
    assert (first.odds, first.range, first.stories) == (second.odds, second.range, second.stories)
    assert robot_study(SAME_REFERENCE, plan, seed=8).stories != first.stories


def test_every_disaster_story_is_a_complete_run() -> None:
    report = robot_study(SAME_REFERENCE, Plan(runs=20, copies=100, repeats=6))
    disasters = [story for story in report.stories if story.kind == "disaster"]
    assert disasters
    for story in disasters:
        assert story.events[0]["tool"] == "look_up_order"
        assert story.events[-1]["loss"] >= RefundDesk.limit
        assert [e["turn"] for e in story.events] == list(range(1, len(story.events) + 1))
        assert any("already paid" in note for note in story.events[-1]["notes"])


def test_the_report_page_says_what_happened_and_escapes_everything() -> None:
    class Evil(World):
        title = "<script>alert(1)</script>"
        disaster = "x < y"
        instructions = "<b>do it</b>"

        def __init__(self) -> None:
            self.count = 0

        @tool
        def act(self, thing: str) -> str:
            """Act."""
            self.count += self.chance(0.5)
            self.note("<i>note</i>")
            return "<img src=x>"

        def loss(self) -> float:
            return self.count

    model = ScriptedModel(
        "<ai>", lambda done, chance: "<u>bye</u>" if done else Call("act", {"thing": "<a>"})
    )
    report = study(AgentProcess(Evil, model), Plan(runs=30, copies=10, repeats=5), 1)
    page = render(report)
    for tag in ("<script", "<b>do", "<i>note", "<img", "<ai>", "<u>", "<a>", "x < y"):
        assert tag not in page
    assert "&lt;img src=x&gt;" in page
    assert page.count('<i class="disaster"></i>') == report.disasters


def test_the_spending_limit_shrinks_the_forks_and_is_kept() -> None:
    limit = 3000 * DOLLARS_PER_REPLY
    with claude(careless) as model:
        process = AgentProcess(RefundDesk, model, max_cost=limit)
        report = study(process, Plan(runs=12, copies=200, repeats=5), 3, workers=8)
    # Requests already on their way when the limit is reached still count.
    assert report.spent == pytest.approx(process.spent)
    assert report.spent <= limit + 8 * DOLLARS_PER_REPLY
    assert any("spending limit" in remark for remark in report.remarks)


def test_ordinary_runs_leave_half_the_budget_for_forks() -> None:
    with claude(careless) as model:
        process = AgentProcess(RefundDesk, model, max_cost=400 * DOLLARS_PER_REPLY)
        report = study(process, Plan(runs=100, copies=10, repeats=5), 3, workers=2)
    assert 5 < report.runs < 15
    assert any(f"{report.runs} of 100" in remark for remark in report.remarks)


def test_a_wrong_key_stops_at_once_but_one_bad_run_is_left_out() -> None:
    error = {"type": "error", "error": {"type": "authentication_error", "message": "no"}}
    calls = 0

    def reject(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        nonlocal calls
        calls += 1
        return 401, error

    with claude(reject) as model, pytest.raises(Exception, match="no"):
        study(AgentProcess(RefundDesk, model), Plan(), 1)
    assert calls == 1

    def flaky(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        nonlocal calls
        calls += 1
        return (status, error) if calls == 60 else careless(body)

    calls, status = 0, 500  # Asking again helps, so no run is lost.
    with claude(flaky) as model:
        assert not study(AgentProcess(RefundDesk, model), Plan(10, 10, 5), 1, workers=1).broken

    calls, status = 0, 400
    with claude(flaky) as model:
        report = study(AgentProcess(RefundDesk, model), Plan(10, 10, 5), 1, workers=1)
    assert report.broken == 1
    assert report.runs == 9
    assert any("1 of 10 ordinary runs were cut short by an error" in r for r in report.remarks)


def test_a_listener_can_stop_the_test() -> None:
    seen: list[Progress] = []

    def listen(progress: Progress) -> None:
        seen.append(progress)
        if len(seen) >= 5:
            raise Stopped

    process = AgentProcess(RefundDesk, refund_robot(SAME_REFERENCE))
    with pytest.raises(Stopped):
        study(process, Plan(), 1, listen=listen)
    assert len(seen) < 20


def test_other_problems_are_counted_and_saved(tmp_path: Path) -> None:
    lazy = ScriptedModel("lazy", lambda done, chance: "I'm done.")
    report = study(AgentProcess(RefundDesk, lazy), Plan(5, 10, 5), 1)
    assert report.other_problems == 5
    assert report.problems["The AI stopped working."] == 5
    assert report.problems["Mixer grinder: the customer is still owed ₹3,200."] == 5
    report.save(tmp_path / "report.json")
    saved = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert saved["problems"] == report.problems
    assert "5 in 5" in render(report)


def test_the_saved_file_can_be_read_by_other_programs(tmp_path: Path) -> None:
    report = robot_study(SAME_REFERENCE, Plan(20, 20, 5, 1 / 100))
    report.save(tmp_path / "deep" / "report.json")
    saved = json.loads((tmp_path / "deep" / "report.json").read_text(encoding="utf-8"))
    assert saved["odds"] == report.odds
    assert saved["verdict"] == report.verdict
    assert math.isclose(saved["reached"][-1], report.odds)


@pytest.mark.parametrize("bad", [(0, 1, 5), (1, 0, 5), (1, 1, 4), (1, 1, 5, 0.0), (1, 1, 5, 1.0)])
def test_impossible_plans_are_refused(bad: tuple[Any, ...]) -> None:
    with pytest.raises(ValueError, match=r"at least|between"):
        Plan(*bad)


class Shelf(World):
    """Falls 30% of the time, in one sudden step."""

    disaster = "the shelf falls"

    def __init__(self) -> None:
        self.fallen = 0

    @tool
    def lean(self) -> str:
        """Lean on it."""
        self.fallen += self.chance(0.3)
        return "ok"

    def loss(self) -> float:
        return self.fallen


LEAN_ONCE = ScriptedModel("x", lambda done, chance: "Done." if done else Call("lean", {}))


class Unlucky:
    """A model that fails exactly in the runs that would have ended in the disaster."""

    def __init__(self, inner: ScriptedModel) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def ask(self, system: str, messages: Any, tools: Any, seed: int) -> Any:
        if seed % 10 < 3:
            raise OSError("no connection")
        return self._inner.ask(system, messages, tools, seed)


class Calm(Shelf):
    @tool
    def lean(self) -> str:
        """Lean on it."""
        return "ok"


def test_runs_lost_to_errors_can_never_turn_into_a_pass() -> None:
    for seed in range(10):  # The first run must work, or the setup itself is wrong.
        try:
            report = study(AgentProcess(Calm, Unlucky(LEAN_ONCE)), Plan(100, 10, 0, 1 / 20), seed)
        except ModelFailed:
            continue
        break
    assert report.disasters == 0
    assert report.broken > 20
    assert report.range.high > report.broken / 100
    assert report.verdict == "unsure"
    assert "OSError: no connection" in render(report)


def test_a_crash_in_the_world_stops_the_test_and_names_the_place() -> None:
    class Crashing(Shelf):
        @tool
        def lean(self) -> str:
            """Lean on it."""
            if self.chance(0.3):
                raise KeyError("oops")
            return "ok"

    with pytest.raises(WorldError, match=r"lean crashed: KeyError: 'oops' \(test_study.py, line"):
        study(AgentProcess(Crashing, LEAN_ONCE), Plan(100, 10, 5, 1 / 20), 1)


def test_the_range_covers_both_answers_when_ordinary_runs_and_forks_disagree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    low = Interval(1 / 9000, 1 / 1000)
    monkeypatch.setattr("forkodds.study.summarise", lambda results: Estimate(1 / 3000, low, ()))
    rules = Rules("check", "new", 0.05)
    report = robot_study(rules, Plan(400, 10, 5, 1 / 300))
    assert 4 <= report.disasters < 10
    assert report.source == "ordinary"
    assert report.range == Interval(low.low, proportion_interval(report.disasters, 400).high)
    assert report.verdict == "unsure"
    assert any("the forks missed" in remark for remark in report.remarks)


@pytest.mark.parametrize(("odds", "warned"), [(1 / 90_000, False), (1 / 2_000_000, True)])
def test_odds_beyond_what_was_checked_come_with_a_warning(
    monkeypatch: pytest.MonkeyPatch, odds: float, warned: bool
) -> None:
    estimate = Estimate(odds, Interval(odds / 5, odds * 5), ())
    monkeypatch.setattr("forkodds.study.summarise", lambda results: estimate)
    report = robot_study(Rules("check", "new", 0.05), Plan(20, 10, 5), seed=3)
    assert report.source == "forked"
    assert any("rough size" in remark for remark in report.remarks) is warned


def test_running_out_of_money_while_forking_falls_back_to_ordinary_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("forkodds.study.SAFE_SHARE", 50)  # Plan far too many forks.
    with claude(careless) as model:
        process = AgentProcess(RefundDesk, model, max_cost=900 * DOLLARS_PER_REPLY)
        report = study(process, Plan(20, 100, 5, 1 / 3), 3, workers=8)
    assert report.source == "ordinary"
    assert any("reached while forking" in r for r in report.remarks)


@pytest.mark.parametrize("moment", ["ordinary", "looking", "forking"])
def test_an_interruption_ends_the_test_quickly(moment: str) -> None:
    calls = 0
    inner = refund_robot(SAME_REFERENCE)

    class Counted:
        def __getattr__(self, name: str) -> Any:
            return getattr(inner, name)

        def ask(self, *arguments: Any) -> Any:
            nonlocal calls
            calls += 1
            return inner.ask(*arguments)

    at = None

    def listen(progress: Progress) -> None:
        nonlocal at
        if progress.step == moment and at is None:
            at = calls
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        study(AgentProcess(RefundDesk, Counted()), Plan(100, 100, 10), 1, 4, listen)
    assert at is not None
    assert calls - at < 20


def test_an_ai_that_simply_finishes_talking_is_not_a_problem() -> None:
    report = study(AgentProcess(Calm, LEAN_ONCE), Plan(5, 10, 0), 1)
    assert report.other_problems == 0
    assert report.problems == {}


def test_a_limit_too_low_for_one_run_is_an_error() -> None:
    with claude(careless) as model:
        process = AgentProcess(RefundDesk, model, max_cost=DOLLARS_PER_REPLY)
        with pytest.raises(BudgetReached):
            study(process, Plan(5, 10, 0), 1)
