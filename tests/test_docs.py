"""The guides name everything that the commands have, and none of their links leads nowhere."""

import argparse
import re
from collections import Counter
from pathlib import Path

import pytest

from forkodds import cli
from forkodds.words import GUIDES

ROOT = Path(__file__).parent.parent
PAGES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
ON_GITHUB = re.compile(re.escape(GUIDES.removesuffix("/blob/main/docs")) + r"/(?:blob|tree)/main/")
"""The README links like this, because PyPI shows it too."""


def commands() -> dict[str, argparse.ArgumentParser]:
    actions = cli._parser()._actions
    found = next(a for a in actions if isinstance(a, argparse._SubParsersAction))
    return dict(found.choices)


def names(command: argparse.ArgumentParser) -> set[str]:
    """Every option, and every argument that has no dashes."""
    known = (a for a in command._actions if a.dest != "help")
    return {name for action in known for name in action.option_strings or [action.dest]}


@pytest.mark.parametrize("name", commands())
def test_the_guide_has_every_option_and_no_other(name: str) -> None:
    text = (ROOT / "docs" / "COMMANDS.md").read_text(encoding="utf-8")
    _, found, section = text.partition(f"\n## forkodds {name}\n")
    assert found, f"COMMANDS.md has no section for forkodds {name}"
    rows = re.findall(r"^\| `([\w-]+)`", section.partition("\n## ")[0], re.MULTILINE)
    assert set(rows) == names(commands()[name])


def without_code(page: Path) -> str:
    return re.sub(r"^```.*?^```", "", page.read_text(encoding="utf-8"), flags=re.M | re.S)


def anchors(page: Path) -> set[str]:
    """The names that GitHub gives to the headings of a page."""
    found: set[str] = set()
    seen: Counter[str] = Counter()
    for heading in re.findall(r"^#+ +(.+?) *$", without_code(page), re.MULTILINE):
        shown = re.sub(r"\]\([^)]*\)", "]", heading).lower()
        name = re.sub(r"[^\w -]", "", shown).replace(" ", "-")
        found.add(f"{name}-{seen[name]}" if seen[name] else name)
        seen[name] += 1
    return found


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_every_link_leads_somewhere(page: Path) -> None:
    text = re.sub(r"`[^`\n]*`", "", without_code(page))
    broken = []
    for link in re.findall(r"\]\(([^)\s]+)\)", text):
        inside = ON_GITHUB.match(link)
        if re.match(r"[a-z]+:", link) and not inside:
            continue
        path, _, anchor = (link[inside.end() :] if inside else link).partition("#")
        target = (ROOT if inside else page.parent) / path if path else page
        if not target.exists() or (anchor and anchor not in anchors(target)):
            broken.append(link)
    assert not broken


def lines_on_the_website() -> list[str]:
    """Every line that the website gives people to copy."""
    files = [*(ROOT / "site" / "lib").glob("*.ts"), *(ROOT / "site").glob("components/**/*.tsx")]
    files += (ROOT / "site" / "app").glob("**/*.tsx")
    text = "\n".join(file.read_text(encoding="utf-8") for file in files)
    return sorted(set(re.findall(r'"(forkodds [a-z][^"]*)"', text)))


@pytest.mark.parametrize("line", lines_on_the_website())
def test_the_website_only_shows_commands_that_exist(line: str) -> None:
    cli._parser().parse_args(line.split()[1:])
