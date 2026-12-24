"""Reads a project's code, and points at the lines where an AI agent can do something twice.

Nothing is started, nothing is installed, and nothing leaves the computer.
"""

import codecs
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from forkodds.scan.code import File
from forkodds.scan.javascript import read_javascript
from forkodds.scan.python import read_python
from forkodds.scan.rules import RULES, Finding, Project, Tool, check, find_tools
from forkodds.world import WorldError

__all__ = ["RULES", "Finding", "Scan", "Tool", "scan"]

PYTHON = {".py"}
OTHERS = {".ipynb", ".vue", ".svelte", ".astro"}
"""Files with code inside that we can't read yet. We say so."""
JAVASCRIPT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
SKIPPED = {
    "node_modules", "site-packages", "dist", "build", "out", "vendor", "third_party", "coverage",
    "__pycache__", "tests", "test", "__tests__", "__mocks__", "fixtures", "migrations", "e2e",
}  # fmt: skip
TEST_FILE = re.compile(
    r"^test_|_test\.py$|^conftest\.py$|\.(?:test|spec|stories|min|d)\.[cm]?[jt]sx?$"
)
MOST_BYTES = 1_000_000


@dataclass(frozen=True)
class Scan:
    read: int
    """How many files."""
    unread: tuple[str, ...]
    """Files that couldn't be read, such as those with a mistake in them."""
    findings: tuple[Finding, ...]
    tools: tuple[Tool, ...]
    companies: frozenset[str]
    """Those that ForkOdds has a pretend version of, so that a test can show the rest."""
    allowed: int
    """How many findings somebody marked as fine."""
    partly: tuple[str, ...] = ()
    """Files of which we understood only a part."""

    @property
    def understood(self) -> bool:
        """Without it, "nothing to fix" would only mean that we read nothing."""
        return self.read > len(self.partly) or bool(self.findings)

    @property
    def to_fix(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.level == "fix"]

    @property
    def to_look_at(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.level == "look"]


def scan(place: Path) -> Scan:
    if not place.exists():
        raise WorldError(f"There is no folder or file {place}.")
    root = place if place.is_dir() else place.parent
    if place.is_file() and place.suffix.lower() not in PYTHON | JAVASCRIPT:
        raise WorldError(f"{place.name} is no Python or JavaScript file, so I can't read it.")
    here = Path.cwd()
    whole = Path(os.path.abspath(root))  # Not resolve(), which would leave a linked folder.
    if whole.is_relative_to(here):
        place = Path(os.path.abspath(place))
        root = here  # So that a click on a name in the terminal opens the file.
    files, unread = [], []
    for path in _code_in(place):
        name = path.relative_to(root).as_posix().encode(errors="replace").decode()
        if path.suffix.lower() in OTHERS:
            unread.append(name)
            continue
        try:
            if path.stat().st_size > MOST_BYTES:
                unread.append(name)
                continue
            text = _text(path.read_bytes())
            read = read_python if path.suffix.lower() in PYTHON else read_javascript
            files.append(read(name, text))
        except (OSError, SyntaxError, ValueError, RecursionError, MemoryError):
            unread.append(name)
    return judge(files, unread)


def _text(data: bytes) -> str:
    wide = data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    text = data.decode("utf-16" if wide else "utf-8-sig", errors="replace")
    if "\0" in text:
        raise ValueError("This is no text.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def judge(files: list[File], unread: list[str]) -> Scan:
    project = Project(files)
    found: dict[tuple[str, str, int], Finding] = {}
    allowed = set()
    for finding in check(project):
        place = (finding.rule, finding.file, finding.line)
        if finding.line in project.by_path[finding.file].fine:
            allowed.add(place)
        elif place not in found or (finding.level, found[place].level) == ("fix", "look"):
            found[place] = finding
    order = list(RULES)
    findings = sorted(found.values(), key=lambda f: (f.level, order.index(f.rule), f.file, f.line))
    tools = sorted(find_tools(project), key=lambda t: (t.state != "no key", t.file, t.line))
    uses = {library for file in files for library in file.uses}
    return Scan(
        len(files),
        tuple(unread),
        tuple(findings),
        tuple(tools),
        frozenset(uses & {"stripe", "razorpay"}),
        len(allowed),
        tuple(file.path for file in files if file.broken),
    )


def _code_in(place: Path) -> Iterator[Path]:
    """Every file with code, except tests, libraries and what other programs made."""
    if place.is_file():
        yield place
        return
    seen = set()
    for folder, inside, names in os.walk(place):
        real = os.path.realpath(folder)
        if real in seen:  # A link that leads back.
            inside.clear()
            continue
        seen.add(real)
        here = Path(folder)
        inside[:] = sorted(
            name
            for name in inside
            if name not in SKIPPED
            and not name.startswith(".")
            and not (here / name / "pyvenv.cfg").exists()
        )
        for name in sorted(names):
            path = here / name
            known = path.suffix.lower() in PYTHON | JAVASCRIPT | OTHERS
            if known and not TEST_FILE.search(name) and not path.is_symlink():
                yield path
