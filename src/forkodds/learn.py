"""Learns from a company's own logs how often each tool fails.

Reads OpenTelemetry traces (one JSON object on each line, with ``execute_tool`` spans), or plain
logs with one tool call on each line.
"""

import json
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from forkodds.settings import read_toml
from forkodds.statistics import Interval, proportion_interval
from forkodds.world import WorldError

Outcome = Literal["fine", "no_answer", "error", "refused"]

NO_ANSWER = re.compile(
    r"time[d _-]*out|deadline|etimedout|econnreset|econnaborted|epipe|broken pipe|bad gateway|"
    r"socket hang ?up|disconnected|no (response|answer)|without (sending )?a response|"
    r"connection (was |has been )?(reset|closed|aborted|lost|dropped|terminated|interrupted)|"
    r"(lost|dropped) connection|premature|unexpected (eof|end of)",
    re.IGNORECASE,
)
REFUSED = re.compile(
    r"not found|invalid|validation|bad request|forbidden|unauthori[sz]ed|already|declined|"
    r"denied|rejected|insufficient",
    re.IGNORECASE,
)
STATUS = re.compile(
    r"^\W*([1-5]\d\d)\b(?!\s*(ms|s|sec))|\b(?:status|http|code)\b[\s:=/\"']*([1-5]\d\d)\b",
    re.IGNORECASE,
)
"""A number is only a status where one is expected. Otherwise it may be an order or an amount."""
FINE = {"", "ok", "success", "succeeded", "completed", "none", "null", "no error", "false", "0"}
FINE |= {"{}", "[]", '""'}


@dataclass(frozen=True)
class LoggedCall:
    tool: str
    outcome: Outcome
    run: str = ""
    arguments: str = ""
    at: float = 0


@dataclass
class ToolRecord:
    """What the logs say about one tool."""

    calls: int = 0
    no_answer: int = 0
    error: int = 0
    refused: int = 0
    """The tool said no for a reason, such as an unknown order. That isn't a failure."""
    repeated: int = 0
    """Calls without an answer that the agent then sent again, with the same details."""
    followed: int = 0
    """Calls without an answer where the logs show what the agent did next."""

    def rate(self, kind: Literal["no_answer", "error"]) -> float:
        """A little above 0 even if it was never seen, because that doesn't prove it can't be."""
        failed = self.no_answer if kind == "no_answer" else self.error
        return (failed + 0.5) / (self.calls + 1)

    def range(self, kind: Literal["no_answer", "error"]) -> Interval:
        return proportion_interval(getattr(self, kind), self.calls)


@dataclass
class Lessons:
    tools: dict[str, ToolRecord] = field(default_factory=dict)
    no_error_field: tuple[str, ...] = ()
    """The fields that plain logs do have, if not a single line has the one for errors."""
    skipped: int = 0
    """Lines that hold no tool call."""


def judge(problem: str) -> Outcome:
    """Decide what an error text means for whoever made the call."""
    text = problem.strip()
    if text.lower() in FINE:
        return "fine"
    if status := STATUS.search(text):
        code = int(status[1] or status[3])
        if code < 400:
            return "fine"
        if code in (408, 502, 504):
            return "no_answer"
        if code < 500 and code != 429:
            return "refused"
    if NO_ANSWER.search(text):
        return "no_answer"
    return "refused" if REFUSED.search(text) else "error"


def learn(path: Path, tool_field: str = "tool", error_field: str = "error") -> Lessons:
    lessons = Lessons()
    calls: list[LoggedCall] = []
    fields: dict[str, None] = {}
    for line in _lines(path):
        if tool_field in line:
            fields |= dict.fromkeys(line)
        found = (
            list(_spans(line)) if "resourceSpans" in line else _plain(line, tool_field, error_field)
        )
        lessons.skipped += not found
        calls += found
    if not calls:
        raise WorldError(
            f"{path} has no tool calls that ForkOdds can read. Each line must be a trace with "
            f'"execute_tool" spans, or have the fields "{tool_field}" and "{error_field}". '
            "Use --tool-field and --error-field if yours have other names."
        )
    records: dict[str, ToolRecord] = defaultdict(ToolRecord)
    for call in calls:
        record = records[call.tool]
        record.calls += 1
        if call.outcome != "fine":
            setattr(record, call.outcome, getattr(record, call.outcome) + 1)
    _find_repeats(calls, records)
    if fields and error_field not in fields:
        lessons.no_error_field = tuple(fields)
    lessons.tools = dict(sorted(records.items()))
    return lessons


def _find_repeats(calls: list[LoggedCall], records: dict[str, ToolRecord]) -> None:
    runs: dict[str, list[LoggedCall]] = defaultdict(list)
    for call in calls:
        if call.run and call.arguments:
            runs[call.run].append(call)
    for run in runs.values():
        run.sort(key=lambda call: call.at)
        for index, call in enumerate(run):
            if call.outcome != "no_answer":
                continue
            records[call.tool].followed += 1
            again = any(
                later.tool == call.tool and later.arguments == call.arguments
                for later in run[index + 1 :]
            )
            records[call.tool].repeated += again


def _lines(path: Path) -> Iterator[dict[str, Any]]:
    try:
        text = path.open(encoding="utf-8-sig")
    except OSError as problem:
        raise WorldError(f"{path} can't be read: {problem.strerror}") from None
    with text:
        for number, line in enumerate(text, 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except ValueError:
                raise WorldError(
                    f"{path}, line {number} is not JSON. Each line must hold one JSON object."
                ) from None
            if isinstance(value, dict):
                yield value


def _plain(line: Mapping[str, Any], tool_field: str, error_field: str) -> list[LoggedCall]:
    tool = line.get(tool_field)
    if not isinstance(tool, str):
        return []
    run = line.get("run") or line.get("conversation_id") or line.get("session_id") or ""
    at = line.get("at")
    return [
        LoggedCall(
            tool,
            judge(_text(line.get(error_field))),
            str(run),
            _text(line.get("arguments")),
            float(at) if isinstance(at, int | float) else 0,
        )
    ]


def _spans(line: Mapping[str, Any]) -> Iterable[LoggedCall]:
    for resource in line["resourceSpans"]:
        for scope in resource.get("scopeSpans") or ():
            for span in scope.get("spans") or ():
                facts = {a["key"]: _value(a.get("value")) for a in span.get("attributes") or ()}
                name = str(span.get("name") or "")
                if facts.get("gen_ai.operation.name", name.split(" ")[0]) != "execute_tool":
                    continue
                tool = facts.get("gen_ai.tool.name") or name.partition(" ")[2]
                status = span.get("status") or {}
                failed = status.get("code") in (2, "STATUS_CODE_ERROR")
                kind = _text(facts.get("error.type"))
                message = _text(status.get("message")) if failed else ""
                problem = f"{kind} {message}".strip() or ("error" if failed else "")
                yield LoggedCall(
                    str(tool),
                    judge(problem),
                    _text(facts.get("gen_ai.conversation.id")) or str(span.get("traceId") or ""),
                    _text(facts.get("gen_ai.tool.call.arguments")),
                    int(span.get("startTimeUnixNano") or 0),
                )


def _value(value: Any) -> Any:
    """Unwrap OpenTelemetry's way of writing values, such as {"stringValue": "a"}."""
    if not isinstance(value, Mapping) or not value:
        return value
    kind, inner = next(iter(value.items()))
    if kind == "arrayValue":
        return [_value(item) for item in inner.get("values") or ()]
    if kind == "kvlistValue":
        return {item["key"]: _value(item.get("value")) for item in inner.get("values") or ()}
    return inner


def _text(value: Any) -> str:
    if value is None or value is False:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def write_rates(lessons: Lessons, source: Path, known: Iterable[str] | None, path: Path) -> None:
    """Save the rates in a file that a settings file can name as ``rates``."""
    lines = [
        f"# How often each tool failed, learned from {source.name} by forkodds learn.",
        '# "no_answer" is a timeout or a lost connection. "error" is a clear failure.',
        "# Neither is ever 0, because not seeing a failure doesn't prove that it can't happen.",
    ]
    for name, record in lessons.tools.items():
        if known is not None and name not in known:
            continue
        lines += [
            "",
            f"[{json.dumps(name)}]",
            f"calls = {record.calls}",
            f"no_answer = {record.rate('no_answer'):.3g}",
            f"error = {record.rate('error'):.3g}",
        ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_rates(path: Path) -> dict[str, dict[str, float]]:
    root = read_toml(path)
    rates = {}
    for name in root.names():
        section = root.section(name)
        section.number("calls", 0)
        rates[name] = {
            "no_answer": section.number("no_answer", 0, 0, 0.95),
            "error": section.number("error", 0, 0, 0.95),
        }
        section.done()
    return rates
