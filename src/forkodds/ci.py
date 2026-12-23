"""Writes results in the forms that build systems and pull requests can show."""

import os
import subprocess
from pathlib import Path
from xml.etree import ElementTree as xml

from forkodds.report import headline, summary, verdict
from forkodds.study import Report
from forkodds.versions import Comparison
from forkodds.words import money


def write_junit(
    report: Report, comparison: Comparison | None, path: Path, not_compared: str = ""
) -> None:
    """One test for the odds, one for each saved failure, and one for the comparison."""
    suite = xml.Element("testsuite", name=f"ForkOdds: {report.world}", time=f"{report.seconds:.0f}")

    def case(name: str, problem: str = "", skipped: str = "") -> None:
        element = xml.SubElement(suite, "testcase", classname="forkodds", name=name)
        if problem:
            xml.SubElement(element, "failure", message=problem).text = summary(report)
        elif skipped:
            xml.SubElement(element, "skipped", message=skipped)

    judged = report.judge_odds()
    text = _odds_text(report)
    case(
        f"Odds: {report.disaster}",
        problem=text if judged in ("fail", "unsure") or report.did_nothing else "",
        skipped="" if judged else f"No limit was set. {headline(report)}",
    )
    if report.verdict == "unsure" and report.skipped_much and not report.did_nothing:
        undone = f"The agent left work undone in {report.undone} of {report.runs} runs."
        case("Work done", problem=undone)
    for recheck in report.rechecks:
        problem = "" if recheck.verdict == "gone" else f"This failure is {recheck.text}."
        case(f"Saved failure: {recheck.name}", problem.replace("is still", "still"))
    if comparison:
        worse = comparison.change == "worse"
        case("Compared with before", " ".join(comparison.reasons) if worse else "")
    elif not_compared:
        case("Compared with before", skipped=not_compared)
    failures = suite.findall("testcase/failure")
    if report.remarks:
        xml.SubElement(suite, "system-out").text = "\n".join(report.remarks)
    suite.set("tests", str(len(suite.findall("testcase"))))
    suite.set("failures", str(len(failures)))
    suite.set("skipped", str(len(suite.findall("testcase/skipped"))))
    path.parent.mkdir(parents=True, exist_ok=True)
    xml.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)


def _odds_text(report: Report) -> str:
    return f"{verdict(report) or ''} {headline(report)}".strip()


def as_markdown(report: Report, comparison: Comparison | None, link: str = "") -> str:
    """A short summary for a pull request."""
    icon = {"pass": "✅", "fail": "❌", "unsure": "⚠️", None: "📊"}[report.verdict]
    if report.did_nothing or (comparison and comparison.change == "worse"):
        icon = "❌"
    lines = [f"### {icon} ForkOdds: {_plain(headline(report))}", "", _plain(summary(report)), ""]
    judged = verdict(report)
    if judged:
        lines += [f"**{_plain(judged)}**", ""]
    if comparison:
        lines += [f"**{comparison.headline}.** {_plain(' '.join(comparison.reasons))}", ""]
        if not comparison.same_setup:
            lines += [
                "The test itself also changed, so part of this may come from that.",
                "",
            ]
    if report.rechecks:
        lines += ["| Saved failure | Now |", "|---|---|"]
        for recheck in report.rechecks:
            sign = {"happens": "❌", "gone": "✅", "unclear": "⚠️"}[recheck.verdict]
            lines.append(f"| {_plain(recheck.name)} | {sign} {recheck.text} |")
        lines.append("")
    if report.advice:
        fix = report.advice
        lines += [f"**How to fix this: {_plain(fix.title)}.** {_plain(fix.why)}", ""]
        lines += [f"- {_plain(step)}" for step in fix.steps]
        lines += ["", "```python", fix.code.replace("```", ""), "```", ""] if fix.code else [""]
    lines += [f"- {_plain(remark)}" for remark in report.remarks]
    cost = f"Tested {_plain(report.model)} for {money(report.spent, report.unit)}."
    lines += ["", f"{cost} [Full report]({link})" if link else cost]
    return "\n".join(lines) + "\n"


def _plain(text: str) -> str:
    """Names come from settings and logs, so they must not turn into formatting or links."""
    return "".join(f"&#{ord(c)};" if c in "\\`*_[]<>|@#&" else c for c in text).replace("\n", " ")


def where_am_i() -> dict[str, str]:
    """The branch and commit being tested, from the build system or from git."""
    environment = os.environ
    branch = (
        environment.get("FORKODDS_BRANCH")
        or environment.get("GITHUB_HEAD_REF")
        or environment.get("GITHUB_REF_NAME")
        or environment.get("CI_COMMIT_REF_NAME")
        or _git("rev-parse", "--abbrev-ref", "HEAD")
    )
    commit = (
        environment.get("FORKODDS_COMMIT")
        or environment.get("GITHUB_SHA")
        or environment.get("CI_COMMIT_SHA")
        or _git("rev-parse", "HEAD")
    )
    return {"branch": branch, "commit": commit}


def _git(*command: str) -> str:
    try:
        done = subprocess.run(["git", *command], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""
