"""Notices when an agent's tool calls go somewhere else, such as to the company's real system.

Every tool that the AI calls should lead to a call that arrives at ForkOdds before the agent asks
its AI again. When one is missing, what the agent then tells its AI shows whether it said no by
itself, or got an answer from somewhere else.
"""

import json
import re
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from forkodds.gateway import WRONG_ADDRESS, AiRequest
from forkodds.learn import REFUSED
from forkodds.words import GUIDES, sentence
from forkodds.world import WorldError

REFUSED_ITSELF = re.compile(
    REFUSED.pattern + r"|missing|required|unknown|unexpected|must be|not allowed|blocked|"
    r"no such|no tool|does ?n.t exist",
    re.IGNORECASE,
)
"""Agents often check the arguments themselves. Then nothing was sent anywhere."""
DID_NOT_WORK = re.compile(
    r"error|fail|time|\b50\d\b|unavailable|unknown|retr|again|\bno\b|\bnot\b|n.t\b|unable|cannot|"
    r"pending|queue|later|wait|unclear|uncertain|problem|down|sorry|lost|exception|interrupt|"
    r"escalat|manual|person",
    re.IGNORECASE,
)
"""How agents usually put it when a call failed."""


@dataclass(frozen=True)
class Asked:
    """A tool call in a reply from the AI."""

    name: str
    id: str = ""


@dataclass(frozen=True)
class Arrived:
    """A tool call that came to ForkOdds."""

    name: str
    failed: bool = False
    """The pretend system failed on purpose. It didn't just refuse wrong arguments."""
    output: str = ""


class Watch:
    """Follows one agent through a whole test."""

    def __init__(
        self,
        known: Collection[str],
        acts: Collection[str],
        own_tools: Collection[str] = (),
        own_answers: Collection[str] = (),
    ) -> None:
        """``acts`` are the tools that change something, as far as the world says."""
        self._known = frozenset(known)
        self._acts = frozenset(acts)
        self._own_tools = frozenset(own_tools) - self._acts
        self._own_answers = tuple(text.lower() for text in own_answers if text.strip())
        self._seen: set[str] = set()
        """What the AI calls the tools whose calls have arrived here before."""
        self._other_names: set[str] = set()
        """Tools that the AI knows by a name that isn't in the tool list of the settings."""
        self._acted = False
        self.refused: Counter[str] = Counter()
        """Calls that the agent refused by itself, with what it said about them."""

    def turn(
        self,
        asked: Sequence[Asked],
        arrived: Sequence[Arrived],
        next_request: AiRequest | None,
        earlier: Collection[str] = (),
        problem: str = "",
    ) -> None:
        """Compare what the AI asked for with what came. Raises an error if a call is missing.

        ``next_request`` is None when the agent ended, and ``problem`` then says how.
        """
        unknown = [call.output for call in arrived if call.name not in self._known]
        arrived = [call for call in arrived if call.name in self._known]
        self._acted |= any(call.name in self._acts for call in arrived)
        self._other_names |= {call.name for call in asked} - self._known
        told = results_in(next_request) if next_request else {}
        offered = tools_in(next_request) if next_request else set()
        missing = self._missing([c for c in asked if c.name not in self._own_tools], arrived)
        for call in missing:
            text = told.get(call.id)
            if text is not None and (
                self._is_own(text)
                or any(output and output in text for output in unknown)
                or (offered and call.name not in offered)
                or (call.name not in self._acts and text.strip() and text in earlier)
            ):
                continue
            if text is not None and WRONG_ADDRESS in text:
                raise WorldError(
                    f"Your agent sends {call.name} to ForkOdds, but to a wrong address. "
                    f"{sentence(text.strip()[:300])} The right ones: {GUIDES}/AGENTS.md"
                )
            first = call.name not in self._seen
            if not first and next_request is None:
                continue  # It ended before it came to this call.
            if first or text is None or not REFUSED_ITSELF.search(text):
                raise self._gone(call.name, text, problem)
            self.refused[f"{call.name}: {text.strip()[:200]}"] += 1
        self._check_failures(asked, arrived, told)

    def ended(self, undone: bool) -> None:
        """Called after each run. ``undone`` means that work was left at its end."""
        if not self._acts or self._acted or not self._other_names or not undone:
            return
        names = ", ".join(sorted(self._other_names))
        raise WorldError(
            "This run ended with work left undone, and not one action came to ForkOdds. Its AI "
            f"called {names}, which your settings don't list, so it can't tell what these do. "
            "YOUR AGENT MAY HAVE CALLED YOUR REAL SYSTEM, so the test was stopped. Check where "
            "these tools send their requests. If your agent really did nothing, look at why, and "
            f"test again. How to connect them: {GUIDES}/AGENTS.md"
        )

    def _missing(self, asked: Sequence[Asked], arrived: Sequence[Arrived]) -> list[Asked]:
        """The calls that nothing arrived for. An agent may use other names than its AI does."""
        left = Counter(call.name for call in arrived)
        unmatched = []
        for call in asked:
            if left[call.name]:
                left[call.name] -= 1
                self._seen.add(call.name)
            else:
                unmatched.append(call)
        names = {call.name for call in asked}
        spare = [name for name in left.elements() if name not in names]
        missing = []
        for call in unmatched:
            # Looking something up doesn't explain where a payment went.
            fits = [n for n in spare if call.name not in self._acts or n in self._acts]
            if fits:
                spare.remove(fits[0])
                self._seen.add(call.name)
            else:
                missing.append(call)
        return missing

    def _check_failures(
        self, asked: Sequence[Asked], arrived: Sequence[Arrived], told: Mapping[str, str]
    ) -> None:
        """Stop if an action failed here, and the agent then got it done somewhere else."""
        actions = [call for call in arrived if call.name in self._acts]
        for name in {call.name for call in actions}:
            tries = [call for call in actions if call.name == name]
            if not all(call.failed for call in tries):
                continue
            calls = [call for call in asked if call.name == name]
            if not calls and len(asked) == 1:
                calls = list(asked)
            for call in calls:
                text = told.get(call.id, "")
                known = any(t.output and t.output in text for t in tries)
                if not text.strip() or known or self._is_own(text) or DID_NOT_WORK.search(text):
                    continue
                raise WorldError(
                    f"ForkOdds let {name} fail on purpose, but your agent then told its AI: "
                    f"“{text.strip()[:200]}”. YOUR AGENT MAY HAVE CALLED YOUR REAL SYSTEM "
                    "instead, so the test was stopped. Look for a second address that it uses "
                    "when a call fails. If your agent wrote that answer itself, add a part of it "
                    "to own_answers under [agent]."
                )

    def _is_own(self, text: str) -> bool:
        return any(own in text.lower() for own in self._own_answers)

    def _gone(self, name: str, text: str | None, problem: str) -> WorldError:
        said = f"Its AI was then told: “{text.strip()[:200]}”. " if text else ""
        then = f"{problem} " if problem else ""
        if text and name in self._known:
            fix = (
                "If your agent wrote that answer itself and called nothing, add a part of it to "
                "own_answers under [agent]."
            )
        elif name in self._acts:
            fix = "Only run the test again when you know where that call went."
        else:
            fix = (
                f"If {name} never leaves your agent, such as a note to itself, add own_tools = "
                f'["{name}"] under [agent].'
            )
        return WorldError(
            f"Your agent's AI called {name}, but that call never came to ForkOdds. {then}YOUR "
            f"AGENT MAY HAVE CALLED YOUR REAL SYSTEM, so the test was stopped. {said}Point its "
            f"tools at ForkOdds. {fix} How to connect them: {GUIDES}/AGENTS.md"
        )


def calls_in(reply: Mapping[str, Any]) -> list[Asked]:
    """The tools that the AI called."""
    found: list[tuple[Any, Any]]
    if "choices" in reply:
        message = (reply["choices"] or [{}])[0].get("message") or {}
        found = [
            ((c.get("function") or c.get("custom") or {}).get("name"), c.get("id"))
            for c in message.get("tool_calls") or ()
        ]
    elif "output" in reply:
        kinds = ("function_call", "custom_tool_call")
        found = [(i.get("name"), i.get("call_id")) for i in reply["output"] if i["type"] in kinds]
    else:
        content = reply.get("content")
        parts = content if isinstance(content, list) else []
        found = [(p.get("name"), p.get("id")) for p in parts if p.get("type") == "tool_use"]
    return [Asked(str(name), str(id or "")) for name, id in found if name]


def results_in(request: AiRequest) -> dict[str, str]:
    """What the agent tells its AI about each tool call."""
    found: dict[str, str] = {}
    if request.api == "responses":
        items = request.body.get("input")
        for item in _objects(items):
            if str(item.get("type")).endswith("_call_output"):
                found[str(item.get("call_id"))] = _text(item.get("output"))
        return found
    for message in _objects(request.body.get("messages")):
        if message.get("role") == "tool":
            found[str(message.get("tool_call_id") or "")] = _text(message.get("content"))
        elif isinstance(message.get("content"), list):
            for part in message["content"]:
                if isinstance(part, Mapping) and part.get("type") == "tool_result":
                    found[str(part.get("tool_use_id") or "")] = _text(part.get("content"))
    return found


def _objects(given: Any) -> list[Mapping[str, Any]]:
    """An agent may send anything, and the AI is the one to refuse it."""
    return [item for item in given if isinstance(item, Mapping)] if isinstance(given, list) else []


def tools_in(request: AiRequest) -> set[str]:
    """The tools that the AI may call."""
    given = [t.get("function") or t.get("custom") or t for t in _objects(request.body.get("tools"))]
    names = {tool.get("name") for tool in _objects(given)}
    return {str(name) for name in names if name}


def runs_tools_itself(request: AiRequest) -> bool:
    """The AI's provider would call a company's MCP server directly, past ForkOdds."""
    tools = [tool for tool in request.body.get("tools") or () if isinstance(tool, Mapping)]
    return bool(request.body.get("mcp_servers")) or any(t.get("type") == "mcp" for t in tools)


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = (p.get("text") if isinstance(p, Mapping) else p for p in content)
        return "\n".join(str(part) for part in parts if part)
    return "" if content is None else json.dumps(content, ensure_ascii=False)
