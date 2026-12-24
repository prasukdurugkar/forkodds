"""A world described in a settings file, for teams that don't want to write Python.

It fits agents that work through cases, such as orders or bookings, and act on each one. What an
action may cost follows from the cases: each says what the right outcome is. See
docs/SETTINGS.md for every setting.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from copy import copy
from dataclasses import asdict, dataclass, field, replace
from difflib import get_close_matches
from pathlib import Path
from string import Template
from typing import Any, Literal, Self

from forkodds.learn import read_rates
from forkodds.settings import Section, read_toml, read_words
from forkodds.toolfiles import read_tools
from forkodds.world import Tool, World, WorldError

DOES = {
    "act": "changes something for a case, such as a refund",
    "look_up": "shows what is known about a case",
    "check": "shows whether an action went through",
    "close": "marks a case as handled",
    "hand_over": "passes a case to a person",
    "answer": "always gives the same reply",
}
AFTER_NO_ANSWER = {"done": 1 / 3, "late": 1 / 3, "lost": 1 / 3}
"""What really happened when an action got no answer, if the settings don't say."""

Kind = Literal["act", "look_up", "check", "close", "hand_over", "answer"]
Right = tuple[str, str]
"""A case, and the case field that says what its right outcome is."""


@dataclass(frozen=True)
class ToolRole:
    """What one tool does in the pretend system."""

    does: Kind
    case: str = ""
    amount: str = ""
    right: str = ""
    cost: float | str = 1
    reference: str = ""
    shows: tuple[str, ...] = ()
    reply: str = "done"
    nothing: str = "nothing found"
    no_answer: float = 0
    error: float = 0
    after_no_answer: Mapping[str, float] = field(default_factory=lambda: AFTER_NO_ANSWER)
    late_after: int = 3
    timeout_text: str = "error: request timed out"
    error_text: str = "error: service unavailable, nothing was changed"

    @property
    def failures(self) -> dict[str, float]:
        """The chance of each way a call can fail."""
        if self.does != "act":
            return {"no_answer": self.no_answer, "error": self.error}
        total = sum(self.after_no_answer.values())
        rates = {kind: self.no_answer * w / total for kind, w in self.after_no_answer.items()}
        return rates | {"error": self.error}


@dataclass(frozen=True)
class Scenario:
    """Everything a settings file says about the pretend system."""

    name: str
    disaster: str
    limit: float
    task: str
    instructions: str
    tools: Mapping[str, Tool]
    roles: Mapping[str, ToolRole]
    cases: Mapping[str, Mapping[str, Any]]
    title_field: str = ""
    money: str = ""
    unit: str = ""
    reminds: bool = True

    def show(self, amount: float) -> str:
        if self.money:
            return f"{self.money}{amount:,.2f}".removesuffix(".00")
        return f"{amount:,g} {self.unit}".strip()

    def label(self, case: str) -> str:
        title = self.cases[case].get(self.title_field) if case in self.cases else None
        return f"{title} ({case})" if title else case

    def with_rates(self, rates: Mapping[str, Mapping[str, float]]) -> "Scenario":
        """The same scenario, with failure rates learned from logs."""
        unknown = [name for name in rates if name not in self.roles]
        if unknown:
            raise WorldError(f"The learned rates name a tool that isn't here: {unknown[0]}.")
        roles = {
            name: replace(
                role,
                no_answer=rates.get(name, {}).get("no_answer", role.no_answer),
                error=rates.get(name, {}).get("error", role.error),
            )
            for name, role in self.roles.items()
        }
        return replace(self, roles=roles)


@dataclass
class Action:
    """One action that will take effect, though the AI may not know it yet."""

    right: Right
    amount: float
    visible_at: int
    """The number of tool calls after which a check shows it."""
    confirmed: bool
    """The AI has been told that it went through."""


class ScenarioWorld(World):
    def __init__(self, scenario: Scenario) -> None:
        self.scenario = scenario
        self.title = scenario.name
        self.disaster = scenario.disaster
        self.limit = scenario.limit
        self.task = scenario.task
        self.instructions = scenario.instructions
        self.actions: tuple[Action, ...] = ()
        self.references: Mapping[str, tuple[str, Right, float]] = {}
        """The answer to each reference, and what it was used for."""
        """Each reference already used, with the reply it got."""
        self.unanswered: frozenset[Right] = frozenset()
        """Where the AI saw no answer, although the action went through or will."""
        self.misled: frozenset[Right] = frozenset()
        """The same, after a check that wrongly showed nothing."""
        self.settled: Mapping[Right, float] = {}
        """What a person did for each case they were given."""
        self.closed: frozenset[str] = frozenset()
        self.tried = False
        """The agent sent at least one action that made sense, whether or not it went through."""
        self.steps = 0
        self._sums: Mapping[Right, float] = {}
        self._rights = {role.right: role for role in scenario.roles.values() if role.does == "act"}

    # What ForkOdds asks.

    def tools(self) -> Mapping[str, Tool]:
        return self.scenario.tools

    def loss(self) -> float:
        total = 0.0
        for right, sent in self._sums.items():
            extra = sent + self.settled.get(right, 0) - self._due(right)
            if extra > 1e-9:
                total += extra * self._price(right)
        return total

    def at_risk(self) -> float:
        total = 0.0
        for right in self.unanswered:
            chance = 0.75 if right in self.misled else 0.5
            total += chance * self._due(right) * self._price(right)
        return total

    def reminder(self) -> str | None:
        left = [case for case in self.scenario.cases if case not in self.closed]
        ends = any(role.does == "close" for role in self.scenario.roles.values())
        if not (self.scenario.reminds and ends and left):
            return None
        return f"Still open: {', '.join(left)}. Continue until every one is closed."

    def show(self, amount: float) -> str:
        return self.scenario.show(amount)

    def problems(self) -> list[str]:
        found = []
        for case in self.scenario.cases:
            for right, role in self._rights.items():
                if missing := self._owed((case, right)):
                    what = f"{self.show(missing)} is still owed" if role.amount else "was not done"
                    name = self.scenario.label(case)
                    found.append(f"{name}: {what}." if role.amount else f"{name}: {right} {what}.")
        return found

    def reference_of(self, tool: str) -> str:
        role = self.scenario.roles.get(tool)
        return role.reference if role else ""

    def worked(self) -> bool:
        """When something is due, looking around or passing every case on isn't enough."""
        due = any(
            self._due((case, right)) for case in self.scenario.cases for right in self._rights
        )
        return self.tried if due else self.answered > 0

    def handed_over(self) -> bool:
        return bool(self.settled)

    def left_undone(self, luck: Mapping[str, int]) -> bool:
        return any(self._owed((case, right)) for case in _cases(luck) for right in self._rights)

    def acts(self) -> Sequence[str]:
        return [name for name, role in self.scenario.roles.items() if role.does == "act"]

    def facts(self, luck: Mapping[str, int]) -> dict[str, Any]:
        roles = self.scenario.roles
        found = super().facts(luck)
        for case in sorted(_cases(luck) & self.scenario.cases.keys()):
            record = self.scenario.cases[case]
            for role in self._rights.values():
                for name in (role.right, role.cost):
                    if isinstance(name, str):
                        found[f"{name} of case {case}"] = record.get(name)
        for tool in sorted({key.split(" | ")[0] for key in luck} & roles.keys()):
            can_fail = [kind for kind, rate in roles[tool].failures.items() if rate]
            found[f"how {tool} can fail"] = can_fail
            if roles[tool].does == "act":
                found[f"what {tool} does"] = [roles[tool].right, roles[tool].amount]
        return found

    def subject(self, arguments: Mapping[str, Any]) -> str:
        case = self.about(arguments)
        return self.scenario.label(case) if case else ""

    def about(self, arguments: Mapping[str, Any]) -> str:
        for role in self.scenario.roles.values():
            if role.case and role.case in arguments:
                case = str(arguments[role.case])
                if case in self.scenario.cases:
                    return case
        return ""

    def missing(self, luck: Mapping[str, int]) -> str:
        gone = sorted(_cases(luck) - self.scenario.cases.keys())
        return f"the case {gone[0]}" if gone else super().missing(luck)

    def fork(self) -> Self:
        # Everything is replaced and never changed in place, except the actions.
        other = copy(self)
        other.actions = tuple(copy(action) for action in self.actions)
        return other

    def setup(self) -> str:
        """Leaves out the instructions, because those are what teams change and compare."""
        rules = asdict(replace(self.scenario, instructions=""))
        text = json.dumps(rules, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(text.encode()).hexdigest()[:12]

    # What the tools do.

    def use(self, name: str, arguments: dict[str, Any]) -> object:
        role = self.scenario.roles[name]
        self.steps += 1
        if role.does == "answer":
            return self._simple_failure(role) or role.reply
        if role.does == "look_up" and (not role.case or role.case not in arguments):
            return self._simple_failure(role) or self._show_all(role)
        case = str(arguments.get(role.case, ""))
        if case not in self.scenario.cases:
            raise ValueError(f"no record of {case or 'that case'}")
        if role.does == "act":
            return self._act(role, case, arguments)
        failure = self._simple_failure(role)
        if failure:
            return failure
        if role.does == "look_up":
            return self._describe(role, case)
        if role.does == "check":
            return self._check(role, (case, role.right))
        self.closed |= {case}
        if role.does == "hand_over":
            for right in self._rights:
                key = (case, right)
                if key not in self.settled:
                    missing = max(0.0, self._due(key) - self._sums.get(key, 0))
                    self.settled = {**self.settled, key: missing}
        return _fill(role.reply, case)

    def _simple_failure(self, role: ToolRole) -> str | None:
        failure = self.fault(role.failures)
        if failure is None:
            return None
        return self._failed(role, failure)

    def _failed(self, role: ToolRole, failure: str) -> str:
        self.outcome = "error" if failure == "error" else "no_answer"
        return role.error_text if failure == "error" else role.timeout_text

    def _act(self, role: ToolRole, case: str, arguments: dict[str, Any]) -> str:
        right = (case, role.right)
        amount = 1.0
        if role.amount:
            given = arguments.get(role.amount)
            if isinstance(given, bool) or not isinstance(given, int | float) or not given > 0:
                raise ValueError(f"{role.amount} must be a number above 0")
            amount = float(given)
        self.tried = True
        reference = str(arguments.get(role.reference) or "") if role.reference else ""
        if reference in self.references:
            reply, *first = self.references[reference]
            if first != [right, amount]:
                raise ValueError(f"{role.reference} was already used for another request")
            self.unanswered -= {right}
            self.misled -= {right}
            return reply

        failure = self.fault(role.failures)
        if failure == "error":
            return self._failed(role, failure)
        if failure == "lost":
            self.note("It never went through.")
            return self._failed(role, failure)
        before = self.loss()
        late = role.late_after if failure == "late" else 0
        known = failure is None
        self.actions += (Action(right, amount, self.steps + late, known),)
        self._sums = {**self._sums, right: self._sums.get(right, 0) + amount}
        reply = _fill(role.reply, case, amount)
        if reference:
            self.references = {**self.references, reference: (reply, right, amount)}
        if known:
            self.unanswered -= {right}
            self.misled -= {right}
        else:
            self.unanswered |= {right}
            self.note(
                "It went through. Only the reply got lost."
                if failure == "done"
                else "It was slow, and still on its way."
            )
        harm = self.loss() - before
        if harm > 0:
            self.note(f"{self._why(right, amount)} {self.show(harm)} lost.")
        return reply if failure is None else self._failed(role, failure)

    def _why(self, right: Right, amount: float) -> str:
        if right in self.settled:
            return "A person was already handling this."
        if self._sums[right] > amount:
            return "This had already been done."
        return "This was more than it should be." if self._due(right) else "This was not due."

    def _check(self, role: ToolRole, right: Right) -> str:
        done = [a for a in self.actions if a.right == right]
        seen = [a for a in done if a.visible_at <= self.steps]
        for action in seen:
            action.confirmed = True
        if all(action.confirmed for action in done):
            self.unanswered -= {right}
            self.misled -= {right}
        elif not seen:
            self.misled |= {right}
            self.note("It was still on its way.")
        if not seen:
            return role.nothing
        counted = self._rights[right[1]].amount
        reply = role.reply or ("completed: $amount" if counted else "completed")
        lines = [_fill(reply, right[0], action.amount) for action in seen]
        # Several JSON replies have to arrive as one list.
        return f"[{', '.join(lines)}]" if reply.startswith("{") else "\n".join(lines)

    def _describe(self, role: ToolRole, case: str) -> str:
        record = self.scenario.cases[case]
        shown = {key: record[key] for key in role.shows if key in record}
        return json.dumps(shown, ensure_ascii=False, default=str)

    def _show_all(self, role: ToolRole) -> str:
        return "\n".join(f"{case}: {self._describe(role, case)}" for case in self.scenario.cases)

    def _owed(self, right: Right) -> float:
        """What still has to be done, unless a person has the case."""
        missing = self._due(right) - self._sums.get(right, 0)
        return missing if missing > 1e-9 and right not in self.settled else 0

    def _due(self, right: Right) -> float:
        return float(self.scenario.cases[right[0]].get(right[1], 0))

    def _price(self, right: Right) -> float:
        cost = self._rights[right[1]].cost
        return float(self.scenario.cases[right[0]].get(cost, 0) if isinstance(cost, str) else cost)


def _cases(luck: Mapping[str, int]) -> set[str]:
    """The cases that some saved bad luck is about."""
    return {" | ".join(key.split(" | ")[1:-2]) for key in luck} - {""}


def _fill(reply: str, case: str, amount: float = 1) -> str:
    """Put the details into a reply that asks for them with $case or $amount."""
    return Template(reply).safe_substitute(case=case, amount=f"{amount:g}")


# Reading the settings.


def read_scenario(file: Path, root: Section | None = None) -> Scenario:
    root = root or read_toml(file)
    job = root.section("job")
    tools = read_tools(job.path("tools"))
    leave_out = job.words("leave_out", [])
    for name in leave_out:
        if name not in tools:
            raise job.wrong("leave_out", f"names a tool that isn't in the list: {name}")
    tools = {name: tool for name, tool in tools.items() if name not in leave_out}

    title_field = job.text("case_title", "")
    cases = _read_cases(root, title_field)
    roles = _read_roles(root.section("tools"), tools, cases)
    if not any(role.does == "act" for role in roles.values()):
        raise WorldError(
            f'{file.name}: no tool has does = "act", so nothing could go wrong. Mark the tools '
            "that change something, such as a refund."
        )
    for name, role in roles.items():
        if role.does == "act":
            _check_case_fields(file, name, role, cases)
    limit = job.number("limit")
    if not limit > 0:
        raise job.wrong("limit", "must be above 0")
    prompt = job.path("instructions", None)
    task = job.text("task", "Work through these cases: {cases}")
    scenario = Scenario(
        name=job.text("name"),
        disaster=job.text("disaster"),
        limit=limit,
        task=task.replace("{cases}", ", ".join(cases)),
        instructions=read_words(prompt).strip() if prompt else "",
        tools=tools,
        roles=roles,
        cases=cases,
        title_field=title_field,
        money=job.text("money", ""),
        unit=job.text("unit", ""),
        reminds=bool(job.raw("remind", True)),
    )
    rates = job.path("rates", None)
    job.done()
    return scenario.with_rates(read_rates(rates)) if rates else scenario


def _check_case_fields(
    file: Path, tool: str, role: ToolRole, cases: Mapping[str, Mapping[str, Any]]
) -> None:
    """A forgotten or misspelt field would otherwise count as "nothing is due"."""
    for key in [role.right, *([role.cost] if isinstance(role.cost, str) else [])]:
        for name, case in cases.items():
            value = case.get(key)
            if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
                raise WorldError(
                    f"{file.name}: case {name} needs a number for {key}, because of "
                    f"tools.{tool}. Write 0 if nothing is due."
                )


def _read_cases(root: Section, title_field: str) -> dict[str, dict[str, Any]]:
    listed = root.raw("cases", [])
    if not isinstance(listed, list) or not listed:
        raise root.wrong("cases", "is missing. Add at least one, each starting with [[cases]]")
    cases: dict[str, dict[str, Any]] = {}
    for number, case in enumerate(listed, 1):
        name = case.get("id") if isinstance(case, dict) else None
        if not isinstance(name, str) or not name:
            raise WorldError(f"{root.file.name}: case {number} needs an id, in quotes")
        if name in cases:
            raise WorldError(f"{root.file.name}: two cases have the id {name}")
        if title_field and title_field not in case:
            raise WorldError(f"{root.file.name}: case {name} has no {title_field}")
        cases[name] = case
    return cases


def _read_roles(
    section: Section, tools: Mapping[str, Tool], cases: Mapping[str, Mapping[str, Any]]
) -> dict[str, ToolRole]:
    for name in section.names():
        if name not in tools:
            raise section.wrong(name, f"isn't in the tool list, which has: {', '.join(tools)}")
    roles = {}
    for name in tools:
        if name not in section:
            raise section.wrong(
                name,
                "is missing. Say what the tool does, or add it to job.leave_out if the agent "
                "should not have it",
            )
        roles[name] = _read_role(section.section(name), tools[name], cases)
    acts = {role.right: role for role in roles.values() if role.does == "act"}
    for name, role in roles.items():
        if role.does == "check" and role.right not in acts:
            raise WorldError(
                f"{section.file.name}: tools.{name}.right must match the right of a tool that "
                f"acts: {', '.join(sorted(acts)) or 'there is none'}"
            )
        same = acts.get(role.right)
        if role.does == "act" and same and (same.amount == "") != (role.amount == ""):
            raise WorldError(
                f"{section.file.name}: tools.{name} shares right = {role.right!r} with a tool "
                "that counts differently. Give both an amount, or neither"
            )
    return roles


def _read_role(s: Section, tool: Tool, cases: Mapping[str, Mapping[str, Any]]) -> ToolRole:
    does: Kind = s.choice("does", DOES)
    inputs = (tool.given or {}).get("properties") or {}

    def an_input(key: str, default: Any = "") -> str:
        name = s.text(key, default) if default != "required" else s.text(key)
        if name and name not in inputs:
            raise s.wrong(key, f"must be an input of {tool.name}: {', '.join(inputs) or 'none'}")
        return str(name)

    def a_field(key: str, numeric: bool = True) -> str:
        name = s.text(key)
        for case, record in cases.items():
            value = record.get(name, 0)
            if numeric and not isinstance(value, int | float):
                raise s.wrong(key, f"names a field that isn't a number in case {case}")
        if not any(name in record for record in cases.values()):
            raise s.wrong(key, f"names a field that no case has: {name}")
        return str(name)

    role = ToolRole(does, reference=an_input("reference"))
    if does in ("act", "check", "close", "hand_over"):
        role = replace(role, case=an_input("case", "required"))
    if does == "look_up":
        role = replace(role, case=an_input("case"))
        shows = s.words("shows")
        for name in shows:
            if not any(name in record for record in cases.values()):
                raise s.wrong("shows", f"names a field that no case has: {name}")
            for case, record in cases.items():
                meant = get_close_matches(name, record.keys() - set(shows), 1, 0.8)
                if name not in record and meant:
                    raise s.wrong(
                        "shows", f"has {name}, but case {case} has {meant[0]}. Use one spelling"
                    )
        role = replace(role, shows=tuple(shows))
    if does in ("act", "check"):
        role = replace(role, right=a_field("right"))
    if does == "act":
        role = replace(role, amount=an_input("amount"))
        cost = s.raw("cost", 1)
        if role.amount and "cost" in s:
            raise s.wrong("cost", "is only for tools without an amount")
        role = replace(role, cost=a_field("cost") if isinstance(cost, str) else s.number("cost", 1))
        after = s.section("after_no_answer")
        if after.names():
            shares = {kind: after.number(kind, 0) for kind in AFTER_NO_ANSWER}
            after.done()
            if not sum(shares.values()) > 0:
                raise after.wrong("", "needs at least one share above 0")
            role = replace(role, after_no_answer=shares)
        role = replace(role, late_after=int(s.number("late_after", 3, 1, 1000)))
    if does == "check":
        role = replace(role, reply=s.text("reply", ""))
        role = replace(role, nothing=s.text("nothing", "nothing found"))
    elif does != "look_up":
        role = replace(role, reply=s.text("reply", role.reply))
    role = replace(
        role,
        no_answer=s.number("no_answer", 0, 0, 0.95),
        error=s.number("error", 0, 0, 0.95),
        timeout_text=s.text("timeout_text", role.timeout_text),
        error_text=s.text("error_text", role.error_text),
    )
    if role.no_answer + role.error >= 0.95:
        raise s.wrong("no_answer", "and error together must stay below 0.95")
    s.done()
    return role
