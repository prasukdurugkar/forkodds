"""Finds out how to test an agent, by reading its code. Nothing is started here.

An agent that still talks to the real Stripe or Razorpay could move real money in a test. So this
says what has to change first, and gives the agent made-up keys.
"""

import ast
import json
import os
import re
import shutil
import subprocess
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from forkodds.live import CLAUDE_KEY, SERVER_KEY, find_python
from forkodds.models import PRETEND
from forkodds.models.claude import PRICES
from forkodds.project import SETTINGS, AgentSettings, read_project
from forkodds.scan import scan
from forkodds.wizard import write_payment_settings
from forkodds.words import GUIDES
from forkodds.world import WorldError
from forkodds.worlds import PAYMENTS

STARTS = {".py": "python", ".js": "node", ".mjs": "node", ".cjs": "node", ".ts": "npx tsx"}
SKIPPED = {"node_modules", "site-packages", "dist", "build", "__pycache__", "tests", "test"}
MOST_FILES = 300
MOST_BYTES = 400_000
EXAMPLES = (Path(__file__).parent / "examples", Path(__file__).parents[2] / "examples")
"""In the installed package, and in a copy of the repository."""
EXAMPLE = "forkodds-example"
READY_AGENTS = {
    "stripe": "stripe_agent",
    "razorpay": "razorpay_agent",
    "langgraph": "langgraph_agent",
    "openai-agents": "openai_agents",
    "vercel-ai": "vercel_ai",
}
"""Small agents that work, by what they are made with."""

READS_SETTING = re.compile(
    r"""environ(?:\.get)?\s*[\[(]\s*["'](\w+)|getenv\(\s*["'](\w+)|"""
    r"""process\.env(?:\.(\w+)|\[\s*["'](\w+))"""
)
USES_AI = re.compile(
    r"anthropic|openai|claude|langchain|litellm|pydantic_ai|from agents import", re.IGNORECASE
)
REAL_KEY = re.compile(r"\b(?:[sr]k|rzp)_live_\w+")
READS_TASK = re.compile(r"stdin|\binput\(|FORKODDS_TASK|argv|argparse")
ADDRESS = re.compile(r"BASE|URL|HOST|ENDPOINT|PORT$")
OWN_ADDRESS = re.compile(r"WEBHOOK|CALLBACK|REDIRECT|RETURN|SUCCESS|CANCEL")
"""Addresses of the agent's own site, which the payment company calls. Not the other way round."""
PACKAGES = {"dotenv": "python-dotenv", "yaml": "PyYAML", "PIL": "pillow", "bs4": "beautifulsoup4"}
PACKAGES |= {"agents": "openai-agents"}
"""Imports that pip knows by another name."""

CHANGE = {
    ("stripe", ".py"): 'stripe.api_base = os.environ.get("STRIPE_API_BASE", stripe.api_base)',
    ("razorpay", ".py"): """\
client = razorpay.Client(
    auth=(os.environ["RAZORPAY_KEY_ID"], os.environ["RAZORPAY_KEY_SECRET"]),
    base_url=os.environ.get("RAZORPAY_API_BASE", "https://api.razorpay.com"),
)""",
    ("stripe", ".js"): """\
const address = process.env.STRIPE_HOST
  ? { host: process.env.STRIPE_HOST, port: process.env.STRIPE_PORT, protocol: "http" }
  : {};
const stripe = new Stripe(process.env.STRIPE_API_KEY, address);""",
}
"""The one change an agent needs, so that a test can give it another address."""


@dataclass(frozen=True)
class Problem:
    title: str
    text: str
    code: str = ""
    blocks: bool = True
    """The test can't start before this is solved."""


NO_KEY = Problem(
    "Your AI key is missing",
    "The agent's AI is real, so it needs your key. Never paste it into this page. Stop ForkOdds "
    "with Ctrl+C, run this in the terminal and paste the key there"
    + (" with a right-click" if os.name == "nt" else "")
    + ". Then open a new terminal and start ForkOdds again.",
    "[Environment]::SetEnvironmentVariable('FORKODDS_CLAUDE_KEY', "
    "[Net.NetworkCredential]::new('', (Read-Host 'Paste your key' -AsSecureString)).Password, "
    "'User')"
    if os.name == "nt"
    else "read -rs FORKODDS_CLAUDE_KEY && export FORKODDS_CLAUDE_KEY && forkodds serve",
)


NO_OPENAI_KEY = replace(NO_KEY, code=NO_KEY.code.replace(CLAUDE_KEY, SERVER_KEY))


@dataclass(frozen=True)
class Agent:
    """An agent that was found in a folder."""

    folder: str
    start: str
    title: str


@dataclass(frozen=True)
class Found:
    folder: str
    start: str
    company: str = ""
    model: str = ""
    """The AI, when its price is known. A spending limit in dollars needs that."""
    environment: Mapping[str, str] = field(default_factory=dict)
    """Settings for the agent during a test: the pretend address, and made-up keys."""
    has_settings: bool = False
    problems: Sequence[Problem] = ()
    agents: Sequence[Agent] = ()
    """Others that could be tested instead."""

    @property
    def ready(self) -> bool:
        return bool(self.start or self.has_settings) and not any(p.blocks for p in self.problems)


def look(folder: Path, start: str = "", company: str = "", has_key: bool = True) -> Found:
    """Read the code in a folder, and say what is still missing for a test."""
    if not folder.is_dir():
        raise WorldError(f"There is no folder {folder}.")
    folder = folder.resolve()
    agents = list(find_agents(folder))
    settings = (folder / SETTINGS).is_file()
    if not start and not settings:
        if len(agents) != 1:
            return Found(str(folder), "", agents=agents)
        folder, start = Path(agents[0].folder), agents[0].start
        settings = (folder / SETTINGS).is_file()
    found = Found(str(folder), start, company, has_settings=settings, agents=agents)
    if settings:
        project = read_project(folder / SETTINGS)
        world = project.make_world()
        known = (name for name, kind in PAYMENTS.items() if isinstance(world, kind))
        agent = project.agent
        # Without a program of its own, ForkOdds asks the AI itself.
        start = "" if agent.kind == "ai" else agent.target
        found = replace(found, start=start, company=next(known, ""))
        if agent.kind == "ai" and _needs_claude_key(agent):
            return replace(found, problems=[NO_KEY])
    code = "\n".join(_read(path) for path in _sources(folder))
    problems = [*_dangers(code, folder), *_repeats(folder)]
    if not has_key and USES_AI.search(code):
        claude = re.search(r"anthropic|claude", code, re.IGNORECASE)
        problems.append(NO_KEY if claude else NO_OPENAI_KEY)
    if settings:
        problems += _missing(_file(folder, found.start), found.start)
        return replace(found, problems=problems)
    if not company:
        used = [name for name in PAYMENTS if re.search(rf"\b{name}\b", code, re.IGNORECASE)]
        company = used[0] if len(used) == 1 else ""
    if not company:
        problems.append(
            Problem(
                "Which payment company does it use?",
                "I couldn't tell from the code. Choose Stripe or Razorpay. If your agent uses "
                f"something else, describe its tools in a file: {GUIDES}/AGENTS.md",
            )
        )
        return replace(found, problems=problems)
    environment = _environment(code, folder, company)
    file = _file(folder, start)
    problems += _setup(code, folder, start, file, company, environment)
    model = next((name for name in PRICES if name in code), "")
    return replace(found, company=company, model=model, environment=environment, problems=problems)


def _needs_claude_key(agent: AgentSettings) -> bool:
    free = agent.target == PRETEND or ".py" in agent.target or agent.url
    return not free and not os.environ.get(CLAUDE_KEY)


def find_agents(folder: Path) -> Iterator[Agent]:
    """Programs that use both an AI and a payment company."""
    for path in _sources(folder):
        code = _read(path)
        paid = [name for name in PAYMENTS if re.search(rf"\b{name}\b", code, re.IGNORECASE)]
        if paid and USES_AI.search(code) and path.suffix in STARTS:
            name = f'"{path.name}"' if " " in path.name else path.name
            start = f"{STARTS[path.suffix]} {name}"
            yield Agent(str(path.parent), start, path.relative_to(folder).as_posix())


def save_settings(found: Found) -> Path:
    """Write forkodds.toml next to the agent, so that the test also works in a terminal."""
    file = Path(found.folder) / SETTINGS
    lines = [f"start = {_quote(found.start)}"]
    if found.model:
        lines.append(f"prices = {_quote(found.model)}  # so that max_dollars works")
    lines += ["", "[agent.environment]"]
    lines += [f"{name} = {_quote(value)}" for name, value in found.environment.items()]
    write_payment_settings(file, found.company, lines)
    return file


def make_example(folder: Path, name: str, settings: bool = False) -> Path:
    """Copy a small agent that works, for people who don't have one yet.

    With ``settings`` it gets its forkodds.toml too. The page writes its own.
    """
    inside = READY_AGENTS.get(name, name)
    source = next((place / inside for place in EXAMPLES if (place / inside).is_dir()), None)
    if source is None:
        raise WorldError(f"This copy of ForkOdds has no example for {name}.")
    target = folder / f"{EXAMPLE}-{name}"
    if not target.exists():
        target.mkdir(parents=True)
        for file in source.iterdir():
            if file.is_file() and (settings or file.name != SETTINGS):
                shutil.copy(file, target / file.name)
    return target


def _sources(folder: Path) -> Iterator[Path]:
    """The code in a folder and the folders right inside it."""
    places = [folder]
    for inside in sorted(folder.iterdir()):
        if inside.is_dir() and inside.name not in SKIPPED and not inside.name.startswith("."):
            if (inside / "pyvenv.cfg").exists():
                continue
            places.append(inside)
    count = 0
    for place in places:
        try:
            files = sorted(place.iterdir())
        except OSError:
            continue
        for path in files:
            if path.suffix in STARTS and path.is_file() and path.stat().st_size < MOST_BYTES:
                count += 1
                if count > MOST_FILES:
                    return
                yield path


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _file(folder: Path, start: str) -> Path | None:
    """The program that a command starts."""
    word: tuple[str, str]
    for word in re.findall(r'"([^"]+)"|(\S+)', start):
        path = folder.joinpath(word[0] or word[1])
        if path.suffix in STARTS and path.is_file():
            return path
    return None


def _dangers(code: str, folder: Path) -> Iterator[Problem]:
    if REAL_KEY.search(code):
        yield Problem(
            "A real payment key is written in the code",
            "A test could move real money with it. Take the key out of the code, and read it from "
            "the environment instead. If the code is shared with anyone, replace the key too.",
            'os.environ["STRIPE_API_KEY"]',
        )
    if REAL_KEY.search(_dotenv(folder)):
        overrides = re.search(r"override\s*[=:]\s*[Tt]rue", code)
        yield Problem(
            "Your .env file holds a real payment key",
            "Your code loads it with override, so it would win over the made-up key of the test. "
            "Take override out."
            if overrides
            else "In a test, your agent gets a made-up key instead of it.",
            blocks=bool(overrides),
        )


def _repeats(folder: Path) -> Iterator[Problem]:
    """What happens twice without the AI knowing. The test shows how often."""
    for finding in scan(folder).findings:
        if finding.rule in ("sent-again", "before-a-pause"):
            text = f"{finding.text} It is in {finding.file}, line {finding.line}. {finding.fix}"
            yield Problem(finding.title, text, finding.code, blocks=False)


def _dotenv(folder: Path) -> str:
    file = folder / ".env"
    return _read(file) if file.is_file() and file.stat().st_size < MOST_BYTES else ""


def _environment(code: str, folder: Path, company: str) -> dict[str, str]:
    """A pretend value for every payment setting that the agent reads."""
    names = {name for match in READS_SETTING.finditer(code) for name in match.groups() if name}
    names |= set(re.findall(r"^\s*(?:export\s+)?(\w+)\s*=", _dotenv(folder), re.MULTILINE))
    prefix = "rzp_test" if company == "razorpay" else "sk_test"
    values = {}
    for name in sorted(names):
        if company.upper() not in name.upper() and "PAYMENT" not in name.upper():
            continue
        if ADDRESS.search(name.upper()) and OWN_ADDRESS.search(name.upper()):
            continue
        if name.upper().endswith("PORT"):
            values[name] = "{api_port}"
        elif name.upper().endswith("HOST"):
            values[name] = "{api_host}"
        elif ADDRESS.search(name.upper()):
            values[name] = "{api_url}"
        else:
            # Some libraries take only a host. ForkOdds then knows the run by its key.
            values[name] = f"{prefix}_{{api_token}}"
    return values


def _setup(
    code: str,
    folder: Path,
    start: str,
    file: Path | None,
    company: str,
    environment: Mapping[str, str],
) -> Iterator[Problem]:
    name = PAYMENTS[company].__name__
    if file is None:
        yield Problem(
            "I can't find the program in that command",
            f"“{start}” doesn't name a file in {folder}. Write it as you would type it in a "
            "terminal in that folder, such as: python agent.py",
        )
        return
    if not any("{api_url}" in value or "{api_host}" in value for value in environment.values()):
        kind = ".py" if file.suffix == ".py" else ".js"
        change = CHANGE.get((company, kind), "")
        yield Problem(
            f"Let the test change the address of {name}",
            f"Your agent always calls the real {name}. Put this in the code, "
            f"{'below the imports' if change.startswith('stripe.') else 'where it connects'}. "
            "Outside a test it works as before."
            if change
            else f"Your agent always calls the real {name}, and its library for this language has "
            f"no setting for the address. See {GUIDES}/PAYMENTS.md",
            change,
        )
    yield from _missing(file, start)
    if "{task}" not in start and not READS_TASK.search(code):
        yield Problem(
            "How does your agent get its work?",
            "ForkOdds writes the task to standard input, and starts the agent once for each "
            "test day. I didn't see the code read it, so it may not know what to do.",
            "task = sys.stdin.read()",
            blocks=False,
        )


def _missing(file: Path | None, start: str) -> Iterator[Problem]:
    if file and file.suffix == ".py" and (missing := _not_installed(file, start)):
        names = " ".join(PACKAGES.get(name, name) for name in missing)
        yield Problem(
            f"Not installed: {', '.join(missing)}",
            "Your agent needs this, in the same Python that starts it.",
            f"{_pip(start, file.parent)} install {names}",
        )


def _python(start: str, folder: Path) -> str:
    first = start.split()[0] if start.split() else ""
    return find_python(folder) if first in ("python", "python3", "py") else first


def _pip(start: str, folder: Path) -> str:
    """The pip of the Python that starts the agent, which may not be the one in the terminal."""
    python, usual = _python(start, folder), shutil.which("python")
    if usual and Path(usual).resolve() == Path(python).resolve():
        return "python -m pip"
    return f'{"& " if os.name == "nt" else ""}"{python}" -m pip'


def _not_installed(file: Path, start: str) -> list[str]:
    """What the program imports, but its Python doesn't have. Nothing is imported to find out."""
    try:
        body = ast.parse(_read(file)).body
    except (SyntaxError, ValueError):
        return []  # It will say so itself when it is started.
    names = [a.name for line in body if isinstance(line, ast.Import) for a in line.names]
    names += [
        line.module
        for line in body
        if isinstance(line, ast.ImportFrom) and line.module and not line.level
    ]
    own = {path.stem for path in file.parent.iterdir()}
    used = sorted({name.split(".")[0] for name in names} - own)
    ask = (
        "import importlib.util, json, sys; "
        "print(json.dumps([n for n in sys.argv[1:] if importlib.util.find_spec(n) is None]))"
    )
    try:
        answer = subprocess.run(
            [_python(start, file.parent), "-I", "-c", ask, *used],
            capture_output=True,
            text=True,
            timeout=20,
        )
        return [str(name) for name in json.loads(answer.stdout)]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def _quote(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)
