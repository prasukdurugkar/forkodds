"""AI models that ForkOdds can test."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import get_args

from forkodds.agent import Model
from forkodds.desk.robot import Rules
from forkodds.models.scripted import refund_robot

CLAUDE_KEY = "FORKODDS_CLAUDE_KEY"
SERVER_KEY = "FORKODDS_SERVER_KEY"
"""Two names, so that a Claude key is never sent to another server. Neither is
ANTHROPIC_API_KEY, because setting that changes how other Claude tools are billed."""


PRETEND = "pretend"
"""A free robot for the refund desk, to try ForkOdds without a key."""


class CannotConnect(Exception):
    """Something has to be set up before this AI can be used."""


@contextmanager
def connect(
    name: str, url: str | None = None, effort: str = "low", temperature: float = 0.7
) -> Iterator[Model]:
    """Open a connection to an AI: Claude, or any OpenAI-compatible server at ``url``."""
    if name == PRETEND:
        yield refund_robot(Rules("retry", "same", ignores=0.05))
        return
    try:
        import anthropic

        from forkodds.models.chat import ChatModel
        from forkodds.models.claude import PRICES, ClaudeModel, Effort
    except ImportError:
        raise CannotConnect('Testing a real AI needs more parts. In the ForkOdds folder: pip install ".[llm]"') from None

    if url:
        with ChatModel(url, name, temperature, os.environ.get(SERVER_KEY)) as chat:
            yield chat
        return
    if name not in PRICES:
        raise CannotConnect(
            f"ForkOdds knows the prices of {', '.join(PRICES)}. "
            f"To use {name} on another server, give its address with --url."
        )
    if effort not in get_args(Effort):
        raise CannotConnect(f"effort must be one of: {', '.join(get_args(Effort))}")
    key = os.environ.get(CLAUDE_KEY)
    if not key:
        # Without this check the SDK would quietly use, and bill, any other sign-in it finds.
        raise CannotConnect(f"Put your Claude API key in the environment variable {CLAUDE_KEY}.")
    with anthropic.Anthropic(api_key=key, max_retries=6, timeout=120) as sdk:
        yield ClaudeModel(sdk, name, effort)  # type: ignore[arg-type]
