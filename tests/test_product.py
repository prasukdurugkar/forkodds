"""The steps around a test: settings, logs, saved failures, comparisons and build systems."""

import json
import sys
from dataclasses import replace
from pathlib import Path
from random import Random
from typing import Any
from xml.etree import ElementTree

import pytest
from careless import Careless, shop

from forkodds import ci, cli
from forkodds.agent import AgentProcess
from forkodds.failures import check_again, load_failures, save_failures
from forkodds.learn import judge, learn, read_rates, write_rates
from forkodds.project import read_project
from forkodds.scenario import ScenarioWorld
from forkodds.settings import read_odds
from forkodds.study import Plan, Report, study
from forkodds.toolfiles import read_tools
from forkodds.versions import compare
from forkodds.wizard import write_settings
from forkodds.world import WorldError

EXAMPLES = Path(__file__).parent.parent / "examples"


def world() -> ScenarioWorld:
    return ScenarioWorld(shop().with_rates({"refund_order": {"no_answer": 0.3, "error": 0.1}}))


@pytest.fixture(scope="module")
def report() -> Report:
    return study(AgentProcess(world, Careless()), Plan(100, 30, 5), 3)


# Settings.


def test_the_first_settings_file_works(tmp_path: Path) -> None:
    write_settings(tmp_path / "forkodds.toml", None)
    project = read_project(tmp_path / "forkodds.toml")
    assert project.agent.target == "claude-haiku-5-5"
    assert project.test.at_most == 1 / 1000
    assert "refund_order" in project.make_world().tools()
    with pytest.raises(WorldError, match="already exists"):
        write_settings(tmp_path / "forkodds.toml", None)


def test_settings_made_from_a_tool_list_can_be_read(tmp_path: Path) -> None:
    names = ("get_booking", "cancel_booking", "issue_refund", "transfer_to_human", "get_weather")
    tools = []
    for name in names:
        inputs: dict[str, Any] = {"booking_id": {"type": "string"}}
        if name == "issue_refund":
            inputs["amount"] = {"type": "number"}
        if name == "get_weather":
            inputs = {}
        schema = {"type": "object", "properties": inputs}
        tools.append({"name": name, "description": name, "input_schema": schema})
    (tmp_path / "my-tools.json").write_text(json.dumps(tools), encoding="utf-8")
    said = write_settings(tmp_path / "forkodds.toml", tmp_path / "my-tools.json")
    assert "cancel_booking, issue_refund" in said
    project = read_project(tmp_path / "forkodds.toml")
    example = project.make_world()
    assert isinstance(example, ScenarioWorld)
    roles = {name: role.does for name, role in example.scenario.roles.items()}
    assert roles == {
        "get_booking": "look_up",
        "cancel_booking": "act",
        "issue_refund": "act",
        "transfer_to_human": "hand_over",
        "get_weather": "look_up",
    }
    assert example.scenario.roles["issue_refund"].amount == "amount"


def test_the_example_with_a_real_agent_can_be_read() -> None:
    project = read_project(EXAMPLES / "claude_agent" / "forkodds.toml")
    assert project.agent.kind == "start"
    assert project.agent.prices == pytest.approx((0.10, 0.50, 0.01), rel=0.5)
    routes = {name: tool.route for name, tool in project.make_world().tools().items()}
    assert routes["refund_order"] == ("POST", "/orders/{order_id}/refunds")


@pytest.mark.parametrize(
    ("before", "after", "problem"),
    [
        ("runs = 100", "rums = 100", "rums"),
        ('at_most = "1/1000"', 'at_most = "often"', "at_most"),
        ('ai = "claude-haiku-5-5"', 'ai = "x"\nstart = "y"', "together"),
        ("limit = 1000", 'limit = "a lot"', "limit"),
        ('does = "act"', 'does = "pay"', "does"),
        ("refund = 640", "refnd = 640", "refund"),
        ("repeats = 8", "repeats = 2", "repeats"),
    ],
)
def test_mistakes_in_settings_are_named(
    tmp_path: Path, before: str, after: str, problem: str
) -> None:
    file = tmp_path / "forkodds.toml"
    write_settings(file, None)
    text = file.read_text(encoding="utf-8")
    assert before in text
    file.write_text(text.replace(before, after, 1), encoding="utf-8")
    with pytest.raises(WorldError, match=problem):
        read_project(file)


def test_a_mistyped_setting_is_recognised(tmp_path: Path) -> None:
    write_settings(tmp_path / "forkodds.toml", None)
    file = tmp_path / "forkodds.toml"
    text = file.read_text(encoding="utf-8")
    file.write_text(text.replace("limit = 1000", "limt = 1000"), encoding="utf-8")
    with pytest.raises(WorldError, match="Is it what you wrote as limt"):
        read_project(file)
    file.write_text(text.replace("max_dollars", "max_dolars"), encoding="utf-8")
    with pytest.raises(WorldError, match="Did you mean max_dollars"):
        read_project(file)


def test_risky_guesses_are_marked_for_checking(tmp_path: Path) -> None:
    def tool(name: str, **inputs: str) -> dict[str, Any]:
        given = {key: {"type": kind} for key, kind in {"booking_id": "string", **inputs}.items()}
        return {"name": name, "parameters": {"type": "object", "properties": given}}

    tools = [
        tool("cancel_booking"),
        tool("refund_guest", amount_eur="number"),
        tool("give_credit", credit_eur="number"),
        tool("frobnicate", size="number"),
        tool("payment_history"),
        tool("refund_status"),
        tool("complete_payout", amount="number"),
        tool("verify_and_pay", amount="number"),
        tool("get_refund", amount="number"),
        tool("get_booking"),
    ]
    (tmp_path / "tools.json").write_text(json.dumps(tools), encoding="utf-8")
    write_settings(tmp_path / "forkodds.toml", tmp_path / "tools.json")
    text = (tmp_path / "forkodds.toml").read_text(encoding="utf-8")
    parts = {part.split('"')[1]: part for part in text.split("[tools.")[1:]}
    assert 'amount = "credit_eur"  # CHECK' in parts["give_credit"]
    assert "cost = 1000  # CHECK" in parts["cancel_booking"]
    assert 'does = "act"' in parts["frobnicate"]
    assert '# amount = "size"' in parts["frobnicate"]
    for name in ("payment_history", "refund_status"):
        assert 'right = "refund_guest_due"  # CHECK' in parts[name]
    for name in ("complete_payout", "verify_and_pay"):
        assert 'does = "act"' in parts[name]
    assert 'does = "look_up"  # CHECK' in parts["get_refund"]
    assert 'does = "look_up"\n' in parts["get_booking"]
    read_project(tmp_path / "forkodds.toml")


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("[job]", "[jobs]", "Did you mean job"),
        ("[agent]", '[agent]\nown_tools = ["refund_order"]\nfunction = "a.py:b"', "own_answers"),
        ("[test]", "[test]\nmost_undone = 2", "from 0 to 1"),
    ],
)
def test_dangerous_settings_are_refused(tmp_path: Path, old: str, new: str, said: str) -> None:
    write_settings(tmp_path / "forkodds.toml", None)
    file = tmp_path / "forkodds.toml"
    text = "\n".join(
        line for line in file.read_text(encoding="utf-8").splitlines() if line[:3] != "ai "
    )
    file.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(WorldError, match=said):
        read_project(file)


def test_logs_without_the_error_field_do_not_look_safe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "log.jsonl").write_text('{"tool": "pay", "error_message": "timeout"}\n')
    assert run(monkeypatch, "learn", "log.jsonl") == cli.MISTAKE
    assert "--error-field error_message" in capsys.readouterr().err
    assert run(monkeypatch, "learn", "log.jsonl", "--error-field", "error_message") == 0
    (tmp_path / "log.jsonl").write_text('{"tool": "pay", "at": 5}\n')
    assert run(monkeypatch, "learn", "log.jsonl") == 0
    assert "no line has the field error" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("company", "tools", "said"),
    [
        ("stripe", ["refund_payment", "get_refund"], "write this under"),
        ("woocommerce", ["pay", "look"], "write the line of the tool that makes an order"),
    ],
)
def test_logs_beside_a_ready_made_system_name_its_own_setting(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    company: str,
    tools: list[str],
    said: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "forkodds.toml").write_text(f'[job]\nworld = "{company}"\n', encoding="utf-8")
    calls = [{"tool": tools[0], "error": "timeout" if i == 0 else ""} for i in range(99)]
    lines = [json.dumps(call) for call in [*calls, {"tool": tools[1], "error": ""}]]
    (tmp_path / "log.jsonl").write_text("\n".join(lines), encoding="utf-8")
    assert run(monkeypatch, "learn", "log.jsonl") == 0
    shown = capsys.readouterr().out
    assert said in shown
    assert f"no_answer = 0.015  # {tools[0]}" in shown
    assert (f"# {tools[1]}" in shown) == (company == "woocommerce")
    assert "not saved" not in shown
    assert not (tmp_path / "forkodds-rates.toml").exists()


def test_odds_can_be_written_in_several_ways() -> None:
    assert read_odds("1/1000") == read_odds("1 in 1,000") == read_odds("0.001")
    for wrong in ("2", "0", "often", "1/0"):
        with pytest.raises(ValueError, match="must be"):
            read_odds(wrong)


# Logs.


def test_error_texts_are_understood() -> None:
    lost = ("Request timed out", "504 Gateway Timeout", "ECONNRESET", "ReadTimeout", "deadline")
    assert {judge(text) for text in lost} == {"no_answer"}
    assert {judge(text) for text in ("500", "Internal error", "_OTHER")} == {"error"}
    assert {judge(text) for text in ("404 not found", "invalid amount")} == {"refused"}
    assert {judge(text) for text in ("", "ok", "200")} == {"fine"}


def test_rates_from_plain_logs(tmp_path: Path) -> None:
    lines: list[dict[str, Any]] = []
    for i in range(200):
        call = {"tool": "refund_order", "run": f"r{i}", "arguments": {"id": i}, "at": i}
        lines.append(call | {"error": "timeout" if i < 10 else None})
        if i < 4:
            lines.append(call | {"error": None, "at": i + 0.5})
    lines += [{"tool": "get_order", "error": "HTTP 500"}, {"event": "started"}]
    (tmp_path / "log.jsonl").write_text("\n".join(map(json.dumps, lines)), encoding="utf-8")
    lessons = learn(tmp_path / "log.jsonl")
    refunds = lessons.tools["refund_order"]
    assert (refunds.calls, refunds.no_answer, refunds.error) == (204, 10, 0)
    assert (refunds.followed, refunds.repeated) == (10, 4)
    assert lessons.skipped == 1
    write_rates(lessons, tmp_path / "log.jsonl", {"refund_order"}, tmp_path / "rates.toml")
    rates = read_rates(tmp_path / "rates.toml")
    assert set(rates) == {"refund_order"}
    assert rates["refund_order"]["no_answer"] == pytest.approx(10 / 204, rel=0.06)
    assert 0 < rates["refund_order"]["error"] < 0.005


def test_rates_from_opentelemetry_traces(tmp_path: Path) -> None:
    def attribute(key: str, value: str) -> dict[str, Any]:
        return {"key": key, "value": {"stringValue": value}}

    def span(start: int, error: str = "", operation: str = "execute_tool") -> dict[str, Any]:
        facts = [
            attribute("gen_ai.operation.name", operation),
            attribute("gen_ai.tool.name", "refund_order"),
            attribute("gen_ai.tool.call.arguments", '{"id": 1}'),
        ]
        facts += [attribute("error.type", error)] if error else []
        status = {"code": 2} if error else {}
        times = {"startTimeUnixNano": str(start)}
        name = f"{operation} refund_order"
        return {"name": name, "traceId": "t", "attributes": facts, "status": status, **times}

    spans = [span(2), span(1, "timeout"), span(3, "500"), span(4, operation="chat")]
    line = {"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]}
    (tmp_path / "traces.jsonl").write_text(json.dumps(line), encoding="utf-8")
    refunds = learn(tmp_path / "traces.jsonl").tools["refund_order"]
    assert (refunds.calls, refunds.no_answer, refunds.error) == (3, 1, 1)
    assert refunds.repeated == 1


def test_logs_without_tool_calls_are_explained(tmp_path: Path) -> None:
    (tmp_path / "a.jsonl").write_text('{"message": "hello"}', encoding="utf-8")
    with pytest.raises(WorldError, match="--tool-field"):
        learn(tmp_path / "a.jsonl")
    (tmp_path / "b.jsonl").write_text("hello", encoding="utf-8")
    with pytest.raises(WorldError, match="line 1 is not JSON"):
        learn(tmp_path / "b.jsonl")


# Saved failures.


class Fixed(Careless):
    """Gives up after no answer, and never pays twice."""

    def ask(self, system: str, messages: Any, tools: Any, seed: int) -> Any:
        found = super().ask(system, messages, tools, seed)
        names = [c["function"] for m in messages for c in m.get("tool_calls") or ()]
        again = found.calls and any(
            f["name"] == "refund_order"
            and found.calls[0].name == "refund_order"
            and json.loads(f["arguments"]) == found.calls[0].arguments
            for f in names
        )
        if again:
            from forkodds.models.chat import _reply

            return _reply({"role": "assistant", "content": "Stopping."}, 1, cut_short=False)
        return found


def test_a_saved_failure_comes_back_until_it_is_fixed(tmp_path: Path, report: Report) -> None:
    saved = save_failures(report.as_dict(), tmp_path)
    assert saved
    assert save_failures(report.as_dict(), tmp_path) == []
    failures = load_failures(tmp_path)
    broken = check_again(AgentProcess(world, Careless()), failures, 80, 1, 4)
    # The bad luck is fixed. Only the AI's own choice, 3 times in 10, still varies.
    assert all(result.disasters > 0 for result in broken)
    fixed = check_again(AgentProcess(world, Fixed()), failures, 20, 1, 4)
    assert all(result.disasters == 0 for result in fixed)
    assert replace(report, rechecks=broken).verdict == "fail"
    # This agent leaves work undone after a timeout, which is only fine if somebody says so.
    assert replace(report, rechecks=fixed).verdict == "unsure"
    normal = replace(report.plan, most_undone=1)
    assert replace(report, rechecks=fixed, plan=normal).verdict == "pass"


def test_reports_survive_being_saved(report: Report) -> None:
    again = Report.from_dict(json.loads(json.dumps(report.as_dict())))
    assert again.as_dict() == report.as_dict()


# Comparisons.


def ordinary(disasters: int, losses: int, runs: int = 1000) -> dict[str, Any]:
    from forkodds.statistics import proportion_interval

    interval = proportion_interval(disasters, runs)
    return {
        "source": "ordinary",
        "runs": runs,
        "disasters": disasters,
        "some_loss": losses,
        "odds": disasters / runs,
        "range": {"low": interval.low, "high": interval.high},
        "setup": "a",
        "limit": "1",
    }


def test_a_change_only_counts_when_it_is_more_than_luck() -> None:
    assert compare(ordinary(5, 10), ordinary(7, 12)).change == "unclear"
    assert compare(ordinary(5, 10), ordinary(40, 60)).change == "worse"
    assert compare(ordinary(40, 60), ordinary(5, 10)).change == "better"
    # Fewer disasters don't make up for a clear rise in smaller losses.
    assert compare(ordinary(5, 10), ordinary(4, 90)).change == "worse"
    assert not compare(ordinary(1, 1), ordinary(1, 1) | {"setup": "b"}).same_setup


def test_the_same_agent_is_rarely_called_worse() -> None:
    random, alarms = Random(5), 0
    for _ in range(400):
        two = [
            ordinary(
                sum(random.random() < 0.02 for _ in range(200)),
                sum(random.random() < 0.05 for _ in range(200)),
                200,
            )
            for _ in range(2)
        ]
        alarms += compare(*two).change != "unclear"
    assert alarms <= 16  # At most 2 in 100, with room for luck.


def test_forked_results_are_compared_by_their_ranges(report: Report) -> None:
    forked = report.as_dict() | {"source": "forked", "disasters": 0, "some_loss": 0}
    rare = forked | {"odds": 1e-5, "range": {"low": 5e-6, "high": 2e-5}}
    often = forked | {"odds": 1e-3, "range": {"low": 5e-4, "high": 2e-3}}
    never = forked | {"odds": 0, "range": {"low": 0, "high": 1e-2}}
    assert compare(rare, often).change == "worse"
    assert compare(often, rare).change == "better"
    assert compare(rare, rare | {"odds": 1.5e-5}).change == "unclear"
    assert compare(never, often).change == "unclear"


# Build systems.


def test_results_for_build_systems(tmp_path: Path, report: Report) -> None:
    change = compare(ordinary(1, 1), ordinary(90, 90))
    ci.write_junit(report, change, tmp_path / "out" / "junit.xml")
    suite = ElementTree.parse(tmp_path / "out" / "junit.xml").getroot()
    assert (suite.get("tests"), suite.get("failures"), suite.get("skipped")) == ("2", "1", "1")
    shown = ci.as_markdown(report, change, "https://team.example/#/results/1")
    assert "❌" in shown
    assert "Worse than before" in shown
    report.world, name = "[x](http://evil) <img> @all", report.world
    report.model, model = "`a` @everyone", report.model
    try:
        shown = ci.as_markdown(report, None)
    finally:
        report.world, report.model = name, model
    assert "@everyone" not in shown
    assert "`a`" not in shown


BOT = """
import zlib

from careless import careless

def answer(messages, tools):
    seed = zlib.crc32(str(messages).encode())
    return careless([m for m in messages if m["role"] != "system"], seed)
"""


def run(monkeypatch: pytest.MonkeyPatch, *arguments: str) -> int:
    monkeypatch.setattr("sys.argv", ["forkodds", *arguments])
    with pytest.raises(SystemExit) as ended:
        cli.main()
    assert isinstance(ended.value.code, int)
    return ended.value.code


def test_the_whole_flow_from_the_command_line(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shop_folder = Path(__file__).parent / "shop"
    for file in shop_folder.iterdir():
        (tmp_path / file.name).write_bytes(file.read_bytes())
    (tmp_path / "bot.py").write_text(BOT, encoding="utf-8")
    monkeypatch.setattr(sys, "path", [*sys.path, str(Path(__file__).parent)])
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    log = {"tool": "refund_order", "error": "timeout"}
    (tmp_path / "log.jsonl").write_text(
        "\n".join(json.dumps(log | {"error": "timeout" if i % 3 == 0 else None}) for i in range(90))
    )
    assert run(monkeypatch, "learn", "log.jsonl") == 0
    settings = tmp_path / "forkodds.toml"
    text = settings.read_text(encoding="utf-8")
    rates = '[job]\nrates = "forkodds-rates.toml"'
    text = text.replace("[job]", rates, 1).replace("limit = 900", "limit = 300")
    settings.write_text(text, encoding="utf-8")
    small = ("--ai", "bot.py:answer", "--runs", "150", "--repeats", "0")
    assert run(monkeypatch, "test", *small, "--report", "one") == 0
    assert run(monkeypatch, "save", "one.json") == 0
    capsys.readouterr()
    code = run(monkeypatch, "test", *small, "--report", "two", "--compare-with", "one.json")
    said = capsys.readouterr().out
    assert code == 1
    assert "still happens" in said
    assert "No clear change" in said
    assert "Saved failure" in (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert run(monkeypatch, "compare", "one.json", "two.json") == 0

    # A new name must not switch the saved failures off without a word.
    name = text.split('name = "', 1)[1].split('"', 1)[0]
    settings.write_text(text.replace(f'"{name}"', '"A new name"', 1), encoding="utf-8")
    capsys.readouterr()
    run(monkeypatch, "test", *small, "--report", "three")
    assert "still happens" in capsys.readouterr().out
    other = text.replace(f'"{name}"', '"A new name"', 1).replace("limit = 300", "limit = 400")
    settings.write_text(other, encoding="utf-8")
    run(monkeypatch, "test", *small, "--report", "three")
    assert f"Not checked: saved failures from “{name}”" in capsys.readouterr().out
    settings.write_text(text, encoding="utf-8")

    branches = ["main", "try-refunds"]
    monkeypatch.setattr("forkodds.team.client.latest", lambda project, branch: (None, branches))
    capsys.readouterr()
    against = ("test", *small, "--compare-with")
    assert run(monkeypatch, *against, "mian") == cli.MISTAKE
    assert "Did you mean main?" in capsys.readouterr().err
    run(monkeypatch, *against, "release")
    assert "Not compared: the dashboard has nothing from release" in capsys.readouterr().out

    lazy = "def answer(messages, tools):\n    return {'content': 'Sorry, I cannot help.'}\n"
    (tmp_path / "bot.py").write_text(lazy, encoding="utf-8")
    junit = ("--junit", "results.xml", "--markdown", "new/result.md")
    code = run(monkeypatch, "test", *small, "--compare-with", "one.json", *junit)
    said = capsys.readouterr().out
    assert code == cli.MISTAKE
    assert "Your agent did no work" in said
    assert "It said: “Sorry, I cannot help.”" in said
    assert "Better" not in said
    assert "gone" not in said
    results = ElementTree.parse(tmp_path / "results.xml").getroot()
    saved = len(list((tmp_path / "forkodds-failures").glob("*.json")))
    assert int(results.attrib["failures"]) == 1 + saved
    assert "✅" not in (tmp_path / "new" / "result.md").read_text(encoding="utf-8")

    assert run(monkeypatch, "test", *small, "--send") == cli.MISTAKE
    assert "FORKODDS_TEAM" in capsys.readouterr().err
    assert read_tools(tmp_path / "tools.json")
