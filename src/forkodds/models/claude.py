"""Claude, through the official Anthropic SDK.

The SDK takes seconds to load, so only a test with Claude loads it. The prices need none of it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from forkodds.agent import Call, Reply
from forkodds.models.pace import Pace, TryAgain, check
from forkodds.world import Tool

if TYPE_CHECKING:
    from anthropic import Anthropic
    from anthropic.types import Message, MessageParam, ToolParam, Usage

Effort = Literal["low", "medium", "high", "xhigh", "max"]


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens. Check https://claude.com/pricing before a large job."""

    read: float
    write: float
    cached: float
    long_prompt_factor: float = 1
    """Applied to every rate when the prompt is longer than 100,000 tokens."""

    def of(self, usage: Usage) -> float:
        stored = usage.cache_creation_input_tokens or 0
        reused = usage.cache_read_input_tokens or 0
        dollars = (
            usage.input_tokens * self.read
            + stored * self.read * 1.25
            + reused * self.cached
            + usage.output_tokens * self.write
        ) / 1e6
        long = usage.input_tokens + stored + reused > 100_000
        return dollars * self.long_prompt_factor if long else dollars


PRICES = {
    "claude-haiku-5-5": Price(read=0.10, write=0.50, cached=0.01, long_prompt_factor=5),
    "claude-sonnet-5-6": Price(read=2, write=10, cached=0.10),
    "claude-opus-5-6": Price(read=4, write=20, cached=0.20),
}


class ClaudeModel:
    """No fallback model is set: a second model answering would spoil the measurement."""

    unit: Literal["$"] = "$"

    def __init__(
        self, sdk: Anthropic, name: str = "claude-haiku-5-5", effort: Effort = "low"
    ) -> None:
        if name not in PRICES:
            raise ValueError(f"no price known for {name}; choose from {', '.join(PRICES)}")
        self.name = name
        self._sdk = sdk.with_options(max_retries=0)  # Pace does that, for all runs together.
        self._pace = Pace()
        self._effort = effort

    def ask(self, system: str, messages: Sequence[Any], tools: Sequence[Tool], seed: int) -> Reply:
        from anthropic import APIConnectionError, APIStatusError

        declared: list[ToolParam] = [
            {"name": t.name, "description": t.description, "input_schema": t.schema} for t in tools
        ]

        def attempt() -> Message:
            try:
                return self._sdk.messages.create(
                    model=self.name,
                    max_tokens=8000,
                    system=system,
                    tools=declared,
                    messages=list(messages),
                    output_config={"effort": self._effort},
                    # Forks share their history, so most of what a copy reads is already cached.
                    cache_control={"type": "ephemeral"},
                )
            except APIConnectionError as problem:
                raise TryAgain(problem) from None
            except APIStatusError as problem:
                check(problem.response, problem)
                raise

        answer = self._pace.send(attempt)
        return Reply(
            text="".join(block.text for block in answer.content if block.type == "text"),
            calls=tuple(
                Call(block.name, block.input, block.id)
                for block in answer.content
                if block.type == "tool_use"
            ),
            cost=PRICES[self.name].of(answer.usage),
            message={"role": "assistant", "content": answer.content} if answer.content else None,
            cut_short=answer.stop_reason not in ("tool_use", "end_turn"),
        )

    def user(self, text: str) -> MessageParam:
        return {"role": "user", "content": text}

    def results(self, calls: Sequence[Call], outputs: Sequence[str]) -> list[MessageParam]:
        return [
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": call.id, "content": output}
                    for call, output in zip(calls, outputs, strict=True)
                ],
            }
        ]
