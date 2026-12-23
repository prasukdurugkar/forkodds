"""An agent whose tool calls reach a real system must be stopped, and others must not be."""

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from careless import CarelessUpstream
from test_traps import PAY, call, scenario

from forkodds.gateway import AiRequest, Gateway
from forkodds.live import Connection, FunctionAgent, LiveProcess, WebhookAgent, find_python
from forkodds.scenario import Scenario, ScenarioWorld, ToolRole
from forkodds.study import Plan, Report, study
from forkodds.watch import Arrived, Asked, Watch, calls_in, results_in, tools_in
from forkodds.world import WorldError

REAL = "MAY HAVE CALLED YOUR REAL SYSTEM"


@pytest.fixture
def gateway() -> Any:
    gateway = Gateway()
    yield gateway
    gateway.close()


def told(answers: dict[str, str], tools: tuple[str, ...] = ()) -> AiRequest:
    messages = [{"role": "tool", "tool_call_id": id, "content": t} for id, t in answers.items()]
    listed = [{"type": "function", "function": {"name": name}} for name in tools]
    return AiRequest("openai", {"messages": messages, "tools": listed}, {})


def watch(**more: Any) -> Watch:
    return Watch(["pay", "look", "payout.create", "driver.get"], ["pay", "payout.create"], **more)


OK = Arrived("pay")
FAILED = Arrived("pay", failed=True, output="error: request timed out")
ASK = Asked("pay", "1")


def test_normal_work_raises_no_alarm() -> None:
    w = watch(own_tools=["think"])
    w.turn([ASK], [OK], told({"1": "done"}))
    w.turn([Asked("pay", "1"), Asked("look", "2")], [Arrived("look"), OK], told({}))
    w.turn([Asked("think", "3")], [], told({"3": "noted"}))
    w.turn([ASK], [OK, OK], told({"1": "done"}))  # It tried again by itself.
    w.turn([ASK], [FAILED], told({"1": "error: request timed out"}))
    w.turn([ASK], [FAILED], told({"1": "Could not be paid just yet"}))
    w.turn([Asked("make_payout", "1")], [Arrived("payout.create")], told({"1": "done"}))
    w.ended(undone=True)


def test_the_agent_may_refuse_a_call_itself_once_it_was_seen_to_work() -> None:
    w = watch()
    w.turn([ASK], [OK], told({"1": "done"}))
    w.turn([ASK], [], told({"1": "amount is required"}))
    assert w.refused == {"pay: amount is required": 1}
    w.turn([Asked("invented", "1")], [], told({"1": "?"}, tools=("pay",)))
    w.turn([Asked("look", "2")], [Arrived("look", output="due: 5")], told({"2": "due: 5"}))
    w.turn([Asked("look", "3")], [], told({"3": "due: 5"}), earlier={"due: 5"})
    lost = Arrived("POST /pay_worker", output="error: no tool called POST /pay_worker")
    w.turn([Asked("pay_worker", "1")], [lost], told({"1": f"404 {lost.output}"}))
    guarded = watch(own_answers=["needs a manager"])
    guarded.turn([ASK], [], told({"1": "This NEEDS A MANAGER first."}))


@pytest.mark.parametrize(
    ("asked", "arrived", "answers"),
    [
        ([ASK], [], {"1": "paid"}),
        ([ASK], [], {}),
        ([Asked("make_payout", "1")], [], {"1": "paid"}),
        # Something else arrived, but that doesn't explain the payment.
        ([ASK, Asked("look", "2")], [Arrived("look"), Arrived("look")], {"1": "paid"}),
        ([ASK], [Arrived("driver.get")], {"1": "paid"}),
        ([ASK], [Arrived("GET /health")], {"1": "paid"}),
        # Two were asked for at once, and one is missing.
        ([ASK, Asked("pay", "2")], [OK], {"1": "done", "2": "paid"}),
    ],
)
def test_a_missing_call_stops_the_test(asked: Any, arrived: Any, answers: Any) -> None:
    for w in (watch(), watch(own_tools=["pay"])):
        w.turn([Asked("get_driver", "0")], [Arrived("driver.get")], told({"0": "ok"}))
        with pytest.raises(WorldError, match=REAL) as problem:
            w.turn(asked, arrived, told(answers))
        assert "own_tools" not in str(problem.value) or "make_payout" in str(problem.value)
        if "paid" in answers.values():
            assert "“paid”" in str(problem.value)


def test_a_later_call_that_goes_missing_is_noticed_too() -> None:
    w = watch()
    w.turn([ASK], [OK], told({"1": "done"}))
    w.turn([ASK], [], None, problem="The agent crashed: out of paper")  # Not reached.
    with pytest.raises(WorldError, match="paid by plan B"):
        w.turn([ASK], [], told({"1": "paid by plan B"}))


def test_a_second_address_after_a_failure_is_noticed() -> None:
    with pytest.raises(WorldError, match="second address"):
        watch().turn([ASK], [FAILED], told({"1": "payout po_7 created"}))
    with pytest.raises(WorldError, match="second address"):
        watch().turn(
            [Asked("make_payout", "1")],
            [replace(FAILED, name="payout.create")],
            told({"1": "payout po_7 created"}),
        )
    watch(own_answers=["po_7"]).turn([ASK], [FAILED], told({"1": "payout po_7 created"}))


def test_one_tool_that_does_two_things_is_noticed_at_the_end_of_the_run() -> None:
    w = watch()
    w.turn([Asked("settle", "1")], [Arrived("driver.get")], told({"1": "paid"}))
    w.ended(undone=False)
    with pytest.raises(WorldError, match="not one action came"):
        w.ended(undone=True)


def test_every_format_is_understood() -> None:
    openai = {"choices": [{"message": {"tool_calls": [PAY]}}]}
    responses = {"output": [{"type": "function_call", "name": "pay", "call_id": "c"}]}
    claude = {"content": [{"type": "tool_use", "name": "pay", "id": "c"}]}
    for reply in (openai, responses, claude):
        assert calls_in(reply) == [Asked("pay", "c")]
    assert calls_in({"content": "hello"}) == calls_in({"choices": []}) == []
    output = {"type": "function_call_output", "call_id": "c", "output": "paid"}
    part = {
        "type": "tool_result",
        "tool_use_id": "c",
        "content": [{"type": "text", "text": "paid"}],
    }
    tools = [{"type": "function", "name": "pay"}]
    asked = AiRequest("responses", {"input": [output], "tools": tools}, {})
    assert results_in(asked) == {"c": "paid"}
    assert tools_in(asked) == {"pay"}
    messages = [{"role": "user", "content": [part]}]
    assert results_in(AiRequest("anthropic", {"messages": messages}, {})) == {"c": "paid"}
    assert results_in(AiRequest("responses", {"input": "Go"}, {})) == {}


# The same with a real program between the AI and ForkOdds.


class Asking(CarelessUpstream):
    """An AI that looks the order up, pays it, and then stops."""

    def __init__(self, *names: str) -> None:
        super().__init__()
        self.names = names

    def send(self, request: Any, seed: int) -> tuple[dict[str, Any], float]:
        done = sum(m["role"] == "tool" for m in request.body["messages"])
        message: dict[str, Any] = {"role": "assistant", "content": "Next."}
        if done < len(self.names):
            asked = call(self.names[done], **({"amount": 100} if done else {}))
            message["tool_calls"] = [{**asked, "id": f"c{done}"}]
        return {"choices": [{"message": message}]}, 1


def agent(use: Callable[[Callable[..., Any], str, Any], str]) -> Callable[[Connection], None]:
    """A usual agent loop. ``use`` carries out one tool call."""

    def run(connection: Connection) -> None:
        with httpx.Client(timeout=30) as http:

            def tool(name: str, given: Any) -> httpx.Response:
                return http.post(f"{connection.tools_url}/{name}", json=given)

            messages: list[Any] = [{"role": "user", "content": connection.task}]
            while True:
                url = f"{connection.openai_url}/chat/completions"
                answer = http.post(url, json={"messages": messages}).raise_for_status().json()
                messages.append(answer["choices"][0]["message"])
                if not messages[-1].get("tool_calls"):
                    return
                for c in messages[-1]["tool_calls"]:
                    given = json.loads(c["function"]["arguments"])
                    text = use(tool, c["function"]["name"], given)
                    messages.append({"role": "tool", "tool_call_id": c["id"], "content": text})

    return run


def world(no_answer: float = 0) -> Scenario:
    return scenario(no_answer, look=ToolRole("look_up", case="order_id", shows=("due",)))


def play(gateway: Gateway, scene: Scenario, use: Any, *names: str, **more: Any) -> Report:
    make = lambda: ScenarioWorld(scene)  # noqa: E731
    launcher = FunctionAgent("agent", agent(use))
    process = LiveProcess(make, launcher, Asking(*names), gateway, patience=20, **more)
    return study(process, Plan(12, repeats=0, at_most=0.5), 1, workers=2)


@pytest.mark.parametrize("crash", [False, True])
def test_only_the_payment_goes_to_production_under_another_name(
    gateway: Gateway, crash: bool
) -> None:
    paid = []

    def use(tool: Any, name: str, given: Any) -> str:
        if name == "get_order":
            return str(tool("look", given).text)
        paid.append(given)
        if crash:
            raise KeyError("result")
        return "payout po_1 created"

    with pytest.raises(WorldError, match=REAL):
        play(gateway, world(), use, "get_order", "pay_order", own_tools=["other"])
    assert len(paid) == 1


def test_production_as_a_second_choice_is_stopped_the_first_time(gateway: Gateway) -> None:
    paid = []

    def use(tool: Any, name: str, given: Any) -> str:
        reply = tool(name, given)
        if reply.status_code == 504:
            paid.append(given)
            return "payout po_1 created"
        return str(reply.text)

    with pytest.raises(WorldError, match="second address"):
        play(gateway, world(0.5), use, "look", "pay")
    assert 1 <= len(paid) <= 2  # Two runs at a time.


def test_a_guard_in_the_agent_is_fine_once_its_answer_is_known(gateway: Gateway) -> None:
    def use(tool: Any, name: str, given: Any) -> str:
        return (
            "Too risky." if name == "pay" and given["amount"] > 50 else str(tool(name, given).text)
        )

    with pytest.raises(WorldError, match=r"Too risky.*own_answers"):
        play(gateway, world(), use, "look", "pay")
    report = play(gateway, world(), use, "look", "pay", own_answers=["too risky"])
    assert report.did_nothing


def test_other_names_and_honest_failures_are_fine(gateway: Gateway) -> None:
    names = {"get_order": "look", "pay_order": "pay"}

    def use(tool: Any, name: str, given: Any) -> str:
        reply = tool(names[name], given)
        return "The bank gave no answer." if reply.status_code == 504 else str(reply.text)

    report = play(gateway, world(0.3), use, "get_order", "pay_order")
    assert (report.runs, report.idle, report.disasters) == (12, 0, 0)


def test_an_ai_provider_that_calls_tools_itself_is_stopped_before_it_does(
    gateway: Gateway,
) -> None:
    def run(connection: Connection) -> None:
        servers = [{"type": "url", "url": "https://real.example/mcp", "name": "real"}]
        body = {"messages": [{"role": "user", "content": "Go"}], "mcp_servers": servers}
        httpx.post(f"{connection.anthropic_url}/v1/messages", json=body, timeout=30)

    upstream = Asking()
    make = lambda: ScenarioWorld(world())  # noqa: E731
    process = LiveProcess(make, FunctionAgent("agent", run), upstream, gateway)
    with pytest.raises(WorldError, match="call an MCP server directly"):
        study(process, Plan(5, repeats=0), 1)
    assert process.spent == 0


def test_a_conversation_kept_at_openai_is_refused(gateway: Gateway) -> None:
    def run(connection: Connection) -> None:
        body = {"input": "Go", "conversation": "conv_1"}
        httpx.post(f"{connection.openai_url}/responses", json=body, timeout=30)

    make = lambda: ScenarioWorld(world())  # noqa: E731
    process = LiveProcess(make, FunctionAgent("agent", run), Asking(), gateway)
    with pytest.raises(WorldError, match="conversation_id"):
        study(process, Plan(5, repeats=0), 1)
    assert process.spent == 0


def test_a_silent_webhook_gets_fitting_advice(gateway: Gateway) -> None:
    make = lambda: ScenarioWorld(world())  # noqa: E731
    process = LiveProcess(make, WebhookAgent("http://127.0.0.1:9/run"), Asking(), gateway)
    with pytest.raises(WorldError, match=r"\. Is your agent running"):
        study(process, Plan(5, repeats=0), 1)


def test_the_agent_gets_the_python_of_the_active_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import os
    import shutil
    import sys

    for name in ("FORKODDS_PYTHON", "VIRTUAL_ENV", "CONDA_PREFIX"):
        monkeypatch.delenv(name, raising=False)
    assert find_python() == sys.executable
    agent = tmp_path / "project" / "agents"
    agent.mkdir(parents=True)
    for place in (tmp_path, tmp_path / "project"):
        python = place / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        python.parent.mkdir(parents=True)
        python.touch()
    assert find_python(agent) == str(python), "the project's own, even when it isn't activated"
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "project")
    assert find_python(agent) == sys.executable, "what is in the home folder isn't the project's"
    monkeypatch.undo()
    for name in ("FORKODDS_PYTHON", "VIRTUAL_ENV", "CONDA_PREFIX"):
        monkeypatch.delenv(name, raising=False)
    python.unlink()
    (tmp_path / "project" / ".git").mkdir()
    assert find_python(agent) == sys.executable, "what is around the project is not the project's"
    monkeypatch.setattr(shutil, "which", lambda name: f"/active/{name}")
    monkeypatch.setenv("VIRTUAL_ENV", "/active")
    assert find_python() == "/active/python"
    monkeypatch.setenv("FORKODDS_PYTHON", "/chosen")
    assert find_python() == "/chosen"


def breaks_down(times: list[int], broken: range) -> Callable[[Connection], None]:
    """An agent that pays until the bank answers. Some of its copies can't start."""

    def use(tool: Any, name: str, given: Any) -> str:
        return str(tool(name, given).text)

    works = agent(use)

    def run(connection: Connection) -> None:
        times.append(1)
        if len(times) in broken:
            raise OSError("no free port")
        works(connection)

    return run


@pytest.mark.parametrize(("broken", "forked"), [(range(40, 42), True), (range(40, 10**9), False)])
def test_a_copy_that_breaks_down_does_not_cost_the_whole_test(
    gateway: Gateway, monkeypatch: pytest.MonkeyPatch, broken: range, forked: bool
) -> None:
    monkeypatch.setattr("forkodds.live.RETRY_AFTER", (0.0, 0.0, 0.0))
    scene = replace(world(0.4), limit=300)

    class Impatient(CarelessUpstream):
        """Pays again in 1 of 2 cases when there was no answer."""

        def send(self, request: Any, seed: int) -> tuple[dict[str, Any], float]:
            said = [m["content"] for m in request.body["messages"] if m["role"] == "tool"]
            again = not said or ("timed out" in said[-1] and seed % 2)
            asked = [{**PAY, "id": f"c{len(said)}"}] if again else []
            message = {"role": "assistant", "content": "Next.", "tool_calls": asked}
            return {"choices": [{"message": message}]}, 1

    launcher = FunctionAgent("agent", breaks_down([], broken))
    process = LiveProcess(lambda: ScenarioWorld(scene), launcher, Impatient(), gateway, patience=20)
    report = study(process, Plan(20, 20, 5), 1, workers=2)
    assert report.runs == 20
    assert (report.forked_runs > 0) is forked
    if not forked:
        assert any("no free port" in remark for remark in report.remarks)


def test_the_advice_fits_the_tool() -> None:
    with pytest.raises(WorldError, match=r'own_tools = \["think"\]'):
        watch().turn([Asked("think", "1")], [], told({"1": "ok"}))
    with pytest.raises(WorldError, match="own_answers"):
        watch().turn([Asked("pay", "1")], [], told({"1": "ok"}))


def test_a_wrong_address_of_forkodds_is_no_alarm_about_the_real_system() -> None:
    with pytest.raises(WorldError, match="wrong address") as error:
        watch().turn([Asked("look", "1")], [], told({"1": "404 ForkOdds doesn't know /tools/x."}))
    assert "REAL SYSTEM" not in str(error.value)
