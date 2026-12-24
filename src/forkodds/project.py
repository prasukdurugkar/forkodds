"""Reads a company's settings file: which agent to test, in which world, and how hard."""

import os
import shlex
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from difflib import get_close_matches
from functools import partial
from pathlib import Path
from typing import Any, Literal

from forkodds.agent import AgentProcess, Model
from forkodds.files import load_agent, load_function, load_world
from forkodds.guard.rules import Rules, rules_from
from forkodds.models import PRETEND, connect
from forkodds.models.chat import FunctionModel
from forkodds.models.prices import Prices
from forkodds.scenario import ScenarioWorld, read_scenario
from forkodds.settings import Section, read_odds, read_toml
from forkodds.study import Plan
from forkodds.world import World, WorldError
from forkodds.worlds import COMPANIES
from forkodds.worlds.payments import PaymentCompany
from forkodds.worlds.payments.robot import careless
from forkodds.worlds.payments.shop import read_shop
from forkodds.worlds.support import DESKS, Desk
from forkodds.worlds.support.robot import careless_desk
from forkodds.worlds.support.settings import read_store

SETTINGS = "forkodds.toml"
DEFAULT_AI = "claude-haiku-5-5"
DEFAULT_DOLLARS = 1.0
SHORTEST_ANSWER = 8


NO_ANSWER = 0.25
STRESS = (
    "This was a stress test: 1 in 4 of the calls that change something got no answer, and all of "
    "those went through late. Real life is kinder, so the real odds are lower."
)


@dataclass(frozen=True)
class TestSettings:
    """How hard to test. Each has a command line option with the same name."""

    __test__ = False  # Not a test, whatever pytest thinks of the name.

    runs: int = 100
    forks: int = 100
    repeats: int = 10
    at_most: float | None = None
    seed: int = 1
    workers: int | None = None
    """Runs at the same time. None lets ``Project.workers`` choose."""
    max_dollars: float | None = None
    max_tokens: float | None = None
    most_undone: float = 0.1
    """How many runs may leave work undone in a test that passes."""
    runs_a_day: int = 100
    failure_runs: int = 10
    """How often each saved failure is played again."""

    @property
    def plan(self) -> Plan:
        return Plan(self.runs, self.forks, self.repeats, self.at_most, self.most_undone)

    def limit(self, unit: str) -> float:
        """The spending limit in the AI's own unit. A limit that can't be kept is refused."""
        if self.max_dollars is not None and unit != "$":
            raise WorldError(
                "ForkOdds doesn't know what this AI costs, so it can't keep max_dollars. "
                "Leave it out."
                if unit == "replies"
                else "max_dollars needs known prices. Use max_tokens, or give the prices in "
                f"[agent] prices of {SETTINGS}."
            )
        if self.max_tokens is not None and unit != "tokens":
            raise WorldError("max_tokens only works for an AI whose tokens are counted.")
        limit = {"$": self.max_dollars or DEFAULT_DOLLARS, "tokens": self.max_tokens}.get(unit)
        return float("inf") if limit is None else float(limit)


@dataclass(frozen=True)
class AgentSettings:
    kind: Literal["ai", "start", "webhook", "function"] = "ai"
    target: str = DEFAULT_AI
    """The AI's name, the command, the address or the function."""
    command: tuple[str, ...] = ()
    """The command, when it was given in parts."""
    name: str = ""
    url: str | None = None
    effort: str = "low"
    temperature: float = 0.7
    folder: Path = Path()
    environment: Mapping[str, str] = field(default_factory=dict)
    patience: float = 120
    own_tools: tuple[str, ...] = ()
    """Tools that the agent answers itself."""
    own_answers: tuple[str, ...] = ()
    """Parts of what the agent says when it refuses a tool call itself."""
    max_turns: int = 80
    openai_url: str = "https://api.openai.com/v1"
    anthropic_url: str = "https://api.anthropic.com"
    prices: tuple[float, float, float | None] | None = None
    address: str = ""
    """How the agent reaches this computer, when it runs somewhere else."""


@dataclass(frozen=True)
class Project:
    make_world: Callable[[], World]
    agent: AgentSettings = AgentSettings()
    test: TestSettings = TestSettings()
    folder: Path = Path()
    name: str = ""
    team: str = ""
    """The address of the team's dashboard."""
    guard: Rules | None = None
    """Test the agent together with our guard, which has these rules."""

    @property
    def workers(self) -> int:
        """How many runs go on at the same time, unless the settings say it.

        A run mostly waits for its AI. Each agent that is a program also needs some of this
        computer. An AI or an agent that runs on somebody's own server gets fewer.
        """
        agent = self.agent
        if self.test.workers:
            return self.test.workers
        if agent.kind == "ai" and agent.target.startswith("claude") and not agent.url:
            return 16
        if agent.kind == "start" and all(
            url.startswith("https://") for url in (agent.openai_url, agent.anthropic_url)
        ):
            return min(max(4, os.cpu_count() or 4), 12)
        return 4


def under_stress(make_world: Callable[[], World]) -> Callable[[], World]:
    """The same job on much worse days, so that a few runs already show how the agent copes."""
    world = make_world()
    if not isinstance(world, PaymentCompany):
        raise WorldError("Only the ready-made payment, order and booking jobs have a stress test.")
    late = {"done": 0, "late": 1, "lost": 0}
    shop = replace(world.shop, no_answer=NO_ANSWER, after_no_answer=late)
    if isinstance(make_world, partial):
        return partial(make_world.func, shop, *make_world.args[1:])
    return partial(type(world), shop)


def read_project(file: Path) -> Project:
    root = read_toml(file)
    root.only(
        "job",
        "agent",
        "test",
        "team",
        "tools",
        "cases",
        "payments",
        "guard",
        "support",
        "orders",
        "tickets",
    )
    job = root.section("job")
    make_world: Callable[[], World]
    if job.text("world", None) in COMPANIES:
        company = COMPANIES[job.text("world")]
        if "support" in root and company.name not in DESKS:
            raise root.wrong("support", f"only works with world = {' or '.join(DESKS)}")
        store = read_store(root, company.name) if "support" in root else None
        if store is None and ("tickets" in root or "orders" in root):
            raise root.wrong("support", "is missing. Tickets and orders need a [support] section")
        shop = read_shop(root, job, company)
        make_world = partial(DESKS[company.name], shop, store) if store else partial(company, shop)
        example = make_world()
        name = example.title
        if example.limit > (most := example.most_harm()):
            raise job.wrong("limit", f"can never be reached: no run can harm more than {most:g}")
    elif "world" in job:
        if ".py" not in (given := job.text("world")):
            meant = get_close_matches(given, COMPANIES, 1)
            hint = f'Did you mean "{meant[0]}"? It' if meant else "It"
            known = ", ".join(COMPANIES)
            raise job.wrong("world", f'is "{given}". {hint} can be {known}, or a file: my_world.py')
        path, _, wanted = given.rpartition(".py")
        make_world = load_world(f"{file.parent / (path + '.py')}{wanted}")
        name = job.text("name", make_world().title)
        job.done()
    else:
        scenario = read_scenario(file, root)
        name = scenario.name
        make_world = _scenario_maker(scenario)
    agent = _read_agent(root.section("agent"), file.parent)
    for tool in agent.own_tools:
        if tool in make_world().acts():
            raise root.section("agent").wrong(
                "own_tools",
                f"names {tool}, which changes something. If the agent sometimes refuses it by "
                "itself, use own_answers instead",
            )
    test = _read_test(root.section("test"))
    team = root.section("team")
    address = team.text("url", "")
    team.done()
    guard = _read_guard(root, make_world(), agent) if "guard" in root else None
    root.done()
    return Project(make_world, agent, test, file.parent, name, address, guard)


def _read_guard(root: Section, world: World, agent: AgentSettings) -> Rules:
    s = root.section("guard")
    rules = rules_from(s)
    if not isinstance(world, PaymentCompany) or world.name != rules.company:
        raise s.wrong("company", f'needs world = "{rules.company}" under [job]')
    if agent.kind == "ai":
        raise s.wrong("", "needs your own agent, under [agent]. The guard answers web requests")
    return rules


def _scenario_maker(scenario: Any) -> Callable[[], World]:
    return lambda: ScenarioWorld(scenario)


def _read_agent(s: Section, folder: Path) -> AgentSettings:
    given = [kind for kind in ("ai", "start", "webhook", "function") if kind in s]
    if len(given) > 1:
        raise s.wrong(given[1], f"can't be used together with {given[0]}")
    settings = AgentSettings(folder=folder)
    kind: Any = given[0] if given else "ai"
    if kind == "start" and isinstance(s.raw("start"), list):
        settings = replace(settings, command=tuple(s.words("start")))
        target = " ".join(settings.command)
    else:
        target = s.text(kind, DEFAULT_AI)
    settings = replace(settings, kind=kind, target=target, name=s.text("name", ""))
    settings = replace(settings, max_turns=int(s.number("max_replies", 80, 1, 10_000)))
    if kind == "ai":
        settings = replace(
            settings,
            url=s.text("url", None),
            effort=s.text("effort", "low"),
            temperature=s.number("temperature", 0.7, 0, 2),
        )
        if "prices" in s:
            if not settings.url:
                raise s.wrong("prices", "is only for an AI at another address. Give its url too")
            settings = replace(settings, prices=_read_prices(s))
    else:
        environment = s.section("environment")
        values = {name: environment.text(name) for name in environment.names()}
        where = folder / s.text("folder", ".")
        if not where.is_dir():
            raise s.wrong("folder", f"doesn't exist: {where}")
        settings = replace(
            settings,
            environment=values,
            folder=where,
            patience=s.number("patience", 120, 1, 86_400),
            own_tools=tuple(s.words("own_tools", [])),
            own_answers=_own_answers(s),
            openai_url=s.text("openai_url", settings.openai_url),
            anthropic_url=s.text("anthropic_url", settings.anthropic_url),
            address=s.text("forkodds_address", ""),
            prices=_read_prices(s),
        )
    s.done()
    return settings


def _own_answers(s: Section) -> tuple[str, ...]:
    answers = tuple(s.words("own_answers", []))
    if short := [text for text in answers if len(text.strip()) < SHORTEST_ANSWER]:
        # A real system says "ok" too, and its answers must not be taken for the agent's own.
        raise s.wrong("own_answers", f'needs longer texts than "{short[0]}"')
    return answers


def _read_prices(s: Section) -> tuple[float, float, float | None] | None:
    if "prices" not in s:
        return None
    if isinstance(s.raw("prices"), str):
        from forkodds.models.claude import PRICES

        price = PRICES.get(s.text("prices"))
        if price is None:
            raise s.wrong("prices", f"must be a table, or one of: {', '.join(PRICES)}")
        return price.read, price.write, price.cached
    table = s.section("prices")
    prices = (table.number("read"), table.number("write"), table.number("cached", None))
    table.done()
    return prices


def _read_test(s: Section) -> TestSettings:
    usual = TestSettings()
    at_most = s.raw("at_most", None)
    if at_most is not None:
        try:
            at_most = read_odds(str(at_most))
        except ValueError as problem:
            raise s.wrong("at_most", str(problem)) from None
    workers = s.number("workers", None, 1, 1000)
    settings = TestSettings(
        runs=int(s.number("runs", usual.runs, 1, 1_000_000)),
        forks=int(s.number("forks", usual.forks, 10, 1_000_000)),
        repeats=int(s.number("repeats", usual.repeats, 0, 1000)),
        at_most=at_most,
        seed=int(s.number("seed", usual.seed)),
        workers=None if workers is None else int(workers),
        max_dollars=s.number("max_dollars", None, 0.0001),
        max_tokens=s.number("max_tokens", None, 1),
        most_undone=s.number("most_undone", usual.most_undone, 0, 1),
        runs_a_day=int(s.number("runs_a_day", usual.runs_a_day, 1)),
        failure_runs=int(s.number("failure_runs", usual.failure_runs, 1, 10_000)),
    )
    s.done()
    try:
        _ = settings.plan
    except ValueError as problem:
        raise WorldError(f"{s.file.name}: test: {problem}") from None
    return settings


@contextmanager
def open_agent(project: Project, instructions: str | None = None) -> Iterator[AgentProcess]:
    """Connect to the agent. The spending limit is already set."""
    agent, test = project.agent, project.test
    prices = Prices(*agent.prices) if agent.prices else None
    if agent.kind == "ai":
        if ".py" in agent.target:
            model: Model = load_agent(str(project.folder / agent.target))
            yield _process(project, model, instructions)
            return
        example = project.make_world()
        if agent.target == PRETEND and isinstance(example, PaymentCompany):
            pretend = careless_desk(example) if isinstance(example, Desk) else careless(example)
            yield _process(project, pretend, None)
            return
        with connect(agent.target, agent.url, agent.effort, agent.temperature, prices) as model:
            yield _process(project, model, instructions)
        return
    if instructions is not None:
        raise WorldError(
            "Your agent has its own instructions, so ForkOdds can't replace them. Change them "
            "where your agent keeps them."
        )
    from forkodds.gateway import Gateway
    from forkodds.live import (
        CommandAgent,
        FunctionAgent,
        HttpUpstream,
        Launcher,
        LiveProcess,
        WebhookAgent,
    )

    launcher: Launcher
    if agent.kind == "start":
        split = shlex.split(agent.target, posix=os.name != "nt")
        command = agent.command or [part.strip("\"'") for part in split]
        launcher = CommandAgent(command, agent.folder, agent.environment)
    elif agent.kind == "webhook":
        launcher = WebhookAgent(agent.target, os.environ.get("FORKODDS_WEBHOOK_SECRET"))
    else:
        function = load_function(str(project.folder / agent.target))
        launcher = FunctionAgent(Path(agent.target).name, function)
    upstream = HttpUpstream(agent.openai_url, agent.anthropic_url, prices)
    # Only listens to other computers when the settings say that the agent runs on one.
    gateway = Gateway("0.0.0.0" if agent.address else "127.0.0.1", _port(agent), agent.address)
    try:
        yield LiveProcess(
            project.make_world,
            launcher,
            upstream,
            gateway,
            agent.name,
            agent.max_turns,
            test.limit(upstream.unit),
            agent.patience,
            agent.own_tools,
            agent.own_answers,
            project.guard,
        )
    finally:
        gateway.close()


def _port(agent: AgentSettings) -> int:
    last = agent.address.rstrip("/").rpartition(":")[2]
    return int(last) if last.isdigit() else 0


def _process(project: Project, model: Model, instructions: str | None) -> AgentProcess:
    limit = project.test.limit(model.unit)
    process = AgentProcess(project.make_world, model, instructions, project.agent.max_turns, limit)
    own = isinstance(model, FunctionModel)
    if not process.instructions and not own and isinstance(process.example, ScenarioWorld):
        raise WorldError(
            "[job] instructions is missing. Name a text file with your AI's instructions."
        )
    return process
