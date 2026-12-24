"""What can go wrong, and how to tell from the code.

Only "fix" findings make the scan fail. Each of them follows from the code and from what a library
is known to do. Everything that also depends on something the code doesn't show is "look".
"""

import re
from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Literal

from forkodds.scan.actions import (
    HARMLESS,
    SOMETHING,
    Action,
    Key,
    Scope,
    keeps_a_list,
    read_action,
    read_key,
    uses_it_up,
    words,
)
from forkodds.scan.code import Again, Call, Excuse, File, Function, leaves_doubt

Level = Literal["fix", "look"]
RULES = {
    "sent-again": "Something sends it again by itself",
    "no-key": "A second call is a second payment",
    "new-key": "The key changes on each call",
    "before-a-pause": "It happens again after a pause",
    "wrong-promise": "A tool promises that it is safe to repeat",
    "says-failed": "The AI hears that it failed, but nobody knows",
}
"""The names never change, because teams write them into their own settings."""


@dataclass(frozen=True)
class Finding:
    rule: str
    level: Level
    file: str
    line: int
    title: str
    text: str
    fix: str
    code: str = ""


@dataclass(frozen=True)
class Tool:
    """A tool of an AI that changes something."""

    name: str
    file: str
    line: int
    does: str
    state: str
    """What it has against a second call."""


@dataclass(frozen=True)
class Deed:
    """An action, and the function in which it happens."""

    action: Action
    call: Call
    function: Function
    file: File
    project: "Project"

    def key(self, again: Again | None = None) -> Key:
        place = (id(self.call), id(self.function), id(again))
        if place not in self.project.keys:
            scope = Scope(self.function, self.file, lambda name: self.project.find(name, self.file))
            company = self.action.company
            self.project.keys[place] = read_key(self.call, scope, company, again)
        return self.project.keys[place]


COMMON = {
    "get", "post", "put", "run", "call", "create", "send", "execute", "request", "fetch", "main",
    "invoke", "process", "handle", "start", "close", "open", "update", "delete", "add", "init",
}  # fmt: skip
"""Names that say too little to find a function in another file by."""
DEEPEST = 3


class Project:
    def __init__(self, files: Sequence[File]) -> None:
        self.files = files
        self.by_path = {file.path: file for file in files}
        self.named: dict[str, list[Function]] = defaultdict(list)
        for file in files:
            for function in file.functions:
                if function.can_be_called:
                    self.named[function.name].append(function)
        self.deeds_of: dict[tuple[int, int], list[Deed]] = {}
        self.keys: dict[tuple[int, int, int], Key] = {}
        self.tools = {m.name for file in files for m in file.marked if not m.again}
        for file in files:
            for marked in file.marked:
                meant = self.find(marked.name, file)
                if meant and marked.again:
                    meant.again += (marked.again,)
                elif meant and not meant.tool:
                    meant.tool = meant.name

            for name, run in file.runs.items():
                meant = self.find(run, file) if name in self.tools else None
                if meant and not meant.tool:
                    meant.tool = name

    def find(self, name: str, file: File) -> Function | None:
        """The function that a name means, if there is no doubt."""
        found = self.named.get(name, [])
        here = [function for function in found if function.file == file.path]
        if len(here) == 1:
            return here[0]
        if here or len(found) != 1 or name in COMMON or not name:
            return None
        same = self.by_path[found[0].file].language == file.language
        return found[0] if same else None

    def cases(self, function: Function) -> dict[str, list[Call]]:
        """The tools in a function that runs the one whose name it is given."""
        found: dict[str, list[Call]] = {}
        for call in function.calls:
            if call.case in self.tools and call.case != function.tool:
                found.setdefault(call.case, []).append(call)
        return found

    def certain(self, function: Function) -> list[Deed]:
        """What it changes, without a POST of which nobody knows what it does."""
        return [deed for deed in self.deeds(function) if deed.action != SOMETHING]

    def deeds(self, function: Function, depth: int = 0) -> list[Deed]:
        """What the function changes, also through other functions that it calls."""
        place = (id(function), depth)
        if place not in self.deeds_of:
            found = {}
            for call in function.calls:
                for deed in self.all_in(call, function, depth):
                    found[id(deed.call)] = deed
            self.deeds_of[place] = list(found.values())
        return self.deeds_of[place]

    def deeds_in(self, call: Call, function: Function) -> list[Deed]:
        return [deed for deed in self.all_in(call, function) if deed.action != SOMETHING]

    def all_in(self, call: Call, function: Function, depth: int = 0) -> list[Deed]:
        file = self.by_path[function.file]
        action = read_action(call, function, file)
        other = self.find(call.last, file) if depth < DEEPEST else None
        ours = other is not None and other is not function
        if action and not (action.guessed and action != SOMETHING and ours):
            return [Deed(action, call, function, file, self)]
        if other is None or not ours:
            return []  # Its code is better than a guess by its name, if it is in the project.
        return self.deeds(other, depth + 1)


def check(project: Project) -> Iterator[Finding]:
    """Everything that is wrong, or may be. Some of it more than once."""
    for file in project.files:
        for function in file.functions:
            yield from _sent_again(project, function, file)
            yield from _before_a_pause(project, function, file)
            if function.tool:
                yield from _tools(project, function, file, function.tool, function.calls)
                yield from _promises(function, file, _unsafe(project.certain(function)))
            for name, calls in project.cases(function).items():
                yield from _tools(project, function, file, name, calls)
        yield from _by_a_library(project, file)


def find_tools(project: Project) -> Iterator[Tool]:
    for file in project.files:
        for function in file.functions:
            uses = [(function.tool, function.line, function.calls)] if function.tool else []
            uses += [(name, c[0].line, c) for name, c in project.cases(function).items()]
            for name, line, calls in uses:
                deeds = [deed for call in calls for deed in project.all_in(call, function)]
                deeds = [deed for deed in deeds if deed.action != SOMETHING] or deeds[:1]
                if deeds and not (deeds[0].action == SOMETHING and words(name) & HARMLESS):
                    does = " and ".join(dict.fromkeys(deed.action.what for deed in deeds))
                    yield Tool(name, file.path, line, does, _state(deeds))


def _state(deeds: Sequence[Deed]) -> str:
    unsafe = _unsafe(deeds)
    if unsafe:
        return "a new key each time" if all(d.key() == "random" for d in unsafe) else "no key"
    keys = {deed.key() for deed in deeds}
    if "elsewhere" in keys:
        return "can't tell, it is made elsewhere"
    if keys <= {"fixed", "given"}:
        return "key from the AI or caller" if keys == {"given"} else "fixed key"
    return "looks at its own list"


def _unsafe(deeds: Sequence[Deed]) -> list[Deed]:
    return [
        deed
        for deed in deeds
        if deed.key() in ("none", "random") and not keeps_a_list(deed.function)
    ]


def _where(deed: Deed, file: File) -> str:
    """Says where the action is, if it isn't in the file of the finding."""
    at = f"line {deed.call.line}" if deed.file is file else f"{deed.file.path}:{deed.call.line}"
    return f"{deed.action.what} ({at})"


# Something runs it again.


def _sent_again(project: Project, function: Function, file: File) -> Iterator[Finding]:
    for call in function.calls:
        for again in call.again:
            for deed in project.deeds_in(call, function):
                if again.kind == "loop" and not deed.action.serious:
                    continue  # Often the main loop of a chat, which sends a new message each time.
                key = deed.key(again if deed.function is function else None)
                if key in ("none", "random"):
                    yield _repeated(again, deed, file, key)
    for again in function.again:
        for deed in project.certain(function):
            key = deed.key()
            if key in ("none", "random"):
                at = file
                if again.kind == "policy" and again.by == "LangGraph's retry policy":
                    at = _file_of(project, function, again) or file
                yield _repeated(again, deed, at, key)


def _file_of(project: Project, function: Function, again: Again) -> File | None:
    return next(
        (f for f in project.files if any(m.again is again for m in f.marked)),
        None,
    )


def _is_known(deed: Deed) -> bool:
    """We know what the other side does with a second one. Anybody else may refuse it."""
    return deed.action.known and deed.action.serious and not deed.action.guessed


def _repeated(again: Again, deed: Deed, file: File, key: Key) -> Finding:
    action = deed.action
    text = (
        f"It repeats {_where(deed, file)} after an error. But an error can also mean that it went "
        f"through and only the answer got lost. Then {action.harm}, and your AI never hears of it."
    )
    if key == "random":
        text += " There is a key, but each try gets a new one, so it doesn't help."
    elif action.company == "stripe":
        text += " Stripe's library makes a new key for each call, so Stripe sees two of them."
    if action.serious and not action.known:
        text += " Unless the other side knows a repeated call, which the code can't show."
    if not again.sure:
        text += " Look at its condition: only an error that says that nothing happened is safe."
    sure = again.sure and _is_known(deed) and not keeps_a_list(deed.function)
    return Finding(
        "sent-again",
        "fix" if sure else "look",
        file.path,
        again.line,
        f"{again.by} can send {action.what} twice",
        text,
        "Give it a key that is the same for each try, or repeat only what looks something up.",
        _with_key(deed),
    )


def _by_a_library(project: Project, file: File) -> Iterator[Finding]:
    """Libraries that repeat more than people think."""
    for call in file.calls:
        name = call.last
        if name in ("ToolRetryMiddleware", "toolRetryMiddleware"):
            yield from _tool_retry(project, call, file)
        elif name in ("axiosRetry", "axios_retry") and "axios-retry" in file.uses:
            yield from _axios_retry(project, call, file)
        elif re.fullmatch(r"MCPServer(?:Stdio|Sse|SSE|StreamableHttp|StreamableHTTP)", name):
            tries = call.named.get("max_retry_attempts", "0")
            if tries != "0" and "agents" in file.uses:
                yield _any_tool(
                    file,
                    call.line,
                    "The OpenAI Agents SDK can call this server's tools twice",
                    f"max_retry_attempts = {tries} also repeats tools that change something.",
                    "Leave max_retry_attempts out for servers with such tools. It is 0 then.",
                )
        elif name == "Agent" and "crewai" in file.uses and "mcps" in call.named:
            yield _any_tool(
                file,
                call.line,
                "CrewAI can call this server's tools up to three times",
                "CrewAI sends a call to an MCP server again when it takes longer than 30 or 60 "
                "seconds, or when the connection breaks. You can't see that in this code.",
                "If a tool there changes something, make sure that the server knows a repeated "
                "call, or wrap that tool in your own function.",
            )


def _any_tool(file: File, line: int, title: str, text: str, fix: str) -> Finding:
    more = " The scan can't see what the tools do, so look whether one of them does."
    return Finding("sent-again", "look", file.path, line, title, text + more, fix)


def _tool_retry(project: Project, call: Call, file: File) -> Iterator[Finding]:
    tries = call.named.get("max_retries", call.named.get("maxRetries", ""))
    waits_for = call.named.get("retry_on", call.named.get("retryOn", ""))
    if tries == "0" or not leaves_doubt(waits_for):
        return
    only = call.named.get("tools", "None")
    chosen = set(re.findall(r"[A-Za-z_]\w*", only)) if only not in ("None", "undefined") else None
    title = "LangChain runs a tool again by itself"
    text = (
        "ToolRetryMiddleware runs "
        + ("these tools" if chosen is not None else "every tool")
        + " again after an error, and your AI never hears about it."
    )
    looks = [
        f.tool for part in project.files for f in part.functions if f.tool and not project.deeds(f)
    ]
    names = ", ".join(f'"{name}"' for name in sorted(set(looks))[:4]) or '"look_up_order"'
    fix = "Name only the tools that look something up."
    code = (
        f"ToolRetryMiddleware(tools=[{names}])"
        if file.language == "python"
        else f"toolRetryMiddleware({{ tools: [{names}] }})"
    )
    risky = [
        (tool, deed)
        for part in project.files
        for tool in part.functions
        if tool.tool and (chosen is None or {tool.tool, tool.name} & chosen)
        for deed in _unsafe(project.certain(tool))
    ]
    risky.sort(key=lambda pair: (pair[1].action.guessed, not pair[1].action.serious))
    if risky:
        tool, deed = risky[0]
        others = len({tool.tool for tool, _ in risky}) - 1
        more = f", and {others} more like it" if others else ""
        yield Finding(
            "sent-again",
            "fix" if deed.action.serious and not deed.action.guessed else "look",
            file.path,
            call.line,
            f"LangChain can run {tool.tool} twice",
            f"{text} {tool.tool} makes {_where(deed, file)}{more}. If the first one went through "
            f"and only the answer got lost, {deed.action.harm}.",
            fix,
            code,
        )
    elif chosen is None:
        yield Finding("sent-again", "look", file.path, call.line, title, text, fix, code)


def _axios_retry(project: Project, call: Call, file: File) -> Iterator[Finding]:
    condition = call.named.get("retryCondition", "")
    if condition and not re.search(
        r"=>\s*true\b|NetworkOrIdempotent|isNetworkError|isRetryableError", condition
    ):
        return
    client = call.first
    for part in project.files if client == "axios" else [file]:
        for function in part.functions:
            for made in function.calls:
                if made.name != f"{client}.post":
                    continue
                for deed in project.deeds_in(made, function):
                    if deed.key() not in ("none", "random"):
                        continue
                    yield Finding(
                        "sent-again",
                        "fix" if _is_known(deed) else "look",
                        file.path,
                        call.line,
                        f"axios-retry can send {deed.action.what} twice",
                        "With this setting, axios-retry also repeats a POST when the "
                        f"connection breaks. That includes {_where(deed, file)}. If the first one "
                        f"arrived, {deed.action.harm}.",
                        "Let it repeat only requests that change nothing twice.",
                        f"axiosRetry({client}, {{ retryCondition: "
                        "axiosRetry.isIdempotentRequestError });",
                    )


# It pauses for a person, and starts again from the top.


def _before_a_pause(project: Project, function: Function, file: File) -> Iterator[Finding]:
    if not {"langgraph", "@langchain"} & file.uses:
        return
    pauses = [call for call in function.calls if _pauses(project, call, file)]
    for call in function.calls:
        pause = next((pause for pause in pauses if call.leads_to(pause)), None)
        ours = project.find(call.last, file)
        if pause is None or (ours and ours.saved):
            continue
        for deed in project.deeds_in(call, function):
            if deed.key() in ("none", "random"):
                yield Finding(
                    "before-a-pause",
                    "look" if keeps_a_list(deed.function) or deed.action.guessed else "fix",
                    file.path,
                    call.line,
                    f"{_big(deed.action.what)} is made again after each pause",
                    f"{pause.last}() in line {pause.line} waits for a person. When they answer, "
                    f"LangGraph starts {function.name} again from its first line, so "
                    f"{_where(deed, file)} is made a second time. No error is needed for that.",
                    "Move it behind interrupt(), or into a node of its own.",
                )


PAUSES = {"interrupt", "types.interrupt", "langgraph.types.interrupt"}


def _pauses(project: Project, call: Call, file: File) -> bool:
    if call.name in PAUSES:
        return True
    helper = project.find(call.last, file)
    return bool(helper and any(inner.name in PAUSES for inner in helper.calls))


# The AI calls the tool again.


def _tools(
    project: Project, function: Function, file: File, tool: str, calls: Sequence[Call]
) -> Iterator[Finding]:
    deeds = [deed for call in calls for deed in project.deeds_in(call, function)]
    for deed in deeds:
        key, action = deed.key(), deed.action
        if key == "random":
            yield Finding(
                "new-key",
                "fix"
                if action.serious and not action.guessed and not keeps_a_list(deed.function)
                else "look",
                deed.file.path,
                deed.call.line,
                f"{tool} makes a new key for each call",
                f"The key of {deed.action.what} is new each time. When a call gets no "
                "answer, an AI may call the tool again. If the first call went through, the "
                f"second one has another key, and {action.harm}.",
                "Make the key from something that is the same for each try, such as the ticket.",
                _with_key(deed),
            )
        elif key == "none" and action.serious:
            text = (
                f"{tool} makes {deed.action.what}, and we see no key. When a call gets no "
                "answer, an AI may call the tool again. If the first call went through, "
                f"{action.harm}."
            )
            if action.what.endswith("refund"):
                text += " Only a refund of the whole payment is safe, because nothing is left."
            if action.company == "database":
                if keeps_a_list(deed.function) or uses_it_up(function):
                    continue
                text = (
                    f"{tool} writes {deed.action.what} into your database. When a call gets no "
                    f"answer, an AI may call the tool again. If the first one was written, "
                    f"{action.harm}. Unless the table refuses a second one."
                )
            elif not action.known:
                text += " Unless the other side knows a repeated call, which the code can't show."
            yield Finding(
                "no-key",
                "fix" if _is_known(deed) and not keeps_a_list(deed.function) else "look",
                deed.file.path,
                deed.call.line,
                f"{tool} has no key against a second call",
                text,
                "Give the table a column for the request, such as the ticket, and make it unique."
                if action.company == "database"
                else "Send a key, made in your code from something that is the same for each try.",
                _with_key(deed),
            )
    for excuse in function.excuses:
        yield from _says_failed(function, file, excuse, deeds, tool)


def _promises(function: Function, file: File, deeds: Sequence[Deed]) -> Iterator[Finding]:
    deeds = [deed for deed in deeds if deed.action.serious or deed.action.known]
    for name, line in function.hints.items():
        if deeds:
            deed = deeds[0]
            says = "only reads" if name == "readOnlyHint" else "can be repeated safely"
            yield Finding(
                "wrong-promise",
                "fix" if _is_known(deed) else "look",
                file.path,
                line,
                f"{function.tool} says that it {says}",
                f"But it makes {_where(deed, file)}, and nothing stops a second one. Programs "
                f"that trust {name} may call it again by themselves, or without asking a person.",
                f"Set {name} to {'False' if file.language == 'python' else 'false'}"
                + (", or give the action a fixed key first." if name[0] == "i" else "."),
            )


FAILED = re.compile(
    r"fail|could ?n[o']t|could not|unable|didn't|did not|not (?:sent|made|processed|completed)|"
    r"try again|retry|unsuccessful",
    re.IGNORECASE,
)
DOUBT = re.compile(
    r"\bmay\b|might|unknown|unclear|not sure|check (?:whether|if|the)|verify|before (?:you|trying)|"
    r"nobody knows|don't (?:send|retry|try)|do not (?:send|retry|try)|"
    r"apologi[sz]e (?:and|to)\b|(?:team|staff|colleague|someone|somebody)\b[^.]{0,20} will\b",
    re.IGNORECASE,
)


def _says_failed(
    function: Function, file: File, excuse: Excuse, deeds: Sequence[Deed], tool: str
) -> Iterator[Finding]:
    if not FAILED.search(excuse.text) or DOUBT.search(excuse.text):
        return
    if not leaves_doubt(excuse.caught):
        return
    watched = {call.name for call in function.calls if excuse.first <= call.line <= excuse.last}
    for deed in deeds:
        inside = deed.function is function and excuse.first <= deed.call.line <= excuse.last
        if not deed.action.serious or not (inside or deed.function.name in _lasts(watched)):
            continue
        if deed.key() not in ("none", "random"):
            continue
        only_no_answer = bool(re.search(r"timeout|connect", excuse.caught, re.IGNORECASE))
        yield Finding(
            "says-failed",
            "fix" if only_no_answer and not deed.action.guessed else "look",
            file.path,
            excuse.line,
            f"{tool} tells the AI that it failed, but nobody knows",
            f"This answers for {_where(deed, file)} when no answer came. It may have gone "
            f"through. An AI that hears “failed” tries again, and {deed.action.harm}.",
            "Say what is unknown, and what to do.",
            _quoted(
                file,
                "No answer. It may have gone through. Look it up before you do anything else.",
            ),
        )
        return


def _lasts(names: set[str]) -> set[str]:
    return {name.rsplit(".", 1)[-1] for name in names}


def _quoted(file: File, text: str) -> str:
    return f'return "{text}"' if file.language == "python" else f'return "{text}";'


def _big(text: str) -> str:
    return text[0].upper() + text[1:]


def _with_key(deed: Deed) -> str:
    """The same call with a key. ``claim_id`` stands for a number from the team's own system."""
    python = deed.file.language == "python"
    kind = re.sub(r"^an? (?:Stripe |Razorpay )?", "", deed.action.what).replace(" ", "-")
    if deed.action.company == "stripe":
        if python and re.match(r"[A-Z]", deed.call.name.split(".")[-2]):
            return f'{deed.call.name}(..., idempotency_key=f"{kind}-{{claim_id}}")'
        if python:  # The newer client has another way.
            key = f'{{"idempotency_key": f"{kind}-{{claim_id}}"}}'
            return f"{deed.call.name}({{...}}, options={key})"
        return f"{deed.call.name}({{ ... }}, {{ idempotencyKey: `{kind}-${{claimId}}` }});"
    if deed.action.company == "razorpay":
        if python and deed.call.last == "create":
            header = '{"X-Refund-Idempotency": f"refund-claim-{claim_id}"}'
            return f'{deed.call.name}({{"payment_id": payment_id, ...}}, headers={header})'
        if python:
            header = '{"X-Refund-Idempotency": f"refund-claim-{claim_id}"}'
            return f"{deed.call.name}(payment_id, {{...}}, headers={header})"
        return f"{deed.call.name}(paymentId, {{ amount, receipt: `refund-${{claimId}}` }});"
    if not POSTED.search(deed.call.name):
        return ""
    if python:
        return f'headers={{"Idempotency-Key": f"{kind}-{{claim_id}}"}}  # if the service knows it'
    return f'headers: {{ "Idempotency-Key": `{kind}-${{claimId}}` }}, // if the service knows it'


POSTED = re.compile(r"(?:post|request|fetch|axios|ky|got)$", re.IGNORECASE)
