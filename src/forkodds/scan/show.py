"""The result of a scan as text, as Markdown for a pull request, and for other programs."""

import json
import textwrap
from collections.abc import Iterator
from importlib.metadata import PackageNotFoundError, version
from typing import Any
from urllib.parse import quote

from forkodds.scan import RULES, Finding, Scan
from forkodds.words import GUIDES

GUIDE = f"{GUIDES}/SCAN.md"
NOT_PROVEN = (
    "That doesn't prove that your agent is safe: a scan only sees mistakes that show in the code."
)


def count(number: int, one: str, many: str = "") -> str:
    return f"{number:,} {one if number == 1 else many or one + 's'}"


def headline(scan: Scan) -> str:
    if scan.to_fix:
        return f"{len(scan.to_fix)} to fix."
    if scan.findings:
        return f"Nothing is surely wrong. {len(scan.findings)} worth a look."
    return "Nothing to fix."


def as_text(scan: Scan, everything: bool = False, width: int = 88) -> str:
    return "\n".join(_lines(scan, everything, width))


def _lines(scan: Scan, everything: bool, width: int) -> Iterator[str]:
    yield f"Read {count(scan.read, 'file')}. Nothing was started, and nothing left this computer."
    if scan.unread:
        names = ", ".join(scan.unread[:3]) + (", …" if len(scan.unread) > 3 else "")
        yield f"Couldn't read {count(len(scan.unread), 'file')}: {names}"
    if scan.partly:
        names = ", ".join(scan.partly[:3]) + (", …" if len(scan.partly) > 3 else "")
        yield f"Understood only a part of {count(len(scan.partly), 'file')}: {names}"
    yield ""
    yield headline(scan)
    shown = scan.findings if everything or not scan.to_fix else scan.to_fix
    for number, finding in enumerate(shown, 1):
        look = "Worth a look: " if finding.level == "look" else ""
        yield ""
        yield f"{number}. {look}{finding.title}"
        yield f"   {finding.file}:{finding.line}  ({finding.rule})"
        yield from _wrap(finding.text, width)
        yield from _wrap(f"Fix: {finding.fix}", width)
        if finding.code:
            yield f"      {finding.code}"
    if len(shown) < len(scan.findings):
        yield ""
        are = "is" if len(scan.to_look_at) == 1 else "are"
        yield f"{len(scan.to_look_at)} more {are} worth a look. To see them, add --all"
    if scan.allowed:
        yield f"{count(scan.allowed, 'line is', 'lines are')} marked with “forkodds: ok”."
    if scan.tools:
        yield ""
        yield "What your AI can change:"
        rows = [(tool.name, tool.does, tool.state) for tool in scan.tools]
        most = 25 if not everything else len(rows)
        first, second = (min(36, max(len(row[i]) for row in rows[:most])) for i in (0, 1))
        for name, does, state in rows[:most]:
            yield f"   {name:<{first}}  {does:<{second}}  {state}"
        if len(rows) > most:
            yield f"   and {len(rows) - most} more"
    yield ""
    if scan.findings:
        yield f"How to fix each one: {GUIDE}"
    else:
        yield NOT_PROVEN
    if scan.companies:
        yield f"How often does it really go wrong? {_test(scan)}"


def _test(scan: Scan) -> str:
    company = sorted(scan.companies)[0]
    return f"forkodds init --for {company}, then forkodds test"


def _wrap(text: str, width: int) -> list[str]:
    return textwrap.wrap(text, width, initial_indent="   ", subsequent_indent="   ")


def as_markdown(scan: Scan) -> str:
    """For the summary of a pull request."""
    lines = [f"### ForkOdds scan: {headline(scan)}", ""]
    lines.append(f"{count(scan.read, 'file')} read. Nothing was started.")
    if scan.unread:
        names = ", ".join(_safe(name) for name in scan.unread[:10])
        lines += ["", f"**Couldn't read {count(len(scan.unread), 'file')}:** {names}"]
    if scan.partly:
        names = ", ".join(_safe(name) for name in scan.partly[:10])
        lines += ["", f"**Understood only a part of {count(len(scan.partly), 'file')}:** {names}"]
    if scan.allowed:
        lines += ["", f"{count(scan.allowed, 'line is', 'lines are')} marked with “forkodds: ok”."]
    for finding in scan.findings:
        what = "Fix" if finding.level == "fix" else "Worth a look"
        lines += ["", f"**{what}: {_safe(finding.title)}**"]
        file = finding.file.replace("`", "'")
        lines += [f"`{file}:{finding.line}`", "", _safe(finding.text)]
        lines += ["", _safe(finding.fix)]
        if finding.code:
            lines += ["", "```", finding.code, "```"]
    if scan.tools:
        lines += ["", "| What your AI can change | Does | Against a second call |", "|---|---|---|"]
        lines += [f"| {_safe(t.name)} | {_safe(t.does)} | {t.state} |" for t in scan.tools]
    lines += ["", f"[How to fix each one]({GUIDE})" if scan.findings else NOT_PROVEN, ""]
    return "\n".join(lines)


def _safe(text: str) -> str:
    """Names come from the code that was read, and must not become Markdown or HTML."""
    text = text.replace("&", "&amp;").replace("<", "&lt;")
    for sign in "\\`*_[]|":
        text = text.replace(sign, f"\\{sign}")
    return text


def as_data(scan: Scan) -> dict[str, Any]:
    return {
        "files": scan.read,
        "unread": list(scan.unread),
        "partly": list(scan.partly),
        "allowed": scan.allowed,
        "findings": [_plain(finding) for finding in scan.findings],
        "tools": [
            {"name": t.name, "does": t.does, "state": t.state, "file": t.file, "line": t.line}
            for t in scan.tools
        ],
    }


def _plain(finding: Finding) -> dict[str, Any]:
    return dict(vars(finding))


def as_sarif(scan: Scan) -> str:
    """The format that GitHub and editors read. GitHub shows it beside the line."""
    try:
        ours = version("forkodds")
    except PackageNotFoundError:
        ours = "0"
    rules = [
        {
            "id": name,
            "shortDescription": {"text": title},
            "helpUri": f"{GUIDE}#{name}",
            "help": {"text": f"{title}. {GUIDE}#{name}"},
        }
        for name, title in RULES.items()
    ]
    results = [
        {
            "ruleId": finding.rule,
            "level": "error" if finding.level == "fix" else "note",
            "message": {"text": f"{finding.title}. {finding.text} {finding.fix}"},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": quote(finding.file)},
                        "region": {"startLine": finding.line},
                    }
                }
            ],
        }
        for finding in scan.findings
    ]
    driver = {"name": "ForkOdds", "version": ours, "informationUri": GUIDE, "rules": rules}
    return json.dumps(
        {
            "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
            "version": "2.1.0",
            "runs": [{"tool": {"driver": driver}, "results": results}],
        },
        indent=2,
    )
