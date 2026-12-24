"""AI models that ForkOdds can test."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import get_args

from forkodds.agent import Model
from forkodds.desk.robot import Rules
from forkodds.models.pace import SERVER_KEY
from forkodds.models.prices import Prices
from forkodds.models.scripted import refund_robot
from forkodds.words import GUIDES

__all__ = ["CLAUDE_KEY", "PRETEND", "SERVER_KEY", "CannotConnect", "connect"]

CLAUDE_KEY = "FORKODDS_CLAUDE_KEY"
"""Not SERVER_KEY, so that a Claude key is never sent to another server. Neither is
ANTHROPIC_API_KEY, because setting that changes how other Claude tools are billed."""


KEY_GUIDE = f"{GUIDES}/QUICKSTART.md#6-add-your-claude-key"
PRETEND = "pretend"
"""A free robot for the refund desk, to try ForkOdds without a key."""


class CannotConnect(Exception):
    """Something has to be set up before this AI can be used."""


@contextmanager
def connect(
    name: str,
    url: str | None = None,
    effort: str = "low",
    temperature: float = 0.7,
    prices: Prices | None = None,
) -> Iterator[Model]:
    """Open a connection to an AI: Claude, or any OpenAI-compatible server at ``url``."""
    if name == PRETEND:
        yield refund_robot(Rules("retry", "same", ignores=0.05))
        return
    import anthropic

    from forkodds.models.chat import ChatModel
    from forkodds.models.claude import PRICES, ClaudeModel, Effort

    if url:
        with ChatModel(url, name, temperature, os.environ.get(SERVER_KEY), prices=prices) as chat:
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
        raise CannotConnect(
            f"Put your Claude API key in the environment variable {CLAUDE_KEY}. How to do that: "
            f"{KEY_GUIDE}\nWith a ready-made system, --ai pretend is free and needs no key."
        )
    with anthropic.Anthropic(api_key=key, timeout=120) as sdk:
        yield ClaudeModel(sdk, name, effort)  # type: ignore[arg-type]
