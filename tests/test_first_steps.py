"""What a newcomer meets first: each of these once gave a wrong or useless answer."""

import os
from pathlib import Path

import pytest
from fake_ai import chat, server
from test_cli import run

from forkodds import server as app
from forkodds.gateway import AiRequest
from forkodds.live import HttpUpstream, _last_words
from forkodds.models import CLAUDE_KEY, CannotConnect, connect
from forkodds.models.prices import Prices
from forkodds.myagent import look
from forkodds.project import SETTINGS, open_agent, read_project
from forkodds.report import headline, summary
from forkodds.server import AgentTest, explain
from forkodds.study import Plan, study
from forkodds.words import several
from forkodds.world import WorldError
from forkodds.worlds.payments.robot import careless
from forkodds.worlds.payments.stripe import Stripe

SHOP = '[job]\nworld = "stripe"\n[agent]\n'
NODE = """node:internal/modules/package_json_reader:301
  throw new ERR_MODULE_NOT_FOUND(packageName, fileURLToPath(base), null);
        ^

Error [ERR_MODULE_NOT_FOUND]: Cannot find package '@ai-sdk/anthropic' imported from C:\\a\\agent.mjs
    at Object.getPackageJSONURL (node:internal/modules/package_json_reader:301:9) {
  code: 'ERR_MODULE_NOT_FOUND'
}

Node.js v22.23.0"""


def settings(folder: Path, text: str) -> Path:
    file = folder / SETTINGS
    file.write_text(text, encoding="utf-8")
    return file


def test_init_names_the_file_it_made(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert run(monkeypatch, "init", "--for", "stripe", "--file", "shop.toml") == 0
    assert "forkodds test shop.toml --ai pretend" in capsys.readouterr().out
    assert run(monkeypatch, "init", "--for", "stripe") == 0
    assert "forkodds test --ai pretend" in capsys.readouterr().out


def test_a_second_example_says_that_nothing_changed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert run(monkeypatch, "init", "--example", "razorpay") == 0
    assert "Created " in capsys.readouterr().out
    assert run(monkeypatch, "init", "--example", "razorpay") == 0
    said = capsys.readouterr().out
    assert "already there. Nothing was changed." in said
    assert "Created " not in said


@pytest.mark.parametrize(
    ("arguments", "said"),
    [
        (("test", "--rnus", "5"), "Did you mean --runs?"),
        (("scan", "--jsn"), "Did you mean --json?"),
        (("test", "--forks", "5"), "at least 10"),
    ],
)
def test_a_wrong_option_is_explained(
    arguments: tuple[str, ...],
    said: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(monkeypatch, *arguments) == 3
    assert said in capsys.readouterr().err


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ('[job]\nworld = "strpe"', 'Did you mean "stripe"?'),
        ('[job]\nworld = "bank"', "or a file: my_world.py"),
        (
            '[job]\nworld = "stripe"\n[[cases]]\nid = "pi_1"\npaid = 5\nrefund = 0\nreason = "x"',
            "refund is 0, but every case here has something to do",
        ),
        (SHOP + 'ai = "claude-haiku-5-5"\nprices = "claude-haiku-5-5"', "Give its url too"),
    ],
)
def test_wrong_settings_are_explained(text: str, said: str, tmp_path: Path) -> None:
    with pytest.raises(WorldError) as problem:
        read_project(settings(tmp_path, text))
    assert said in str(problem.value)


def test_an_ai_at_another_address_can_have_prices(tmp_path: Path) -> None:
    usage = {"prompt_tokens": 1_000_000, "completion_tokens": 1_000_000, "total_tokens": 2_000_000}

    def answer(body: object) -> tuple[int, dict[str, object]]:
        status, data = chat("Done.")
        return status, data | {"usage": usage}

    with server(answer) as url:
        agent = f'ai = "some-model"\nurl = "{url}"\nprices = {{ read = 2, write = 3 }}\n'
        project = read_project(settings(tmp_path, f"{SHOP}{agent}[test]\nmax_dollars = 9\n"))
        with open_agent(project) as process:
            assert process.model.unit == "$"
            assert process.max_cost == 9
            assert process.model.ask("", [], [], 1).cost == pytest.approx(5)


def test_a_total_alone_is_counted_at_the_higher_price() -> None:
    assert Prices(2, 3).of({"total_tokens": 1_000_000}) == pytest.approx(3)


def test_a_missing_key_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(CLAUDE_KEY, raising=False)
    monkeypatch.delenv("FORKODDS_SERVER_KEY", raising=False)
    with server(lambda body: (401, {"error": "who are you?"})) as url:
        upstream = HttpUpstream(anthropic_url=url.removesuffix("/v1/"))
        asked = AiRequest("anthropic", {"messages": []}, {})
        with pytest.raises(ConnectionError, match=f"needs a key .*{CLAUDE_KEY}"):
            upstream.send(asked, 1)
        monkeypatch.setenv(CLAUDE_KEY, "made-up")
        with pytest.raises(ConnectionError, match=f"didn't accept the key .*{CLAUDE_KEY}") as wrong:
            upstream.send(asked, 1)
        assert "made-up" not in str(wrong.value)
        assert explain(wrong.value).startswith("The AI gave no answer: the AI didn't accept")
        with (
            connect("some-model", url) as model,
            pytest.raises(ConnectionError, match=r"needs a key .*FORKODDS_SERVER_KEY"),
        ):
            model.ask("", [], [], 1)


def test_the_first_message_about_a_key_says_how(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(CLAUDE_KEY, raising=False)
    with pytest.raises(CannotConnect) as problem, connect("claude-haiku-5-5"):
        pass
    assert "QUICKSTART.md" in str(problem.value)
    assert "--ai pretend" in str(problem.value)


def test_a_crash_of_nodejs_is_told_by_its_error() -> None:
    assert _last_words(NODE.splitlines()).startswith("Error [ERR_MODULE_NOT_FOUND]: Cannot find")
    assert _last_words(["Traceback", "KeyError: 'x'"]) == "KeyError: 'x'"
    assert _last_words(["something else", "Node.js v22.23.0"]) == "Node.js v22.23.0"


def test_the_page_doesnt_take_a_model_for_a_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    settings(tmp_path, SHOP + 'ai = "claude-haiku-5-5"')
    monkeypatch.delenv(CLAUDE_KEY, raising=False)
    found = look(tmp_path)
    assert found.start == ""
    assert not found.ready
    assert found.problems[0].title == "Your AI key is missing"
    monkeypatch.setitem(os.environ, CLAUDE_KEY, "made-up")
    assert look(tmp_path).ready


def test_one_run_is_not_called_runs() -> None:
    from forkodds.agent import AgentProcess

    report = study(AgentProcess(Stripe, careless(Stripe())), Plan(1, 10, 0), 1)
    assert report.odds == 0
    assert "too few" in headline(report)
    assert "in 1 ordinary run. That is too few" in summary(report)
    assert several(1, "call") == "1 call was"
    assert several(2000, "call") == "2,000 calls were"


def test_a_test_on_the_page_without_a_key_says_what_is_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    settings(tmp_path, SHOP + 'ai = "claude-haiku-5-5"')
    asked = AgentTest(str(tmp_path), "", "", "quick", False)
    tester = app.Tester(careless(Stripe()), 1, 1, tmp_path, {})
    monkeypatch.setenv(CLAUDE_KEY, "made-up")
    found = tester.look(str(tmp_path), "", "")
    monkeypatch.delenv(CLAUDE_KEY)
    [said] = tester.test_agent(asked)
    assert "still missing" in said["problem"]
    # The key was there when the page looked, and is gone when the test begins.
    monkeypatch.setattr(tester, "look", lambda *_: found)
    [said] = tester.test_agent(asked)
    assert CLAUDE_KEY in said["problem"]
