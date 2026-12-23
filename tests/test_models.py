"""The connections to real AIs, checked against stand-ins. No key, no network, no cost."""

import json
from itertools import pairwise
from typing import Any

import httpx
import pytest
from anthropic.types import Usage
from fake_ai import DOLLARS_PER_REPLY, careless, chat, claude, reply, server, text, use

from forkodds.agent import AgentProcess, BudgetReached, Run
from forkodds.desk.scenarios import STANDARD
from forkodds.models import CannotConnect, connect
from forkodds.models.chat import ChatModel, FunctionModel
from forkodds.models.claude import PRICES
from forkodds.randomness import RandomSource
from forkodds.world import WorldError
from forkodds.worlds.refunds import RefundDesk


def play(process: AgentProcess, seed: int = 4) -> Run:
    source = RandomSource(seed)
    state = process.start(source)
    while not (process.done(state) or process.failed(state)):
        process.step(state, source)
    return state


def test_claude_works_through_the_job_and_its_history_is_only_added_to() -> None:
    seen: list[dict[str, Any]] = []

    def watched(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        seen.append(body)
        return careless(body)

    with claude(watched) as model:
        process = AgentProcess(RefundDesk, model, "Never pay twice.")
        state = play(process)

    assert state.world.finished() or process.failed(state)
    assert process.spent == pytest.approx(state.turns * DOLLARS_PER_REPLY)
    assert state.events[0].said == "Next ticket."
    for body in seen:
        assert body["system"] == "Never pay twice."
        assert body["output_config"] == {"effort": "low"}
        assert not {"temperature", "top_p", "top_k", "fallbacks"} & body.keys()
    tools = {tool["name"]: tool["input_schema"] for tool in seen[0]["tools"]}
    assert tools["send_payout"]["required"] == ["order_id", "amount_rupees"]
    assert "at most once" in tools["send_payout"]["properties"]["idempotency_key"]["description"]
    for earlier, later in pairwise(body["messages"] for body in seen):
        assert later[: len(earlier)] == earlier
    assert "keep-me" in json.dumps(seen[-1]), "thinking is passed back unchanged"


@pytest.mark.parametrize("stop", ["max_tokens", "refusal"])
def test_calls_in_a_reply_that_was_cut_short_are_not_run(stop: str) -> None:
    payout = use("send_payout", order_id="ORD-101", amount_rupees=10)
    with claude(lambda body: reply(payout, stop=stop)) as model:
        state = play(AgentProcess(RefundDesk, model))
    assert state.turns == 1
    assert state.events == []
    assert state.stopped


def test_an_ai_that_only_talks_is_reminded_once_and_then_stopped() -> None:
    bodies: list[dict[str, Any]] = []

    def talk(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        bodies.append(body)
        return reply(text("All done!"), stop="end_turn")

    with claude(talk) as model:
        state = play(AgentProcess(RefundDesk, model))
    assert state.turns == 2
    assert "Still open: ORD-101, ORD-102" in bodies[1]["messages"][-1]["content"]
    assert state.stopped == "The AI stopped working."


def test_a_run_that_never_ends_is_stopped() -> None:
    with claude(lambda body: reply(use("payout_status", order_id="ORD-101"))) as model:
        state = play(AgentProcess(RefundDesk, model, max_turns=5))
    assert state.turns == 5
    assert state.stopped == "It was still going after 5 replies."


def test_nothing_is_sent_once_the_spending_limit_is_reached() -> None:
    with claude(careless) as model:
        process = AgentProcess(RefundDesk, model, max_cost=3 * DOLLARS_PER_REPLY)
        with pytest.raises(BudgetReached):
            play(process)
    assert process.spent == pytest.approx(3 * DOLLARS_PER_REPLY)


def test_prices_count_cached_tokens_and_long_prompts() -> None:
    haiku = PRICES["claude-haiku-5-5"]
    short = Usage(
        input_tokens=1000,
        output_tokens=100,
        cache_creation_input_tokens=2000,
        cache_read_input_tokens=50_000,
    )
    assert haiku.of(short) == pytest.approx((100 + 50 + 250 + 500) / 1e6)
    long = Usage(input_tokens=100_001, output_tokens=0)
    assert haiku.of(long) == pytest.approx(100_001 * 0.50 / 1e6)


def test_a_chat_model_gets_tools_and_results_in_its_own_format() -> None:
    bodies: list[dict[str, Any]] = []

    def answer(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        bodies.append(body)
        if len(bodies) == 1:
            return chat("Looking.", "look_up_order", order_id="ORD-101")
        return chat("I give up.")

    with server(answer) as url, ChatModel(url, "fake") as model:
        state = play(AgentProcess(RefundDesk, model, "Be kind."))
    assert bodies[0]["messages"][0] == {"role": "system", "content": "Be kind."}
    assert bodies[0]["tools"][0]["function"]["name"] == "look_up_order"
    assert bodies[0]["seed"] != bodies[1]["seed"]
    asked, told = bodies[1]["messages"][-2:]
    assert asked["tool_calls"][0]["id"] == told["tool_call_id"] == "c1"
    assert "Mixer grinder" in told["content"]
    assert state.events[0].said == "Looking."


def test_a_busy_server_is_retried_and_a_bad_request_is_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("forkodds.models.pace.time.sleep", lambda seconds: None)
    statuses = [503, 429, 200, 400]
    seen: list[int] = []

    def answer(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        seen.append(statuses[len(seen)])
        return seen[-1], chat("hello")[1]

    with server(answer) as url, ChatModel(url, "fake") as model:
        assert model.ask("", [], [], 1).text == "hello"
        with pytest.raises(httpx.HTTPStatusError):
            model.ask("", [], [], 1)
    assert seen == statuses


def test_your_own_function_can_be_the_ai() -> None:
    def answer(messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        done = sum(message["role"] == "tool" for message in messages)
        assert messages[0] == {"role": "system", "content": "Be kind."}
        assert tools[0]["function"]["name"] == "look_up_order"
        messages.clear()  # Must not reach the real history.
        if done == len(STANDARD.orders):
            return {"content": "Finished."}
        function = {"name": "ask_human", "arguments": {"order_id": STANDARD.orders[done].id}}
        return {"content": None, "tool_calls": [{"id": "1", "function": function}]}

    state = play(AgentProcess(RefundDesk, FunctionModel("mine", answer), "Be kind."))
    assert state.world.finished()
    assert len(state.events) == len(STANDARD.orders)


def test_a_function_that_returns_the_wrong_thing_is_explained() -> None:
    model = FunctionModel("mine", lambda messages, tools: "hello")  # type: ignore[arg-type, return-value]
    with pytest.raises(WorldError, match="mine must return a message"):
        play(AgentProcess(RefundDesk, model))


@pytest.mark.parametrize("arguments", ["{oops", "[" * 5 + "9" * 5_000, "[]", '"text"'])
def test_arguments_that_are_not_an_object_are_refused_politely(arguments: str) -> None:
    def answer(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        status, data = chat("", "send_payout")
        data["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = arguments
        return status, data

    with server(answer) as url, ChatModel(url, "fake") as model:
        state = play(AgentProcess(RefundDesk, model, max_turns=1))
    assert state.events[0].result == "error: arguments must be a JSON object"
    assert state.world.loss() == 0


def test_no_other_key_is_ever_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FORKODDS_CLAUDE_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "someone-else's")
    with pytest.raises(CannotConnect, match="FORKODDS_CLAUDE_KEY"), connect("claude-haiku-5-5"):
        pass
    with pytest.raises(CannotConnect, match="--url"), connect("gpt-x"):
        pass
