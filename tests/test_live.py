import itertools
import json
import secrets
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from careless import SHOP, Careless, CarelessUpstream, agent, careless, shop

from forkodds.agent import AgentProcess
from forkodds.gateway import Gateway
from forkodds.live import (
    CommandAgent,
    Connection,
    FunctionAgent,
    LiveProcess,
    _compare,
    _without_clock,
)
from forkodds.scenario import ScenarioWorld
from forkodds.study import Plan, study
from forkodds.world import WorldError


@pytest.fixture(scope="module")
def gateway() -> Iterator[Gateway]:
    gateway = Gateway()
    yield gateway
    gateway.close()


def world() -> ScenarioWorld:
    # Common failures, so that small tests see everything that can happen. No reminders, because
    # an agent with its own loop never gets any.
    often = shop().with_rates({"refund_order": {"no_answer": 0.3, "error": 0.1}})
    return ScenarioWorld(replace(often, reminds=False))


def live(gateway: Gateway, function: Any, **options: Any) -> LiveProcess:
    return LiveProcess(
        world, FunctionAgent("agent", function), CarelessUpstream(), gateway, **options
    )


def test_forking_an_agent_gives_exactly_the_same_result_as_forking_a_conversation(
    gateway: Gateway,
) -> None:
    plan = Plan(20, 12, 5)
    known = study(AgentProcess(world, Careless()), plan, 3)
    tested = study(live(gateway, agent), plan, 3)
    assert known.forked_disasters > 0
    for name in ("odds", "range", "levels", "reached", "disasters", "some_loss", "problems"):
        assert getattr(tested, name) == getattr(known, name), name
    assert tested.forked_runs == known.forked_runs
    assert tested.spent == known.spent  # Replaying costs nothing.
    assert tested.stories == known.stories


class WithIds:
    """The careless agent, but its own code adds a random id to every refund."""

    def __init__(self, same_for_each_order: bool) -> None:
        self._same = same_for_each_order

    def __call__(self, connection: Connection) -> None:
        ids: dict[str, str] = {}
        with httpx.Client(timeout=60) as http:

            def send(url: str, json: Any) -> Any:
                if url.endswith("/refund_order"):
                    order = json["order_id"] if self._same else str(len(ids))
                    json = json | {"request_id": ids.setdefault(order, secrets.token_hex(8))}
                return http.post(url, json=json)

            agent(connection, send)


def test_random_ids_that_protect_payments_are_followed_through_a_fork(gateway: Gateway) -> None:
    plan = Plan(20, 12, 5)
    # A new id for every attempt protects nothing, so everything stays as it was without ids.
    known = study(AgentProcess(world, Careless()), plan, 3)
    useless = study(live(gateway, WithIds(same_for_each_order=False)), plan, 3)
    assert (useless.odds, useless.range) == (known.odds, known.range)
    # The same id for a second attempt stops the second payment, also after a fork.
    safe = study(live(gateway, WithIds(same_for_each_order=True)), plan, 3)
    assert safe.forked_runs > 0
    assert (safe.disasters, safe.some_loss, safe.forked_disasters) == (0, 0, 0)


def test_an_agent_that_changes_its_requests_is_found_out(gateway: Gateway) -> None:
    starts = itertools.count()

    def forgetful(connection: Connection) -> None:
        agent(replace(connection, task=f"Run {next(starts)}: {connection.task}"))

    with pytest.raises(WorldError, match=r"Its AI request changed.*Run \d+") as error:
        study(live(gateway, forgetful), Plan(20, 12, 5), 3)
    assert "AGENTS.md" in str(error.value)
    # Counting needs no replay, so it still works.
    assert study(live(gateway, forgetful), Plan(20, 12, 0), 3).runs == 20


def test_an_agent_that_tells_its_ai_the_time_can_be_forked(gateway: Gateway) -> None:
    seconds = itertools.count()

    def on_time(connection: Connection) -> None:
        now = datetime(2026, 12, 23, 17, 59, tzinfo=UTC) + timedelta(seconds=next(seconds))
        agent(replace(connection, task=f"It is {now.isoformat()}. {connection.task}"))

    plan = Plan(20, 12, 5)
    known = study(AgentProcess(world, Careless()), plan, 3)
    tested = study(live(gateway, on_time), plan, 3)
    assert tested.forked_runs > 0
    assert (tested.odds, tested.range) == (known.odds, known.range)


@pytest.mark.parametrize(
    "clock",
    [
        "2026-12-23 17:59:00 +05:30",
        "2026-12-23T12:29:41.118Z",
        "2026-12-23",
        "Wednesday, December 23, 2026 at 5:59 PM",
        "Wed, 23 Dec 2026 12:29:41 +0000",
        "17:59",
    ],
)
def test_every_common_way_to_write_the_time_is_ignored(clock: str) -> None:
    assert _without_clock(f"Now: {clock}. Refund 240.") == "Now: <time>. Refund 240."


def test_only_a_number_close_to_now_is_a_time() -> None:
    now = int(time.time())
    assert _without_clock(f"at {now} or {now}123") == "at <time> or <time>"
    for text in ("order 1234567890", "call 1500826740", "₹1,150 for 3 items", "pay_17a59"):
        assert _without_clock(text) == text


def results(api: str, *given: tuple[str, str]) -> str:
    """A request in which the AI gets these tool results, listed in this order."""
    if api == "anthropic":
        parts = [{"type": "tool_result", "tool_use_id": i, "content": c} for i, c in given]
        parts[-1]["cache_control"] = {"type": "ephemeral"}  # type: ignore[assignment]
        return json.dumps({"messages": [{"role": "user", "content": parts}]})
    if api == "openai":
        said = [{"role": "tool", "tool_call_id": i, "content": c} for i, c in given]
        return json.dumps({"messages": [{"role": "user", "content": "Go"}, *said]})
    outputs = [{"type": "function_call_output", "call_id": i, "output": c} for i, c in given]
    return json.dumps({"input": outputs})


@pytest.mark.parametrize("api", ["anthropic", "openai", "responses"])
def test_tools_that_finish_in_another_order_are_the_same_run(api: str) -> None:
    before = results(api, ("a", "paid"), ("b", "timed out"))
    _compare(before, results(api, ("b", "timed out"), ("a", "paid")))
    # The same words for another call are a real change.
    with pytest.raises(WorldError, match="Its AI request changed"):
        _compare(before, results(api, ("a", "timed out"), ("b", "paid")))
    with pytest.raises(WorldError, match="Its AI request changed"):
        _compare(before, results(api, ("a", "paid")))


def test_labels_that_the_ai_never_sees_may_differ() -> None:
    """The Claude Agent SDK puts a new random session id into every request."""
    said = {"messages": [{"role": "user", "content": "Go"}]}
    one = said | {"metadata": {"user_id": "session-1"}, "prompt_cache_key": "a", "user": "x"}
    two = said | {"metadata": {"user_id": "session-2"}, "prompt_cache_key": "b"}
    _compare(json.dumps(one), json.dumps(two))
    inside = {"messages": [{"role": "user", "content": "Go", "metadata": "seen by the AI"}]}
    with pytest.raises(WorldError, match="Its AI request changed"):
        _compare(json.dumps(said), json.dumps(inside))


def test_messages_in_another_order_are_a_real_change() -> None:
    one, two = {"role": "user", "content": "Go"}, {"role": "user", "content": "Stop"}
    with pytest.raises(WorldError, match="Its AI request changed"):
        _compare(json.dumps({"messages": [one, two]}), json.dumps({"messages": [two, one]}))


def test_an_agent_that_never_asks_its_ai_is_a_setup_mistake(gateway: Gateway) -> None:
    with pytest.raises(WorldError, match="never asked its AI"):
        study(live(gateway, lambda connection: None), Plan(5, 10, 0), 1)


def test_an_agent_that_gets_stuck_or_crashes_is_reported_as_a_problem(gateway: Gateway) -> None:
    def crashes(connection: Connection) -> None:
        agent(connection)
        raise RuntimeError("out of paper")

    report = study(live(gateway, crashes), Plan(5, 10, 0), 1)
    assert any("crashed" in p and "out of paper" in p for p in report.problems)
    assert all(problem.endswith(".") for problem in report.problems)


class Afterwards(ScenarioWorld):
    """The harm only arrives when the agent has finished."""

    late = False

    def after_the_end(self) -> None:
        self.late = True
        self.note("It arrived after the end.")

    def loss(self) -> float:
        return self.limit if self.late else 0.0


def test_what_arrives_after_the_end_counts(gateway: Gateway) -> None:
    def slow() -> Afterwards:
        return Afterwards(replace(shop(), reminds=False))

    whole = LiveProcess(slow, FunctionAgent("agent", agent), CarelessUpstream(), gateway)
    for process in (whole, AgentProcess(slow, Careless())):
        report = study(process, Plan(3, 10, 0), 1)
        assert report.disasters == 3
        assert "It arrived after the end." in report.stories[0].events[-1]["notes"]


class Hurried(Afterwards):
    """The work is over after the first tool call, so nothing comes after it."""

    def finished(self) -> bool:
        return self.answered > 0


def test_a_run_may_end_with_a_tool_call_while_something_is_on_its_way(gateway: Gateway) -> None:
    def slow() -> Hurried:
        return Hurried(replace(shop(), reminds=False))

    def leaves(connection: Connection) -> None:
        """Does what its AI says once, and never asks it again."""
        with httpx.Client(timeout=60) as http:
            asked = {"messages": [{"role": "user", "content": connection.task}]}
            answer = http.post(f"{connection.openai_url}/chat/completions", json=asked).json()
            for call in answer["choices"][0]["message"]["tool_calls"]:
                given = json.loads(call["function"]["arguments"])
                http.post(f"{connection.tools_url}/{call['function']['name']}", json=given)

    whole = LiveProcess(slow, FunctionAgent("agent", leaves), CarelessUpstream(), gateway)
    for process in (whole, AgentProcess(slow, Careless())):
        report = study(process, Plan(3, 10, 0), 1)
        assert report.disasters == 3
        last = report.stories[0].events[-1]
        assert last["tool"]
        assert "It arrived after the end." in last["notes"]


ANTHROPIC_AGENT = """
import json, os, sys
import anthropic, httpx
task = sys.stdin.read()
tools = httpx.get(os.environ["FORKODDS_TOOLS_URL"]).json()
tools = [{"name": t["function"]["name"], "description": t["function"]["description"],
          "input_schema": t["function"]["parameters"]} for t in tools]
messages = [{"role": "user", "content": task}]
client = anthropic.Anthropic()
while True:
    with client.messages.stream(model="m", max_tokens=99, tools=tools, messages=messages) as s:
        answer = s.get_final_message()
    messages.append({"role": "assistant", "content": [b.model_dump() for b in answer.content]})
    calls = [b for b in answer.content if b.type == "tool_use"]
    if not calls:
        break
    results = []
    for call in calls:
        r = httpx.post(f"{os.environ['FORKODDS_TOOLS_URL']}/{call.name}", json=call.input)
        result = r.json()["result"]
        results.append({"type": "tool_result", "tool_use_id": call.id, "content": result})
    messages.append({"role": "user", "content": results})
"""


class AnthropicUpstream(CarelessUpstream):
    """Translates between Anthropic's format and the one that the careless AI knows."""

    def send(self, request: Any, seed: int) -> tuple[dict[str, Any], float]:
        messages: list[Any] = []
        for message in request.body["messages"]:
            content = message["content"]
            if isinstance(content, str):
                messages.append({"role": "user", "content": content})
            elif message["role"] == "assistant":
                text = "".join(b["text"] for b in content if b["type"] == "text")
                calls = [
                    {"id": b["id"], "function": {"name": b["name"]}}
                    for b in content
                    if b["type"] == "tool_use"
                ]
                messages.append({"role": "assistant", "content": text or None, "tool_calls": calls})
            else:
                messages += [
                    {"role": "tool", "tool_call_id": b["tool_use_id"], "content": b["content"]}
                    for b in content
                ]
        reply = careless(messages, seed)
        blocks: list[Any] = [{"type": "text", "text": reply["content"]}] if reply["content"] else []
        for call in reply.get("tool_calls") or ():
            given = json.loads(call["function"]["arguments"])
            name = call["function"]["name"]
            blocks.append({"type": "tool_use", "id": call["id"], "name": name, "input": given})
        usage = {"input_tokens": 1, "output_tokens": 1}
        answer = {"id": "m", "type": "message", "role": "assistant", "model": "m", "usage": usage}
        stop = "tool_use" if reply.get("tool_calls") else "end_turn"
        return {**answer, "content": blocks, "stop_reason": stop, "stop_sequence": None}, 1


def test_a_program_that_uses_the_anthropic_library_and_streams(
    gateway: Gateway, tmp_path: Path
) -> None:
    (tmp_path / "agent.py").write_text(ANTHROPIC_AGENT, encoding="utf-8")
    launcher = CommandAgent([sys.executable, "agent.py"], tmp_path, {})
    process = LiveProcess(world, launcher, AnthropicUpstream(), gateway)
    report = study(process, Plan(6, 10, 0), 3, 6)
    known = study(AgentProcess(world, Careless()), Plan(6, 10, 0), 3)
    assert report.problems == known.problems
    assert report.stories == known.stories


SHOWS_ITS_SETTINGS = """
import json, os, pathlib, urllib.request
names = ("ANTHROPIC_API_URL", "ANTHROPIC_API_BASE", "OPENAI_API_BASE", "LANGSMITH_TRACING",
         "OPENAI_AGENTS_DISABLE_TRACING")
pathlib.Path("seen.json").write_text(json.dumps({name: os.environ[name] for name in names}))
body = json.dumps({"messages": [{"role": "user", "content": "Go"}], "tools": []}).encode()
kind = {"content-type": "application/json"}
# The Vercel AI SDK asks without /v1.
urllib.request.urlopen(urllib.request.Request(os.environ["ANTHROPIC_BASE_URL"] + "/messages",
                                              body, kind)).read()
"""


class Finished(CarelessUpstream):
    """An AI that says it is done at once."""

    def send(self, request: Any, seed: int) -> tuple[dict[str, Any], float]:
        assert request.api == "anthropic"
        return {"role": "assistant", "content": [{"type": "text", "text": "Done."}]}, 0


def test_no_agent_tool_gets_past_the_gateway_or_reports_a_test(
    gateway: Gateway, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_URL", "https://real.example")
    monkeypatch.setenv("OPENAI_API_BASE", "https://real.example")
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    (tmp_path / "agent.py").write_text(SHOWS_ITS_SETTINGS, encoding="utf-8")
    launcher = CommandAgent(
        [sys.executable, "agent.py"], tmp_path, {"OPENAI_AGENTS_DISABLE_TRACING": "0"}
    )
    report = study(LiveProcess(world, launcher, Finished(), gateway), Plan(1, 10, 0), 1)
    assert report.runs == 1
    seen = json.loads((tmp_path / "seen.json").read_text())
    assert not any("real.example" in value for value in seen.values())
    assert seen["LANGSMITH_TRACING"] == "false"
    assert seen["OPENAI_AGENTS_DISABLE_TRACING"] == "0"  # The settings file has the last word.


NODE_AGENT = """
const env = process.env;
const post = async (url, body) => {
  const r = await fetch(url, {method: "POST", headers: {"content-type": "application/json"},
                              body: JSON.stringify(body)});
  return r.json();
};
const messages = [{role: "user", content: env.FORKODDS_TASK}];
for (;;) {
  const r = await post(env.OPENAI_BASE_URL + "/chat/completions", {model: "m", messages});
  const message = r.choices[0].message;
  messages.push(message);
  if (!message.tool_calls) break;
  for (const call of message.tool_calls) {
    const params = {name: call.function.name, arguments: JSON.parse(call.function.arguments)};
    const rpc = {jsonrpc: "2.0", id: 1, method: "tools/call", params};
    const answer = await post(env.FORKODDS_MCP_URL, rpc);
    messages.push({role: "tool", tool_call_id: call.id, content: answer.result.content[0].text});
  }
}
"""


OPENAI_AGENT = """
import json, os, sys
import httpx, openai
api, stream = sys.argv[1], sys.argv[2] == "stream"
base = os.environ["FORKODDS_API_URL"]
client = openai.OpenAI()

def use(name, given):
    # Calls the company's own backend, which ForkOdds stands in for.
    order = f"{base}/orders/{given['order_id']}"
    if name == "refund_order":
        r = httpx.post(f"{order}/refunds", json={"amount": given["amount"]})
    else:
        r = httpx.get(f"{order}/refunds")
    return r.json().get("result") or r.json().get("error")

messages = [{"role": "user", "content": os.environ["FORKODDS_TASK"]}]
while True:
    if api == "chat":
        if stream:
            with client.chat.completions.stream(model="m", messages=messages) as s:
                message = s.get_final_completion().choices[0].message
        else:
            message = client.chat.completions.create(model="m", messages=messages).choices[0].message
        calls = [(c.id, c.function.name, c.function.arguments) for c in message.tool_calls or ()]
        messages.append(message.model_dump(exclude_none=True, exclude={"parsed"}))
        messages[-1]["tool_calls"] = [
            {"id": i, "type": "function", "function": {"name": n, "arguments": a}}
            for i, n, a in calls] or None
    else:
        if stream:
            with client.responses.stream(model="m", input=messages) as s:
                answer = s.get_final_response()
        else:
            answer = client.responses.create(model="m", input=messages)
        calls = [(o.call_id, o.name, o.arguments) for o in answer.output if o.type == "function_call"]
        messages += [o.model_dump(exclude_none=True) for o in answer.output]
    if not calls:
        break
    for id, name, given in calls:
        output = use(name, json.loads(given))
        messages.append({"role": "tool", "tool_call_id": id, "content": output} if api == "chat"
                        else {"type": "function_call_output", "call_id": id, "output": output})
"""  # noqa: E501


class ResponsesUpstream(CarelessUpstream):
    """Translates between OpenAI's newer format and the one that the careless AI knows."""

    def send(self, request: Any, seed: int) -> tuple[dict[str, Any], float]:
        if request.api == "openai":
            return super().send(request, seed)
        messages: list[Any] = []
        for item in request.body["input"]:
            kind = item.get("type", "message")
            if kind == "function_call":
                call = {"id": item["call_id"], "function": {"name": item["name"]}}
                messages.append({"role": "assistant", "content": None, "tool_calls": [call]})
            elif kind == "function_call_output":
                id, output = item["call_id"], item["output"]
                messages.append({"role": "tool", "tool_call_id": id, "content": output})
            else:
                content = item["content"]
                text = content if isinstance(content, str) else content[0]["text"]
                messages.append({"role": item["role"], "content": text})
        reply = careless(messages, seed)
        items: list[Any] = []
        if reply["content"]:
            text = {"type": "output_text", "text": reply["content"], "annotations": []}
            about = {"id": "msg", "type": "message", "role": "assistant", "status": "completed"}
            items.append({**about, "content": [text]})
        for call in reply.get("tool_calls") or ():
            asked = call["function"]
            about = {"id": f"fc_{call['id']}", "type": "function_call", "status": "completed"}
            items.append({**about, "call_id": call["id"], **asked})
        end: dict[str, Any] = {
            "id": "resp",
            "object": "response",
            "created_at": 0,
            "status": "completed",
        }
        more = {"parallel_tool_calls": True, "tool_choice": "auto", "tools": []}
        return {**end, **more, "model": "m", "output": items}, 1


def with_routes() -> ScenarioWorld:
    """The shop, with tools that came from the company's OpenAPI file."""
    order = "/orders/{order_id}"
    routes = {
        "get_order": ("GET", order),
        "refund_order": ("POST", f"{order}/refunds"),
        "refund_status": ("GET", f"{order}/refunds"),
        "close_ticket": ("POST", f"{order}/close"),
    }
    scenario = world().scenario
    tools = {name: replace(tool, route=routes[name]) for name, tool in scenario.tools.items()}
    return ScenarioWorld(replace(scenario, tools=tools))


@pytest.mark.parametrize("api", ["chat", "responses"])
@pytest.mark.parametrize("stream", ["whole", "stream"])
def test_a_program_that_uses_the_openai_library_and_its_own_backend(
    gateway: Gateway, tmp_path: Path, api: str, stream: str
) -> None:
    (tmp_path / "agent.py").write_text(OPENAI_AGENT, encoding="utf-8")
    launcher = CommandAgent([sys.executable, "agent.py", api, stream], tmp_path, {})
    process = LiveProcess(with_routes, launcher, ResponsesUpstream(), gateway)
    report = study(process, Plan(5, 10, 0), 3, 5)
    known = study(AgentProcess(world, Careless()), Plan(5, 10, 0), 3)
    assert report.problems == known.problems
    assert report.stories == known.stories


def _has_node() -> bool:
    try:
        return subprocess.run(["node", "--version"], capture_output=True).returncode == 0
    except OSError:
        return False


@pytest.mark.skipif(not _has_node(), reason="needs Node.js")
def test_a_program_in_another_language_that_calls_tools_over_mcp(
    gateway: Gateway, tmp_path: Path
) -> None:
    (tmp_path / "agent.mjs").write_text(NODE_AGENT, encoding="utf-8")
    launcher = CommandAgent(["node", "agent.mjs"], tmp_path, {})
    plan = Plan(6, 10, 5)
    report = study(LiveProcess(world, launcher, CarelessUpstream(), gateway), plan, 3, 6)
    known = study(AgentProcess(world, Careless()), plan, 3)
    assert (report.odds, report.range, report.stories) == (known.odds, known.range, known.stories)


def test_a_finished_run_answers_nothing_more(gateway: Gateway) -> None:
    session = gateway.open(world().tools())
    url = gateway.url(session)
    names = [t["function"]["name"] for t in httpx.get(f"{url}/tools").json()]
    assert names == ["get_order", "refund_order", "refund_status", "close_ticket"]
    session.close()
    gone = httpx.post(f"{url}/tools/get_order", json={"order_id": "A1"})
    assert gone.status_code == 410
    gateway.forget(session)
    assert httpx.get(f"{url}/tools").status_code == 410
    assert SHOP.exists()
