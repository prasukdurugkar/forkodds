"""Crash tests for AI agents: how often does yours make a rare, costly mistake?"""

import argparse
import json
import math
import os
import re
import sys
import time
import traceback
from collections.abc import Mapping
from dataclasses import fields, replace
from difflib import get_close_matches
from pathlib import Path
from typing import Any, NoReturn, cast

from forkodds import ci
from forkodds.agent import BudgetReached, ModelFailed
from forkodds.failures import FOLDER as FAILURES
from forkodds.failures import SavedFailure, check_again, load_failures, save_failures
from forkodds.files import load_world
from forkodds.learn import Lessons
from forkodds.lifeline import hold_on
from forkodds.models import CLAUDE_KEY, PRETEND, CannotConnect
from forkodds.myagent import READY_AGENTS, make_example
from forkodds.project import (
    DEFAULT_AI,
    SETTINGS,
    STRESS,
    AgentSettings,
    Project,
    TestSettings,
    open_agent,
    read_project,
    under_stress,
)
from forkodds.report import ALSO_CHANGED, headline, summary, verdict, what_went_wrong, write
from forkodds.settings import read_odds, read_toml, read_words
from forkodds.study import Progress, Report, study
from forkodds.versions import Comparison, compare
from forkodds.words import a_or_an, money, several
from forkodds.world import World, WorldError, describe
from forkodds.worlds import COMPANIES, READY_MADE
from forkodds.worlds.payments import PaymentCompany
from forkodds.worlds.refunds import RefundDesk
from forkodds.worlds.support import DESKS

STARTER = Path(__file__).parent / "worlds" / "starter.py"
EXIT_CODES = {None: 0, "pass": 0, "fail": 1, "unsure": 2}
MISTAKE = 3
"""The exit code when the test could not run."""


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            # Windows may default to one without "₹". Names of files can have broken characters.
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    arguments = _parser().parse_args()
    hold_on()
    try:
        sys.exit(arguments.run(arguments))
    except (CannotConnect, WorldError, UsageError) as problem:
        print(problem, file=sys.stderr)
        sys.exit(MISTAKE)
    except ModelFailed as problem:
        print(f"The AI gave no answer: {problem}", file=sys.stderr)
        sys.exit(MISTAKE)
    except BudgetReached:
        print("The spending limit is too low for even one run.", file=sys.stderr)
        sys.exit(MISTAKE)
    except Exception as problem:
        # Never let a crash end with 1, which means that the AI failed the test.
        traceback.print_exc()
        print(f"\nThe test could not run. {describe(problem)}", file=sys.stderr)
        sys.exit(MISTAKE)
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        sys.exit(MISTAKE)


class UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(MISTAKE, f"{message}{self._meant(message)}\n")

    def _meant(self, message: str) -> str:
        """Suggest an option for one that is misspelled."""
        _, found, given = message.partition("unrecognized arguments: ")
        if not found or not self._subparsers:
            return ""
        commands = dict(cast(Any, self._subparsers._group_actions[0].choices))
        command = next((commands[word] for word in sys.argv[1:] if word in commands), self)
        meant = get_close_matches(given.split()[0].split("=")[0], command._option_string_actions, 1)
        return f". Did you mean {meant[0]}?" if meant else ""


class _Version(argparse.Action):
    def __call__(self, parser: argparse.ArgumentParser, *_: object) -> NoReturn:
        from importlib.metadata import PackageNotFoundError, version

        try:
            found = version("forkodds")
        except PackageNotFoundError:  # The code was copied, not installed.
            found = "unknown version"
        print(f"forkodds {found}")
        parser.exit()


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="forkodds", description=__doc__)
    parser.add_argument("--version", action=_Version, nargs=0, help="show which version this is")
    commands = parser.add_subparsers(required=True, metavar="command")

    init = commands.add_parser("init", help="set up ForkOdds for your own agent")
    init.add_argument("--tools", type=Path, help="your agent's tool list, in JSON, or OpenAPI")
    init.add_argument(
        "--for", dest="company", choices=COMPANIES, help="your agent works with this system"
    )
    init.add_argument(
        "--tickets", action="store_true", help="it also answers support tickets. Needs --for"
    )
    init.add_argument(
        "--example", choices=READY_AGENTS, help="copy a small agent that works, with its settings"
    )
    init.add_argument("--file", type=Path, default=Path(SETTINGS), help=f"where ({SETTINGS})")
    init.set_defaults(run=_init)

    scan = commands.add_parser("scan", help="find code that lets an AI do something twice")
    scan.add_argument(
        "place", nargs="?", type=Path, default=Path(), help="a folder or a file (this folder)"
    )
    scan.add_argument("--all", action="store_true", help="also show what is only worth a look")
    scan.add_argument("--json", action="store_true", help="print the result for other programs")
    scan.add_argument("--sarif", type=Path, metavar="FILE", help="for GitHub's code scanning")
    scan.add_argument("--markdown", type=Path, metavar="FILE", help="a summary to add to a file")
    scan.add_argument("--report-only", action="store_true", help="never fail a build")
    scan.set_defaults(run=_scan)

    learn = commands.add_parser("learn", help="learn from your logs how often tools fail")
    learn.add_argument("logs", type=Path, help="OpenTelemetry traces, or one JSON object a line")
    learn.add_argument("--tool-field", default="tool", help="the tool's name in plain logs (tool)")
    learn.add_argument("--error-field", default="error", help="what went wrong (error)")
    learn.add_argument("--save", type=Path, default=Path("forkodds-rates.toml"))
    learn.set_defaults(run=_learn)

    test = commands.add_parser("test", help="test an agent and write a report")
    test.add_argument(
        "world",
        nargs="?",
        help=f"a settings file ({SETTINGS}), your own Python world, or one of: "
        + ", ".join(READY_MADE),
    )
    test.add_argument("--instructions", type=Path, help="a text file to use as instructions")
    test.add_argument("--runs", type=int, help="ordinary runs (100)")
    test.add_argument("--forks", type=_forks, help="forked runs in each stage: at least 10 (100)")
    test.add_argument(
        "--repeats", type=int, help="forked estimates: at least 5 (10), or 0 for none"
    )
    test.add_argument(
        "--at-most",
        type=_odds,
        metavar="ODDS",
        help="odds you accept, such as 1/1000. The exit code is then 0 for passed, 1 for "
        "failed and 2 for not proven",
    )
    test.add_argument("--seed", type=int)
    test.add_argument("--runs-a-day", type=_count, help="how often your agent runs (100)")
    test.add_argument("--failure-runs", type=_count, help="runs for each saved failure (10)")
    test.add_argument("--report", type=Path, help="where to save the page (reports folder)")
    test.add_argument("--junit", type=Path, help="also write results for a build system")
    test.add_argument("--markdown", type=Path, help="also write a summary for a pull request")
    test.add_argument(
        "--compare-with",
        metavar="BEFORE",
        help="an earlier report (.json), or a branch on the team dashboard. The test fails if "
        "the agent got worse",
    )
    test.add_argument(
        "--stress",
        action="store_true",
        help="make 1 in 4 calls time out, so that a few runs show how your agent copes. The odds "
        "are then higher than in real life",
    )
    test.add_argument(
        "--without-guard", action="store_true", help="leave the [guard] part of the settings out"
    )
    test.add_argument("--send", action="store_true", help="send the result to the team dashboard")
    test.set_defaults(run=_test)

    serve = commands.add_parser("serve", help="open the page, with a real AI to test")
    serve.add_argument("world", nargs="?", help="your own world. Without it, the ready-made jobs")
    serve.add_argument("--port", type=int, default=8317)
    serve.add_argument("--reports", type=Path, default=Path("forkodds-reports"))
    serve.set_defaults(run=_serve)

    for command in (test, serve):
        command.add_argument(
            "--ai",
            help=f"which AI to test: a model ({DEFAULT_AI}), your own function such as "
            f"my_agent.py:answer, or '{PRETEND}' to try the refund desk for free",
        )
        command.add_argument("--url", help="address of an OpenAI-compatible server to use instead")
        command.add_argument("--effort", help="how much Claude thinks (low)")
        command.add_argument("--temperature", type=float, help="not used by Claude (0.7)")
        command.add_argument("--max-dollars", type=_amount, help="spending limit (1)")
        command.add_argument("--max-tokens", type=_amount, help="limit when prices aren't known")
        command.add_argument("--workers", type=int, help="runs at the same time (chosen for you)")

    save = commands.add_parser("save", help="save the disasters in a report, to test them again")
    save.add_argument("report", type=Path, nargs="?", help="the .json file next to a report")
    save.add_argument(
        "--from-guard",
        type=Path,
        metavar="DATA",
        help="the guard's --data folder: save what agents asked for twice, with made-up ids",
    )
    save.add_argument("--folder", type=Path, default=Path(FAILURES))
    save.set_defaults(run=_save)

    versions = commands.add_parser("compare", help="compare two reports")
    versions.add_argument("before", type=Path, help="the .json file next to a report")
    versions.add_argument("after", type=Path)
    versions.set_defaults(run=_compare)

    new = commands.add_parser("new", help="start a world in Python, when settings aren't enough")
    new.add_argument("file", type=Path, help="for example my_world.py")
    new.set_defaults(run=_new)

    guard = commands.add_parser(
        "guard", help="keep your real agent from paying twice, and ask a person when unsure"
    )
    guard.add_argument("settings", nargs="?", type=Path, help=f"a file with [guard] ({SETTINGS})")
    guard.add_argument(
        "--demo",
        nargs="?",
        const="razorpay",
        choices=["razorpay", "stripe", "razorpay-payouts", "shopify"],
        help="try it with a pretend company: no key, no money",
    )
    team = commands.add_parser("team", help="run the dashboard that a team shares")
    for command in (guard, team):
        command.add_argument(
            "--data", type=Path, default=Path("forkodds-team"), help="where to keep data"
        )
        command.add_argument("--host", default="127.0.0.1", help="0.0.0.0 lets other computers in")
        command.add_argument("--port", type=int, default=8318)
        command.add_argument("--https", action="store_true", help="people reach it over https")
    guard.set_defaults(run=_guard)
    team.add_argument("--back-up", type=Path, metavar="FILE", help="copy all data to a file")
    team.add_argument("--restore", type=Path, metavar="FILE", help="put a copy back")
    team.add_argument("--new-link", metavar="EMAIL", help="a link to choose a new password")
    team.set_defaults(run=_team)

    mcp = commands.add_parser("mcp", help="let an AI assistant such as Claude or Codex run tests")
    mcp.add_argument("--folder", type=Path, help="the project (the folder it is started in)")
    mcp.add_argument(
        "--max-dollars",
        type=_amount,
        default=5.0,
        help="what all tests of one session may cost together (5)",
    )
    mcp.set_defaults(run=_mcp)

    validate = commands.add_parser("validate", help="check the method against exact answers")
    validate.add_argument("--repeats", type=int, default=400)
    validate.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    validate.add_argument("--seed", type=int, default=1)
    validate.set_defaults(run=_validate)
    return parser


def _count(text: str) -> int:
    if not text.isdecimal() or not int(text):
        raise argparse.ArgumentTypeError("must be a whole number of at least 1")
    return int(text)


def _forks(text: str) -> int:
    if not text.isdecimal() or int(text) < 10:
        raise argparse.ArgumentTypeError("must be a whole number of at least 10")
    return int(text)


def _odds(text: str) -> float:
    try:
        return read_odds(text)
    except ValueError as problem:
        raise argparse.ArgumentTypeError(str(problem)) from None


def _amount(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = 0
    if not value > 0:
        raise argparse.ArgumentTypeError("The spending limit must be above 0.")
    return value


def _mcp(arguments: argparse.Namespace) -> int:
    from forkodds.assistant import how_to_connect, serve

    if sys.stdin.isatty():
        print(how_to_connect())
        return 0
    serve(arguments.folder, arguments.max_dollars)
    return 0


def _scan(arguments: argparse.Namespace) -> int:
    from forkodds.scan import scan, show

    result = scan(arguments.place)
    if not result.read and not result.unread:
        raise UsageError(f"I found no Python or JavaScript code in {arguments.place.resolve()}.")
    if not result.understood:
        names = ", ".join((*result.unread, *result.partly)[:3])
        raise UsageError(f"I couldn't understand any of the code. I tried {names}.")
    try:
        if arguments.sarif:
            arguments.sarif.parent.mkdir(parents=True, exist_ok=True)
            arguments.sarif.write_text(show.as_sarif(result), encoding="utf-8")
        if arguments.markdown:
            arguments.markdown.parent.mkdir(parents=True, exist_ok=True)
            with arguments.markdown.open("a", encoding="utf-8") as file:
                file.write(show.as_markdown(result))
    except OSError as error:
        raise UsageError(f"I couldn't write the result: {error}") from error
    if arguments.json:
        print(json.dumps(show.as_data(result), indent=2, ensure_ascii=False))
    else:
        print(show.as_text(result, arguments.all))
    return 1 if result.to_fix and not arguments.report_only else 0


# Setting up.


def _init(arguments: argparse.Namespace) -> int:
    from forkodds.wizard import write_payment_settings, write_settings

    if arguments.example:
        return _init_example(arguments.example)
    if arguments.company:
        if arguments.tools:
            raise UsageError("--for brings its own tools. Leave out --tools.")
        company, tickets = arguments.company, arguments.tickets
        if tickets and company not in DESKS:
            raise UsageError(f"--tickets only works with --for {' or '.join(DESKS)}.")
        print(write_payment_settings(arguments.file, company, tickets=tickets))
        return 0
    if arguments.tickets:
        raise UsageError("--tickets needs the payment company: --for stripe, or --for razorpay")
    print(write_settings(arguments.file, arguments.tools))
    return 0


def _init_example(name: str) -> int:
    before = set(Path().iterdir())
    folder = make_example(Path(), name, settings=True)
    notes = (folder / SETTINGS).read_text(encoding="utf-8").splitlines()[:3]
    made = f"{folder} was already there. Nothing was changed."
    print(f"{made if folder in before else f'Created {folder}.'}\n")
    print("\n".join(line.removeprefix("# ") for line in notes))
    print(f"\nFirst go to its folder: cd {folder}")
    return 0


def _new(arguments: argparse.Namespace) -> int:
    file: Path = arguments.file.with_suffix(".py")
    if file.exists():
        raise UsageError(f"{file} already exists.")
    name = "".join(word.capitalize() for word in re.findall(r"[A-Za-z0-9]+", file.stem))
    name = name if name[:1].isalpha() else f"World{name}"
    text = STARTER.read_text(encoding="utf-8")
    file.write_text(
        text.replace("my_world.py", file.name).replace("MyWorld", name), encoding="utf-8"
    )
    print(
        f"Created {file}. Try it with a pretend AI, for free:\n\n"
        f"  forkodds test {file} --ai {file}:pretend_ai\n\n"
        f"Then make it yours, and test a real one:\n\n  forkodds test {file}"
    )
    return 0


def _share(count: int, rate: float) -> str:
    return f"{count:,} ({rate:.2%})" if count else f"none (use {rate:.2%})"


LIKE_ERROR = re.compile(r"err|status|exception|fail|outcome|result_?code|problem", re.IGNORECASE)


LOOKS_UP = re.compile(r"get|list|show|find|fetch|look|search|status|check|cancel", re.IGNORECASE)


def _payment_rates(lessons: Lessons, company: type[PaymentCompany]) -> str:
    """What to write for a ready-made system, whose tools may have other names in the logs."""
    thing = company.thing
    sends = [n for n in lessons.tools if thing in n.lower() and not LOOKS_UP.search(n)]
    rates = [
        f"  no_answer = {min(lessons.tools[name].rate('no_answer'), 0.95):.3g}  # {name}"
        for name in sends or lessons.tools
    ]
    which = "this" if len(sends) == 1 else f"the line of the tool that makes {a_or_an(thing)}"
    return (
        f"\n{SETTINGS} uses the ready-made {company.brand}, which needs no file with rates. "
        f"Instead, write {which} under [payments]:\n\n" + "\n".join(rates)
    )


def _learn(arguments: argparse.Namespace) -> int:
    from forkodds.learn import learn, write_rates

    lessons = learn(arguments.logs, arguments.tool_field, arguments.error_field)
    settings = Path(SETTINGS)
    known = None
    company = None
    if settings.exists():
        project = read_toml(settings)
        company = COMPANIES.get(str(project.section("job").raw("world", "")))
        # The ready-made systems have their own setting instead of a list of tools.
        known = None if company else set(project.section("tools").names())
    if lessons.no_error_field:
        has = ", ".join(lessons.no_error_field[:20])
        likely = [n for n in lessons.no_error_field if LIKE_ERROR.search(n)]
        if likely:
            raise UsageError(
                f"No line has the field {arguments.error_field}, so every call would count as "
                f"fine. Is it {likely[0]}? Then add --error-field {likely[0]}. Otherwise rename "
                f"that field. The lines have: {has}"
            )
        print(
            f"Warning: no line has the field {arguments.error_field}, so every call counts as "
            f"fine. If your logs do show failures, name the field with --error-field. The lines "
            f"have: {has}\n",
            file=sys.stderr,
        )
    width = max(len(name) for name in lessons.tools)
    print(f"{'Tool'.ljust(width)}  {'Calls':>8}  {'No answer':>18}  {'Error':>18}")
    for name, record in lessons.tools.items():
        shares = [_share(getattr(record, k), record.rate(k)) for k in ("no_answer", "error")]
        print(f"{name.ljust(width)}  {record.calls:>8,}  {shares[0]:>18}  {shares[1]:>18}")
    for name, record in lessons.tools.items():
        if record.repeated:
            print(
                f"\nAfter no answer from {name}, your agent sent exactly the same call again "
                f"{record.repeated:,} of {record.followed:,} times. If that tool acts twice, "
                "this is already costing you."
            )
    if lessons.skipped:
        print(f"\n{lessons.skipped:,} lines had no tool call and were left out.")
    refused = sum(record.refused for record in lessons.tools.values())
    if refused:
        print(
            f"\n{several(refused, 'call')} refused, such as for a wrong id. That doesn't count as "
            "a failure, because the pretend system refuses such calls by itself."
        )
    unseen = sorted(known - set(lessons.tools)) if known is not None else []
    if unseen:
        print(f"\nNot in the logs, so their settings stay as they are: {', '.join(unseen)}")
    unknown = sorted(set(lessons.tools) - known) if known is not None else []
    if unknown:
        print(f"\nNot in {SETTINGS}, so not saved: {', '.join(unknown)}")
    if company:
        print(_payment_rates(lessons, company))
        return 0
    if known is not None and len(unknown) == len(lessons.tools):
        raise UsageError(f"None of these tools are in {SETTINGS}.")
    write_rates(lessons, arguments.logs, known, arguments.save)
    print(
        f"\nSaved {arguments.save}. To use it, put this under [job] in {SETTINGS}:\n\n"
        f'  rates = "{arguments.save.as_posix()}"\n\n'
        "These rates then replace every no_answer and error of the same tools."
    )
    return 0


# Testing.


def _project(arguments: argparse.Namespace) -> Project:
    """Combine the settings file with the command line, which wins."""
    name = arguments.world
    if name is None and Path(SETTINGS).is_file():
        name = SETTINGS
    if name is None:
        raise UsageError(
            f"There is no {SETTINGS} here. Create one with: forkodds init\n"
            "Or try a ready-made test for free: forkodds test refunds --ai pretend"
        )
    if name.endswith(".toml"):
        project = read_project(Path(name))
    else:
        world = load_world(name)
        project = Project(world, name=world.title)
    given = vars(arguments)
    chosen = {f.name: given[f.name] for f in fields(TestSettings) if given.get(f.name) is not None}
    test = replace(project.test, **chosen)
    if arguments.ai == PRETEND:  # It is free, so the file's limits don't matter.
        test = replace(
            test, max_dollars=chosen.get("max_dollars"), max_tokens=chosen.get("max_tokens")
        )
    if test.workers is not None and test.workers < 1:
        raise UsageError("--workers must be at least 1")
    try:
        _ = test.plan
    except ValueError as problem:
        raise UsageError(str(problem)) from None
    agent = project.agent
    if arguments.ai or arguments.url:
        agent = AgentSettings(target=arguments.ai or agent.target, folder=agent.folder)
        project = replace(project, folder=Path() if arguments.ai else project.folder)
    changes = {
        key: given[key] for key in ("url", "effort", "temperature") if given[key] is not None
    }
    if given.get("stress"):
        project = replace(project, make_world=under_stress(project.make_world))
    guard = None if given.get("without_guard") or agent.kind == "ai" else project.guard
    return replace(project, agent=replace(agent, **changes), test=test, guard=guard)


def _instructions(arguments: argparse.Namespace) -> str | None:
    if not arguments.instructions:
        return None
    if arguments.ai == PRETEND:
        raise UsageError("The pretend AI follows fixed rules. It can't read instructions.")
    if not arguments.instructions.is_file():
        raise UsageError(f"There is no file {arguments.instructions}.")
    return read_words(arguments.instructions)


def _test(arguments: argparse.Namespace) -> int:
    project = _project(arguments)
    test = project.test
    instructions = _instructions(arguments)
    known = (RefundDesk, PaymentCompany)
    if arguments.ai == PRETEND and not isinstance(project.make_world(), known):
        raise UsageError(
            "The pretend AI only knows some ready-made jobs, such as: "
            "forkodds test refunds --ai pretend"
        )
    # All of this now, and not after an hour of testing.
    page = _page(arguments.report)
    for wanted in (page, page.with_suffix(".json"), arguments.junit, arguments.markdown):
        if wanted:
            _try_to_write(wanted)
    if arguments.send:
        from forkodds.team.client import check_access

        check_access(project)
    before, not_compared = None, ""
    if arguments.compare_with:
        before, not_compared = _find_before(arguments.compare_with, project)
    saved, others = _saved_failures(arguments.world, project.make_world().title)
    with open_agent(project, instructions) as process:
        limited = process.max_cost < math.inf or process.model.unit != "tokens"
        if not limited:
            print("Warning: no spending limit is set.", file=sys.stderr, flush=True)
        rechecks = []
        example = process.example
        for failure in [f for f in others if f.facts and not example.missing(f.luck)]:
            # The same cases under the same rules: the job only got a new name.
            if dict(failure.facts) == example.facts(failure.luck):
                others.remove(failure)
                saved.append(failure)
        if saved:
            print(f"Checking {len(saved)} saved failures", file=sys.stderr, flush=True)
            rechecks = check_again(process, saved, test.failure_runs, test.seed, project.workers)
        report = study(process, test.plan, test.seed, project.workers, _show_progress)
    report.rechecks = rechecks
    if others:
        names = ", ".join(sorted({f"“{failure.world}”" for failure in others}))
        report.remarks.append(
            f"Not checked: saved failures from {names} ({len(others)}). If this is the "
            f'same project under a new name, change "world" in the files in {FAILURES} to '
            f"“{report.world}”."
        )
    if project.guard:
        report.remarks.append(
            f"The guard for {project.guard.make_company().name} stood in front of the agent, with "
            "the rules in your settings. These odds are only right if it does in real life too. "
            "Without it: forkodds test --without-guard"
        )
    report.stress = arguments.stress
    if report.stress:
        report.remarks.append(STRESS)
    if not_compared:
        report.remarks.append(not_compared)
    if not limited:
        report.remarks.append(
            "This test had no spending limit. Set max_tokens, or prices and max_dollars."
        )
    report.runs_a_day = test.runs_a_day
    place = ci.where_am_i()
    if arguments.send and not place["branch"]:
        report.remarks.append(
            "This result was sent without a branch name, so --compare-with can't find it later. "
            "Set FORKODDS_BRANCH."
        )
    print(file=sys.stderr)
    page = _page(arguments.report, report)
    report.save(page.with_suffix(".json"))
    comparison = compare(before, report.as_dict()) if before else None
    write(report, page, comparison)
    link = ""
    if arguments.send:
        from forkodds.team.client import send

        link = send(project, report, place)
    if arguments.junit:
        ci.write_junit(report, comparison, arguments.junit, not_compared)
    markdown = ci.as_markdown(report, comparison, link)
    if arguments.markdown:
        arguments.markdown.parent.mkdir(parents=True, exist_ok=True)
        arguments.markdown.write_text(markdown, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as shown:
            shown.write(markdown)
    _print_result(report, comparison)
    print(f"\nCost: {money(report.spent, report.unit)}\nFull report: {page.resolve()}")
    if link:
        print(f"On the dashboard: {link}")
    if comparison and comparison.change == "worse":
        return EXIT_CODES["fail"]
    # Whatever limit was set, a test of an agent that doesn't work has not been a test.
    return MISTAKE if report.did_nothing else EXIT_CODES[report.verdict]


def _saved_failures(world: str | None, title: str) -> tuple[list[SavedFailure], list[SavedFailure]]:
    """Those for this world, and any others. They are next to the settings, or in this folder."""
    folders = {(folder / FAILURES).resolve() for folder in (Path(world or "").parent, Path())}
    found = [failure for folder in sorted(folders) for failure in load_failures(folder)]
    ours = [failure for failure in found if failure.world == title]
    return ours, [failure for failure in found if failure.world != title]


def _page(wanted: Path | None, report: Report | None = None) -> Path:
    """Where the report goes. Without a wish, its name comes from the finished report."""
    if wanted is None:
        name = f"{report.world}-{report.model}" if report else "report"
        stem = re.sub(r"\W+", "-", name).strip("-").lower()
        return Path("forkodds-reports") / f"{stem}-{time.strftime('%Y%m%d-%H%M%S')}.html"
    if wanted.suffix.lower() in (".html", ".htm"):
        return wanted
    return wanted.with_suffix(".html") if wanted.suffix == ".json" else Path(f"{wanted}.html")


def _try_to_write(file: Path) -> None:
    new = not file.exists()
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("ab"):
            pass
        if new:
            file.unlink()
    except (OSError, ValueError) as problem:
        raise UsageError(f"I can't write {file}: {problem}") from None


def _print_result(report: Report, comparison: Comparison | None) -> None:
    print(f"\n{headline(report)}\n{summary(report)}")
    if found := what_went_wrong(report):
        print("\n" + "\n".join(f"- {line}" for line in found))
    for recheck in report.rechecks:
        print(f"Saved failure {recheck.name}: {recheck.text}")
    judged = verdict(report)
    if judged:
        print(judged)
    if comparison:
        print(f"{comparison.headline}. {' '.join(comparison.reasons)}")
        if not comparison.same_setup:
            print(f"Note: {ALSO_CHANGED}")
    if report.advice:
        print(f"\nHow to fix this: {report.advice.title}.\n{report.advice.why}")
        print("The report shows the steps and the code.")
    for remark in report.remarks:
        print(f"Note: {remark}")


def _find_before(wanted: str, project: Project) -> tuple[Mapping[str, Any] | None, str]:
    """The earlier report, or why there is none."""
    if wanted.endswith(".json"):
        return _read_report(Path(wanted)), ""
    from forkodds.team.client import latest

    found, branches = latest(project, wanted)
    if found is not None:
        return found, ""
    if meant := get_close_matches(wanted, branches, 1):
        raise UsageError(f"The dashboard has no results from {wanted}. Did you mean {meant[0]}?")
    has = f" It has: {', '.join(branches[:10])}." if branches else ""
    return None, (
        f"Not compared: the dashboard has nothing from {wanted} for “{project.name}” yet.{has}"
    )


def _read_report(path: Path) -> dict[str, Any]:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise UsageError(f"There is no report at {path}.") from None
    except ValueError:
        raise UsageError(f"{path} is not a report. Use the .json file next to it.") from None
    try:
        Report.from_dict(found)
    except (AttributeError, KeyError, TypeError, ValueError):
        raise UsageError(f"{path} is not a complete ForkOdds report.") from None
    return dict(found)


def _show_progress(progress: Progress) -> None:
    live = sys.stderr.isatty()
    if not live and progress.done > 1:
        return  # One line for each step is enough in a log file.
    name = {
        "ordinary": "Ordinary runs",
        "looking": "Finding the risky moments",
        "forking": "Forking",
    }[progress.step]
    if not live:
        print(name, file=sys.stderr, flush=True)
        return
    of = f" of at most {progress.total:,}" if progress.total else ""
    print(f"\r{name}: {progress.done:,}{of}".ljust(60), end="", file=sys.stderr, flush=True)


# After a test.


def _save(arguments: argparse.Namespace) -> int:
    if (arguments.report is None) == (arguments.from_guard is None):
        raise UsageError("Name a report to save from, or the guard's data with --from-guard.")
    if arguments.from_guard:
        from forkodds.guard.lessons import learn

        files, said = learn(arguments.from_guard, Path(SETTINGS), arguments.folder)
        print("\n".join([*(f"Saved {path}" for path in files), said]))
        if files:
            print("\nCheck your agent without the guard's help: forkodds test --without-guard")
        return 0
    saved = save_failures(_read_report(arguments.report), arguments.folder)
    if not saved:
        print("Every disaster in this report was already saved.")
        return 0
    for path in saved:
        print(f"Saved {path}")
    print("\nforkodds test now checks this every time. Keep the folder with your code.")
    return 0


def _compare(arguments: argparse.Namespace) -> int:
    before, after = _read_report(arguments.before), _read_report(arguments.after)
    if before["world"] != after["world"]:
        print(f"Note: These test different jobs: “{before['world']}” and “{after['world']}”.")
    result = compare(before, after)
    print("\n".join([f"{result.headline}.", *result.reasons]))
    if not result.same_setup:
        print("Note: The test itself also changed, so part of the difference may be from that.")
    return EXIT_CODES["fail"] if result.change == "worse" else 0


def _serve(arguments: argparse.Namespace) -> int:
    from forkodds.server import serve

    worlds: dict[str, type[World]] = READY_MADE
    given = (arguments.ai, arguments.url, arguments.world, arguments.max_dollars)
    if not any(given) and not os.environ.get(CLAUDE_KEY):
        # The page is still useful: it finds the user's agent, and says how to add the key.
        print(f"No {CLAUDE_KEY} found, so the refund desk on the page uses the pretend AI.")
        arguments.ai = PRETEND
    if arguments.world:
        if arguments.world.endswith(".toml"):
            raise UsageError("This page can't test a settings file. Use: forkodds test")
        world = load_world(arguments.world)
        worlds = {re.sub(r"\W+", "-", world.title).strip("-").lower() or "world": world}
    if arguments.ai == PRETEND:
        if arguments.world and not issubclass(world, RefundDesk):
            raise UsageError("On this page, the pretend AI only knows the refund desk.")
        worlds = {"refunds": RefundDesk}  # The one job it has learned.
    arguments.world = arguments.world or "refunds"
    project = _project(arguments)
    with open_agent(project) as process:
        try:
            serve(
                process.model,
                process.max_cost,
                arguments.port,
                project.workers,
                arguments.reports,
                worlds,
            )
        except OSError as problem:
            raise UsageError(
                f"Port {arguments.port} can't be used ({problem.strerror}). Try another --port."
            ) from None
    return 0


def _guard(arguments: argparse.Namespace) -> int:
    from forkodds.guard.rules import read_rules
    from forkodds.team.server import run, try_guard

    if arguments.demo:
        try_guard(arguments.demo, arguments.port)
        return 0
    rules = read_rules(arguments.settings or Path(SETTINGS))
    run(arguments.data, arguments.host, arguments.port, arguments.https, rules)
    return 0


def _team(arguments: argparse.Namespace) -> int:
    from forkodds.team.server import run

    if arguments.restore:
        return _restore_team(arguments)
    if arguments.back_up or arguments.new_link:
        return _manage_team(arguments)
    run(arguments.data, arguments.host, arguments.port, arguments.https)
    return 0


def _restore_team(arguments: argparse.Namespace) -> int:
    from forkodds.team.store import Refused, Store

    try:
        kept = Store.restore_from(arguments.restore, arguments.data)
    except Refused as problem:
        raise UsageError(str(problem)) from None
    print(f"Put {arguments.restore} back.")
    if kept:
        print(f"What was there before is now in {kept}.")
    return 0


def _manage_team(arguments: argparse.Namespace) -> int:
    from forkodds.team.store import Store

    if not (arguments.data / "forkodds.db").exists():
        raise UsageError(
            f"There is no dashboard in {arguments.data.resolve()}. Add --data and its folder."
        )
    store = Store(arguments.data)
    try:
        if arguments.back_up:
            if arguments.back_up.exists():
                raise UsageError(f"{arguments.back_up} already exists.")
            arguments.back_up.parent.mkdir(parents=True, exist_ok=True)
            store.back_up(arguments.back_up)
            print(f"Saved {arguments.back_up}")
        if arguments.new_link:
            wanted = arguments.new_link.strip().lower()
            person = next((p for p in store.people() if p.email.lower() == wanted), None)
            if person is None:
                raise UsageError(f"{arguments.new_link} isn't in the team.")
            code = store.reset(person.id, "somebody at the server")
            print(f"Open the dashboard with this at the end of its address:\n\n  /#/join/{code}")
    finally:
        store.close()
    return 0


def _validate(arguments: argparse.Namespace) -> int:
    from forkodds.comparison import print_comparison

    if arguments.repeats < 2:
        raise UsageError("--repeats must be at least 2, or there is no error range")
    print_comparison(arguments.repeats, arguments.seed, arguments.workers)
    return 0
