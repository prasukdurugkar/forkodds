"""Reads a project's code, and points at the lines where an AI agent can do something twice.

Nothing is started, nothing is installed, and nothing leaves the computer.
"""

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
    here = Path.cwd()
    if root.resolve().is_relative_to(here):
        place = place.resolve()
        root = here  # So that a click on a name in the terminal opens the file.
    files, unread = [], []
    for path in _code_in(place):
        name = path.relative_to(root).as_posix()
        try:
            if path.stat().st_size > MOST_BYTES:
                unread.append(name)
                continue
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            read = read_python if path.suffix in PYTHON else read_javascript
            files.append(read(name, text))
        except (OSError, SyntaxError, ValueError, RecursionError):
            unread.append(name)
    return judge(files, unread)


def judge(files: list[File], unread: list[str]) -> Scan:
    project = Project(files)
    found: dict[tuple[str, str, int], Finding] = {}
    allowed = set()
    for finding in check(project):
        place = (finding.rule, finding.file, finding.line)
        if project.by_path[finding.file].allowed(finding.line):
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
    )


def _code_in(place: Path) -> Iterator[Path]:
    """Every file with code, except tests, libraries and what other programs made."""
    if place.is_file():
        yield place
        return
    for folder, inside, names in os.walk(place):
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
            known = path.suffix in PYTHON | JAVASCRIPT and not TEST_FILE.search(name)
            if known and not path.is_symlink():
                yield path
