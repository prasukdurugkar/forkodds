import argparse
import json
import subprocess
import sys
from pathlib import Path
from random import Random

import pytest

from forkodds import cli
from forkodds.agent import AgentProcess, Call
from forkodds.files import load_world
from forkodds.models.scripted import Decide, Done, ScriptedModel
from forkodds.report import summary
from forkodds.study import Plan, Report, study
from forkodds.world import WorldError


def run(monkeypatch: pytest.MonkeyPatch, *arguments: str) -> int:
    monkeypatch.setattr("sys.argv", ["forkodds", *arguments])
    with pytest.raises(SystemExit) as ended:
        cli.main()
    assert isinstance(ended.value.code, int)
    return ended.value.code


SMALL = ("--runs", "30", "--forks", "60", "--repeats", "5")


def test_the_free_robot_gives_a_full_report(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page = tmp_path / "out" / "report.html"
    code = run(
        monkeypatch,
        *("test", "refunds", "--ai", "pretend", *SMALL),
        *("--at-most", "1 in 50", "--report", str(page)),
    )
    assert code == 0
    printed = capsys.readouterr().out
    assert "A disaster in about 1 in" in printed
    assert "Passed" in printed
    assert str(page) in printed
    assert "₹10,000" in page.read_text(encoding="utf-8")
    assert json.loads(page.with_suffix(".json").read_text(encoding="utf-8"))["verdict"] == "pass"


def test_the_exit_code_says_when_a_limit_is_not_proven(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    report = ("--report", str(tmp_path / "r.html"), "--at-most", "1/100000000")
    assert run(monkeypatch, "test", "refunds", "--ai", "pretend", *SMALL, *report) in (1, 2)


def test_a_new_file_works_before_it_is_changed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "bank_desk.py"
    assert run(monkeypatch, "new", str(file)) == 0
    world = load_world(str(file))
    assert world.__name__ == "BankDesk"
    assert "forkodds test bank_desk.py --ai bank_desk.py:pretend_ai" in file.read_text("utf-8")
    page = tmp_path / "try.json"  # Must not replace the page with the numbers.
    small = ("--runs", "40", "--forks", "40", "--repeats", "5", "--report", str(page))
    assert run(monkeypatch, "test", str(file), "--ai", f"{file}:pretend_ai", *small) == 0
    assert "disaster in" in page.with_suffix(".html").read_text(encoding="utf-8")
    assert json.loads(page.read_text(encoding="utf-8"))["disasters"] > 0
    assert run(monkeypatch, "new", str(file)) == cli.MISTAKE
    assert "already exists" in capsys.readouterr().err


def test_the_example_on_the_page_shows_what_it_says() -> None:
    world = load_world(str(Path(__file__).parent.parent / "examples" / "bookings.py"))

    def hasty(done: list[Done], luck: Random) -> Call | str:
        return Call("cancel_friday", {}) if not done else "Done."

    def hopeful(done: list[Done], luck: Random) -> Call | str:
        return hasty(done[1:], luck) if done else Call("book_saturday", {})

    def careful(done: list[Done], luck: Random) -> Call | str:
        if done and "error" in done[-1].output:
            return Call("book_saturday", {})
        return hopeful(done[-1:], luck) if len(done) < 9 else "."

    def disasters(decide: Decide) -> Report:
        process = AgentProcess(world, ScriptedModel("x", decide))
        return study(process, Plan(runs=400, repeats=0), 1)

    assert disasters(careful).disasters == 0
    assert disasters(hopeful).range.contains(0.1)
    assert disasters(hasty).disasters == 400


def test_worlds_are_found_by_name_or_file(tmp_path: Path) -> None:
    several = tmp_path / "several.py"
    several.write_text(
        "from forkodds import World\nclass A(World): pass\nclass B(World): pass\n", encoding="utf-8"
    )
    assert load_world("cloud-cleanup").title == "Cloud clean-up"
    assert load_world(f"{several}:B").__name__ == "B"
    with pytest.raises(WorldError, match=r"several\.py:A"):
        load_world(str(several))
    with pytest.raises(WorldError, match=r"several\.py:A"):
        load_world(f"{several}:C")
    with pytest.raises(WorldError, match="neither a file nor one of"):
        load_world("nowhere")


def test_an_agent_file_can_import_its_neighbours(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "neighbour_of_agent.py").write_text("WORDS = 'I refuse.'", encoding="utf-8")
    agent = tmp_path / "my_agent.py"
    agent.write_text(
        "from neighbour_of_agent import WORDS\n"
        "def answer(messages, tools):\n    return {'content': WORDS}\n",
        encoding="utf-8",
    )
    page = tmp_path / "r.html"
    small = ("--runs", "5", "--repeats", "0", "--report", str(page))
    # An agent that refuses everything can't do harm. That must not look like a good result.
    wanted = ("test", "refunds", "--ai", f"{agent}:answer", *small)
    assert run(monkeypatch, *wanted) == cli.MISTAKE
    assert "Your agent did no work" in capsys.readouterr().out
    assert "I refuse." in page.read_text(encoding="utf-8")
    for wrong in (f"{agent}:nothing", str(agent), "missing.py:answer"):
        assert run(monkeypatch, "test", "refunds", "--ai", wrong, *small) == cli.MISTAKE
    problems = capsys.readouterr().err
    assert "no function called nothing" in problems
    assert "There is no file missing.py" in problems


@pytest.mark.parametrize(
    ("arguments", "problem"),
    [
        (("cloud-cleanup", "--ai", "pretend"), "forkodds test refunds --ai pretend"),
        (("refunds", "--ai", "pretend", "--workers", "0"), "at least 1"),
        (("refunds", "--ai", "pretend", "--at-most", "abc"), "1/1000"),
        (("refunds", "--ai", "pretend", "--at-most", "2"), "between 0 and 1"),
        (("refunds", "--ai", "pretend", "--max-dollars", "1"), "Leave it out"),
        (("refunds", "--ai", "pretend", "--instructions", "x.txt"), "can't read instructions"),
        (("refunds", "--instructions", "missing.txt"), "no file missing.txt"),
        (("refunds", "--unknown"), "unrecognized"),
        ((), "forkodds init"),
        (("refunds", "--ai", "pretend", "--runs", "0"), "at least 1 run"),
        (("refunds", "--ai", "gpt-x"), "--url"),
    ],
)
def test_mistakes_are_explained(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arguments: tuple[str, ...],
    problem: str,
) -> None:
    assert run(monkeypatch, "test", *arguments) == cli.MISTAKE
    assert problem in capsys.readouterr().err


def test_odds_can_be_written_in_several_ways() -> None:
    read = cli._odds
    assert read("1/1000") == read("1 in 1,000") == read("0.001") == 0.001
    for bad in ("0", "1", "often", "1/0"):
        with pytest.raises(argparse.ArgumentTypeError):
            read(bad)


@pytest.mark.parametrize(
    ("code", "problem"),
    [
        ("class A(World:", "broken.py, line 2"),
        ("raise KeyError('x')", "could not be loaded: KeyError: 'x' (broken.py, line 2)"),
        ("class A(World):\n  @tool\n  def f(self, a) -> str:\n    'Do.'", "a needs a type hint"),
        ("class A(World):\n  @tool\n  def f(self) -> str: return ''", "needs a docstring"),
        ("class A(World):\n  @tool\n  def f(self) -> str:\n    'Do.'", "needs a loss method"),
        ("class A(World):\n  def __init__(self): self.x = self.chance(0.5)", "not in __init__"),
        ("class A(World):\n  def __init__(self): self.x = 1 / 0", "ZeroDivisionError"),
    ],
)
def test_mistakes_in_a_file_never_look_like_an_unsafe_ai(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    code: str,
    problem: str,
) -> None:
    file = tmp_path / "broken.py"
    file.write_text(f"from forkodds import World, tool\n{code}\n", encoding="utf-8")
    agent = tmp_path / "agent.py"
    agent.write_text("def answer(messages, tools): return {'content': 'x'}\n", encoding="utf-8")
    assert run(monkeypatch, "test", str(file), "--ai", f"{agent}:answer") == cli.MISTAKE
    assert problem in capsys.readouterr().err


def test_a_server_that_is_not_running_is_explained(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    address = "http://127.0.0.1:9/v1/"
    assert run(monkeypatch, "test", "refunds", "--ai", "x", "--url", address) == cli.MISTAKE
    assert f"no answer from {address}" in capsys.readouterr().err


def test_a_command_starts_without_the_slow_libraries() -> None:
    """They take seconds to load, and most commands never use them."""
    slow = "{'anthropic', 'scipy'} & {*sys.modules}"
    code = f"import sys, forkodds.cli, forkodds.team.server; print({slow})"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.stdout.strip() == "set()"


@pytest.mark.parametrize("support", ["", "[support]\n"])
def test_a_stress_test_shows_mistakes_in_a_few_runs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, support: str
) -> None:
    file, page = tmp_path / "forkodds.toml", tmp_path / "r.html"
    file.write_text(f'[job]\nworld = "stripe"\n{support}', encoding="utf-8")
    few = ("--ai", "pretend", "--runs", "20", "--repeats", "0", "--report", str(page))
    seen = []
    for more in ((), ("--stress",)):
        run(monkeypatch, "test", str(file), *few, *more)
        seen.append(Report.from_dict(json.loads(page.with_suffix(".json").read_text("utf-8"))))
    plain, stressed = seen
    assert stressed.odds > plain.odds
    assert any("stress test" in remark for remark in stressed.remarks)
    assert not any("stress test" in remark for remark in plain.remarks)
    assert stressed.world == plain.world
    assert "under stress" in summary(stressed)
    assert "a day" not in summary(stressed)


def test_only_ready_made_jobs_have_a_stress_test(monkeypatch: pytest.MonkeyPatch) -> None:
    assert run(monkeypatch, "test", "refunds", "--ai", "pretend", "--stress") == cli.MISTAKE


def test_the_older_bank_works_with_the_pretend_ai(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    page = tmp_path / "r.html"
    small = ("--runs", "40", "--repeats", "0", "--report", str(page))
    assert run(monkeypatch, "test", "refunds-no-reference", "--ai", "pretend", *small) == 0
    saved = json.loads(page.with_suffix(".json").read_text(encoding="utf-8"))
    # Without references, sending again after no answer pays twice. So harm is common here.
    assert saved["undone"] < 4
    assert saved["disasters"] + saved["some_loss"] > 10


def test_the_page_shows_the_comparison(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    before, after = tmp_path / "before.html", tmp_path / "after.html"
    small = ("--ai", "pretend", "--runs", "40", "--repeats", "0")
    run(monkeypatch, "test", "refunds", *small, "--report", str(before))
    assert 'class="compared' not in before.read_text(encoding="utf-8")
    old = ("--compare-with", str(before.with_suffix(".json")))
    code = run(monkeypatch, "test", "refunds-no-reference", *small, *old, "--report", str(after))
    assert code == 1
    page = after.read_text(encoding="utf-8")
    assert "Worse than before" in page
    assert "Runs that did any harm" in page
    assert "The test itself also changed" in page


def test_it_says_its_version(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(monkeypatch, "--version") == 0
    assert capsys.readouterr().out.startswith("forkodds ")
