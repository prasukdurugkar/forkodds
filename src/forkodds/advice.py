"""Says how to fix what a test found.

The cause is worked out from the steps of the runs that went wrong, never guessed from the odds.
When the steps don't show a cause that ForkOdds knows, it gives no advice.
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from forkodds.agent import GUARD
from forkodds.world import World

Cause = Literal["sent_again", "done_twice", "blocked", "wrong"]


@dataclass(frozen=True)
class Advice:
    title: str
    why: str
    steps: tuple[str, ...]
    code: str = ""
    code_for: str = ""
    """What the code is for, such as "Razorpay's Python library"."""


@dataclass(frozen=True)
class _Finding:
    cause: Cause
    tool: str
    looked: bool = False
    """The agent checked before it tried again."""
    key: Literal["", "none", "changed"] = ""
    """What was wrong with the key of the second try, in a system that can recognise one."""


def advise(runs: Sequence[Sequence[Mapping[str, Any]]], world: World) -> Advice | None:
    """What to change, given the events of each run that did harm."""
    findings = [found for events in runs if (found := _find(events, world))]
    if not findings:
        return None
    finding, count = Counter(findings).most_common(1)[0]
    where = f"In {count} of the {len(runs)} bad runs in this report"
    if count == len(runs):
        where = "In the bad run in this report" if count == 1 else f"In all {count} bad runs"
        where = "In both bad runs" if count == 2 else where
    if finding.cause == "wrong":
        return _check_first(finding, where, world)
    if finding.cause == "blocked":
        return _find_your_own(finding, where, world)
    if world.reference_of(finding.tool):
        return _use_a_key(finding, where, world)
    return _do_not_repeat(finding, where, world)


def _find(events: Sequence[Mapping[str, Any]], world: World) -> _Finding | None:
    """Look at the first harm in a run, and at what the agent had done about the same case."""
    acts = set(world.acts())
    calls = [event for event in events if event["tool"] not in ("", GUARD)]
    at_harm = next((at for at, event in enumerate(calls) if event["loss"] > 0), None)
    if at_harm is None:
        if not any(event["loss"] > 0 for event in events):
            return None
        # Something slow went through after the agent had finished, so no call shows the harm.
        at_harm = len(calls)
    harm = calls[at_harm] if at_harm < len(calls) else {"tool": "", "subject": ""}
    earlier = calls[: at_harm + 1]
    tries: dict[tuple[str, str], list[int]] = {}
    for at, call in enumerate(earlier):
        # A refused call changed nothing, so it isn't one of the tries that count.
        if call["tool"] in acts and call.get("outcome", "") in ("", "no_answer"):
            tries.setdefault((call["tool"], call["subject"]), []).append(at)
    mine = (harm["tool"], harm["subject"])
    repeated = [which for which, times in tries.items() if len(times) > 1]
    if mine not in repeated:
        # Where a second try is taken while the first is on its way, both can go through while the
        # agent is already busy with another case.
        risky = [
            which
            for which in repeated
            if not world.one_at_a_time
            and _was_silent(earlier, tries[which][:-1])
            and _key(earlier, tries[which][-2:], world.reference_of(which[0])) != "same"
        ]
        if mine in tries and not risky and not _was_silent(earlier, tries[mine]):
            return _Finding("wrong", harm["tool"])
        repeated = risky or repeated
        if not repeated:
            return None
        mine = max(repeated, key=lambda which: tries[which][-1])
    first, last = tries[mine][-2:]
    tool, subject = mine
    looked = any(
        call["tool"] not in acts and call["subject"] in (subject, "")
        for call in earlier[first + 1 : last]
    )
    silent = _was_silent(earlier, tries[mine][:-1])
    if silent and any(
        (call["tool"], call["subject"]) == mine and world.blocks_itself(str(call.get("result")))
        for call in earlier[first + 1 : last]
    ):
        return _Finding("blocked", tool)
    key = _key(earlier, (first, last), world.reference_of(tool))
    return _Finding(
        "sent_again" if silent else "done_twice", tool, looked, "" if key == "same" else key
    )


def _key(
    calls: Sequence[Mapping[str, Any]], which: Sequence[int], name: str
) -> Literal["", "none", "changed", "same"]:
    """What was wrong with the key of a second try. Nothing, if the system doesn't know keys."""
    if not name:
        return ""
    given = [_input(calls[at], name) for at in which]
    if not all(given):
        return "none"
    return "same" if len(set(given)) == 1 else "changed"


def _was_silent(calls: Sequence[Mapping[str, Any]], which: Sequence[int]) -> bool:
    return any(calls[at].get("outcome") == "no_answer" for at in which)


def _input(call: Mapping[str, Any], name: str) -> str:
    given = call["arguments"]
    return str(given.get(name) or "") if isinstance(given, Mapping) else ""


def _what_happened(finding: _Finding, where: str) -> str:
    tool = finding.tool
    if finding.cause == "done_twice":
        return f"{where}, {tool} had already worked, and the agent used it again for the same case."
    if finding.looked:
        return (
            f"{where}, {tool} got no answer. The agent looked whether it had worked, saw nothing "
            "yet, and sent it again. Then both went through. Looking first is a good habit, but it "
            "can't show something that is still on its way."
        )
    return f"{where}, {tool} got no answer, and the agent sent it again. Then both went through."


def _use_a_key(finding: _Finding, where: str, world: World) -> Advice:
    name = world.reference_of(finding.tool)
    problem = {
        "none": "The system could have recognised the second one, but at least one had no key.",
        "changed": "Each had a different key, so the system took them for two separate ones.",
        "": "",
    }[finding.key]
    code, code_for = world.safe_code(finding.tool)
    return Advice(
        "Give every action one fixed key",
        f"{_what_happened(finding, where)} {problem}".strip(),
        (
            f"Make the key{'' if code else f' ({name})'} in your code. Don't let the AI choose it, "
            "because it may take a new one for the second try.",
            "Build it from what the action is about, such as the order and the amount. Every try "
            "for the same thing then has the same key, and it is done once.",
            "If one case can rightly get the same amount twice, add the number of the claim.",
            "Systems forget keys after a while. Before a try on a later day, look first.",
        ),
        code or f'key = f"{finding.tool}-{{case_id}}-{{amount}}"  # the same for every try',
        code_for or "the code behind this tool",
    )


def _find_your_own(finding: _Finding, where: str, world: World) -> Advice:
    return Advice(
        "After no answer, look for your own first try",
        f"{where}, {finding.tool} got no answer, but it had worked. The agent tried again and "
        "heard that the place was taken. It was taken by its own first try. So the agent chose "
        "another one, and the customer now has two.",
        (
            "When a call got no answer, let your code look the customer up before anything else "
            "is tried, and also when the system says that something is taken.",
            "If nothing is there yet, wait a little and look again. A slow one can still arrive.",
            "Only choose something else once you are sure that the first try didn't work.",
        ),
        world.check_code(finding.tool),
        "the code behind this tool",
    )


def _do_not_repeat(finding: _Finding, where: str, world: World) -> Advice:
    return Advice(
        "Don't let the agent send it again by itself",
        f"{_what_happened(finding, where)} {world.keyless} "
        "that would let it recognise the second one.",
        (
            f"In your code, write down each case before you call {finding.tool}, and refuse a "
            "second call for a case that is already on the list.",
            "When a call gets no answer, stop there. Check again after the longest time it can "
            "take, or give the case to a person.",
            "Ask the makers of the system whether it accepts an idempotency key. If it does, name "
            "that input as reference in your settings, and send the same key with every try.",
        ),
        f'if case_id in started:\n    return "Already sent. Ask a person."\n'
        f"started.add(case_id)  # keep this in your database\n{finding.tool}(...)",
        "the code behind this tool",
    )


def _check_first(finding: _Finding, where: str, world: World) -> Advice:
    return Advice(
        "Check the rule in code, not only in the prompt",
        f"{where}, the very first {finding.tool} for a case was already wrong. No failure of a "
        "system was needed for that.",
        (
            f"Before {finding.tool} runs, let your code compare it with what is right for that "
            "case, and refuse anything above it.",
            "Give cases that your code can't decide to a person.",
            "Then make the instructions clearer too. They help, but an AI doesn't follow them "
            "every time.",
        ),
        world.check_code(finding.tool)
        or f'if amount > still_owed(case_id):\n    return "Refused: more than is owed."\n'
        f"{finding.tool}(...)",
        "the code behind this tool",
    )
