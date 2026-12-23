"""Testing the user's own agent from the page: what is found in its code, and who may start it."""

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest

from forkodds import server
from forkodds.agent import BudgetReached
from forkodds.desk.robot import Rules
from forkodds.models.scripted import refund_robot
from forkodds.myagent import READY_AGENTS, look, make_example, save_settings
from forkodds.project import read_project
from forkodds.server import AgentTest, build, explain
from forkodds.world import WorldError
from forkodds.worlds import PAYMENTS

STRIPE = """\
import os, sys
import anthropic, stripe
stripe.api_key = os.environ["STRIPE_SECRET"]
stripe.api_base = os.environ.get("STRIPE_API_BASE", stripe.api_base)
task = sys.stdin.read()
"""


@pytest.fixture(autouse=True)
def every_library_is_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("forkodds.myagent._not_installed", lambda code, start: [])


def agent(folder: Path, code: str = STRIPE, name: str = "bot.py") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(code, encoding="utf-8")
    return folder


def titles(folder: Path, **more: Any) -> list[str]:
    return [problem.title for problem in look(folder, **more).problems]


def test_a_good_agent_is_ready_and_gets_made_up_keys(tmp_path: Path) -> None:
    found = look(agent(tmp_path))
    assert found.ready
    assert (found.start, found.company) == ("python bot.py", "stripe")
    assert found.environment == {
        "STRIPE_API_BASE": "{api_url}",
        "STRIPE_SECRET": "sk_test_{api_token}",
    }
    project = read_project(save_settings(found))
    assert isinstance(project.make_world(), PAYMENTS["stripe"])
    assert project.agent.environment == found.environment
    again = look(tmp_path)
    assert again.ready
    assert again.has_settings
    assert again.company == "stripe"


@pytest.mark.parametrize("company", list(PAYMENTS))
def test_the_examples_are_ready(company: str, tmp_path: Path) -> None:
    folder = make_example(tmp_path, company)
    found = look(tmp_path)
    assert found.ready
    assert (found.folder, found.company) == (str(folder.resolve()), company)
    assert found.model == "claude-haiku-5-5"
    changed = agent(folder, "# mine", "agent.py")
    assert make_example(tmp_path, company) == changed
    assert (folder / "agent.py").read_text(encoding="utf-8") == "# mine"


@pytest.mark.parametrize("name", READY_AGENTS)
def test_every_example_can_be_copied_and_read(name: str, tmp_path: Path) -> None:
    folder = make_example(tmp_path, name, settings=True)
    project = read_project(folder / "forkodds.toml")
    assert project.agent.prices
    assert (folder / project.agent.target.split()[-1]).is_file()
    found = look(folder)
    assert found.ready, found.problems


def test_a_refund_that_langchain_sends_again_by_itself(tmp_path: Path) -> None:
    retry = "from langchain.agents.middleware import ToolRetryMiddleware\n"
    agent(tmp_path, STRIPE + retry + "ToolRetryMiddleware(max_retries=2)\n")
    found = look(tmp_path)
    assert found.ready
    assert "again by itself" in found.problems[0].title
    agent(tmp_path, STRIPE + retry + 'ToolRetryMiddleware(tools=["show_refunds"])\n')
    assert not look(tmp_path).problems


def test_the_missing_key_fits_the_ai(tmp_path: Path) -> None:
    agent(tmp_path, STRIPE.replace("anthropic", "json") + "from agents import Agent\n")
    assert "FORKODDS_SERVER_KEY" in look(tmp_path, has_key=False).problems[0].code
    agent(tmp_path, STRIPE)
    assert "FORKODDS_CLAUDE_KEY" in look(tmp_path, has_key=False).problems[0].code


def test_an_agent_that_only_knows_the_real_address_is_not_started(tmp_path: Path) -> None:
    fixed = STRIPE.replace(
        'stripe.api_base = os.environ.get("STRIPE_API_BASE", stripe.api_base)', ""
    )
    found = look(agent(tmp_path, fixed))
    assert not found.ready
    assert "address of Stripe" in found.problems[0].title
    assert "STRIPE_API_BASE" in found.problems[0].code
    # The address where Stripe calls the agent isn't the one that the agent calls.
    hook = fixed + 'hook = os.environ["STRIPE_WEBHOOK_URL"]\n'
    found = look(agent(tmp_path, hook))
    assert not found.ready
    assert "STRIPE_WEBHOOK_URL" not in found.environment


def test_a_real_key_in_the_code_stops_the_test(tmp_path: Path) -> None:
    found = look(agent(tmp_path, STRIPE + 'key = "sk_' + 'live_abc123"\n'))
    assert not found.ready
    assert "real payment key" in found.problems[0].title
    assert "abc123" not in str(found)


def test_a_real_key_in_a_settings_file_is_replaced(tmp_path: Path) -> None:
    agent(tmp_path)
    (tmp_path / ".env").write_text("STRIPE_KEY=sk_" + "live_abc123\n", encoding="utf-8")
    found = look(tmp_path)
    assert found.ready
    assert found.environment["STRIPE_KEY"] == "sk_test_{api_token}"
    assert "abc123" not in str(found)
    agent(tmp_path, STRIPE + "load_dotenv(override=True)\n")
    assert not look(tmp_path).ready


def test_what_is_missing_is_said(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert not look(tmp_path).ready
    agent(tmp_path, "import anthropic\n")
    assert titles(tmp_path, start="python bot.py") == ["Which payment company does it use?"]
    agent(tmp_path)
    assert titles(tmp_path, has_key=False) == ["Your AI key is missing"]
    assert "find the program" in titles(tmp_path, start="python nothing.py")[0]
    monkeypatch.setattr("forkodds.myagent._not_installed", lambda code, start: ["stripe"])
    other = str(tmp_path / "other" / "python")
    monkeypatch.setattr("forkodds.myagent.find_python", lambda folder: other)
    assert look(tmp_path).problems[0].code.endswith(f'"{other}" -m pip install stripe')
    monkeypatch.setattr("forkodds.myagent.shutil.which", lambda name: other)
    assert look(tmp_path).problems[0].code == "python -m pip install stripe"
    with pytest.raises(WorldError, match="no folder"):
        look(tmp_path / "gone")


def test_every_import_is_checked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    code = "import json\nimport helper\nimport not_there.part\nfrom also_missing import x\n"
    agent(tmp_path, "", "helper.py")
    agent(tmp_path, STRIPE + code)
    installed = [p for p in look(tmp_path).problems if "Not installed" in p.title]
    assert "also_missing" in installed[0].title
    assert "not_there" in installed[0].title
    assert "json" not in installed[0].title
    assert "helper" not in installed[0].title


def test_several_agents_are_listed(tmp_path: Path) -> None:
    agent(tmp_path / "one")
    agent(tmp_path / "two words", name="my bot.py")
    agent(tmp_path / "node_modules")
    found = look(tmp_path)
    assert not found.ready
    assert [a.title for a in found.agents] == ["one/bot.py", "two words/my bot.py"]
    second = found.agents[1]
    assert look(Path(second.folder), second.start).ready


# On the page.


@contextmanager
def page(folder: Path) -> Iterator[tuple[httpx.Client, str]]:
    tester, http = build(
        refund_robot(Rules("retry", "same", ignores=0)), float("inf"), 0, 4, folder
    )
    threading.Thread(target=http.serve_forever, daemon=True).start()
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{http.server_port}", timeout=60) as web:
            yield web, tester.secret
    finally:
        http.shutdown()
        http.server_close()


def test_nothing_is_read_or_started_without_the_secret(tmp_path: Path) -> None:
    started = tmp_path / "started"
    folder = agent(tmp_path / "agent", f"{STRIPE}open({str(started)!r}, 'w')\n")
    asked = {"folder": str(folder), "start": "python bot.py", "company": "stripe", "size": "quick"}
    with page(tmp_path / "reports") as (web, secret):
        for path in ("look", "example", "test"):
            for wrong in (b"", b"wrong", "é".encode()):
                raw = {b"X-ForkOdds-Secret": wrong}
                assert web.post(f"/api/agent/{path}", json=asked, headers=raw).status_code == 403
            evil = {"X-ForkOdds-Secret": secret, "Origin": "https://evil.example"}
            assert web.post(f"/api/agent/{path}", json=asked, headers=evil).status_code == 403
        assert secret not in web.get("/api/status").text
        assert secret not in web.get("/").text
    assert not started.exists()


@pytest.mark.parametrize("unit", ["$", "replies"])
def test_a_used_up_limit_says_where_to_raise_it(tmp_path: Path, unit: str) -> None:
    folder = tmp_path / "agent"
    folder.mkdir()
    settings = '[job]\nworld = "stripe"\n[agent]\nai = "pretend"\n[test]\nmax_dollars = 0.5\n'
    (folder / "forkodds.toml").write_text(settings, encoding="utf-8")
    model = refund_robot(Rules("retry", "same", ignores=0))
    model.unit = unit  # type: ignore[assignment]
    tester = server.Tester(model, 2, 1, tmp_path, {})
    tester._agent_spent = 2
    [said] = tester.test_agent(AgentTest(str(folder), "", "", "quick", False))
    assert "used up" in said["problem"]
    assert str(folder.resolve() / "forkodds.toml") in said["problem"]
    assert ("--max-dollars" in said["problem"]) == (unit == "$")
    assert ("stops at $0.50" in said["problem"]) == (unit == "$")


def test_a_limit_that_is_too_low_is_not_called_an_error_of_the_ai() -> None:
    assert "max_dollars" in explain(BudgetReached())


def test_the_page_tests_an_agent_and_checks_its_mistakes_again(tmp_path: Path) -> None:
    folder = tmp_path / "agent"
    folder.mkdir()
    settings = '[job]\nworld = "razorpay"\n\n[agent]\nai = "pretend"\n'
    (folder / "forkodds.toml").write_text(settings, encoding="utf-8")
    asked = {"folder": str(folder), "size": "quick", "hard": True}
    with page(tmp_path / "reports") as (web, secret):
        web.headers["X-ForkOdds-Secret"] = secret
        found = web.post("/api/agent/look", json=asked).json()
        assert found["ready"]
        assert found["company"] == "razorpay"
        assert web.post("/api/agent/look", json={"folder": "gone"}).status_code == 400
        assert web.post("/api/agent/test", json={**asked, "size": "?"}).status_code == 400
        first, second = (
            [json.loads(line) for line in web.post("/api/agent/test", json=asked).text.splitlines()]
            for _ in range(2)
        )
        result = first[-1]["result"]
        assert web.get(result["report"]).status_code == 200
    assert any("progress" in message for message in first)
    assert result["advice"]["title"] == "Give every action one fixed key"
    assert result["before"] is None
    assert result["rechecks"] == []
    assert any("stress test" in remark for remark in result["remarks"])
    assert second[0]["progress"]["step"] == "again"
    result = second[-1]["result"]
    assert result["before"] == first[-1]["result"]["headline"]
    assert {r["verdict"] for r in result["rechecks"]} == {"happens"}


def test_an_agent_that_is_not_ready_is_not_started(tmp_path: Path) -> None:
    started = tmp_path / "started"
    code = f"import anthropic, stripe\nopen({str(started)!r}, 'w')\n"
    asked = {"folder": str(agent(tmp_path / "agent", code)), "size": "quick"}
    with page(tmp_path / "reports") as (web, secret):
        web.headers["X-ForkOdds-Secret"] = secret
        answer = web.post("/api/agent/test", json=asked).text
    assert "isn't ready" in answer
    assert not started.exists()
