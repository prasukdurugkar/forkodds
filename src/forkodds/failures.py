"""Keeps disasters that were found, and checks them again whenever the agent changes.

A saved failure holds the bad luck of one run: which calls failed, and how. The agent is free to
act differently, so a good fix passes even when it takes other steps.
"""

import json
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from forkodds.agent import AgentProcess, Run
from forkodds.estimators import climb
from forkodds.randomness import RandomSource, derive_seed
from forkodds.world import WorldError

FOLDER = "forkodds-failures"


@dataclass(frozen=True)
class SavedFailure:
    name: str
    world: str
    loss: str
    found: str
    """When, and in which AI."""
    luck: Mapping[str, int]
    """See ``World.choices``."""
    facts: Mapping[str, Any] = field(default_factory=dict)
    """See ``World.facts``."""


@dataclass(frozen=True)
class Recheck:
    """How the agent does now, with the same bad luck."""

    name: str
    loss: str
    runs: int
    disasters: int
    unclear: int = 0
    """Runs without a disaster in which the agent broke off or skipped this work."""
    changed: str = ""
    """What changed in the settings since then. The same luck may now be harmless by itself."""

    @property
    def verdict(self) -> Literal["happens", "gone", "unclear"]:
        if self.disasters:
            return "happens"
        return "unclear" if self.changed or 2 * self.unclear > self.runs else "gone"

    @property
    def text(self) -> str:
        if self.verdict == "unclear" and self.changed:
            return (
                f"unclear, because the settings changed since it was saved ({self.changed}). "
                "Change them back, or delete the file and save the failure again when a test "
                "finds it"
            )
        return {
            "happens": f"still happens, in {self.disasters} of {self.runs} runs",
            "gone": f"gone, in {self.runs} runs",
            "unclear": "unclear, because the agent skipped this work or broke off in "
            f"{self.unclear} of {self.runs} runs",
        }[self.verdict]


def save_failures(report: Mapping[str, Any], folder: Path) -> list[Path]:
    """Save every different disaster in a report. Ones that were saved before are left alone."""
    stories = [s for s in report.get("stories") or () if s.get("kind") == "disaster"]
    if not stories:
        raise WorldError("This report has no disaster to save.")
    folder.mkdir(parents=True, exist_ok=True)
    known = [failure.luck for failure in load_failures(folder)]
    saved = []
    for story in stories:
        luck = story.get("choices") or {}
        if not luck:
            raise WorldError("This report was made by an older ForkOdds. Run the test again.")
        if luck in known:
            continue
        known.append(luck)
        stem = re.sub(r"\W+", "-", f"{report['world']}-{story['loss']}").strip("-").lower()
        number = 1
        while (path := folder / f"{stem}-{number}.json").exists():
            number += 1
        failure = SavedFailure(
            path.stem,
            report["world"],
            story["loss"],
            f"{report['started']}, {report['model']}",
            luck,
            story.get("facts") or {},
        )
        text = json.dumps(asdict(failure), ensure_ascii=False, indent=1)
        path.write_text(text + "\n", encoding="utf-8")
        saved.append(path)
    return saved


def load_failures(folder: Path) -> list[SavedFailure]:
    found = []
    for path in sorted(folder.glob("*.json")):
        try:
            found.append(SavedFailure(**json.loads(path.read_text(encoding="utf-8"))))
        except (ValueError, TypeError):
            raise WorldError(
                f"{path} is not a saved failure. Delete it or save it again."
            ) from None
    return found


def check_again(
    process: AgentProcess,
    failures: Sequence[SavedFailure],
    runs: int,
    seed: int,
    workers: int,
    listen: Callable[[], None] = lambda: None,
) -> list[Recheck]:
    """Play each saved failure several times. An error in any run ends the test."""
    for failure in failures:
        if gone := process.example.missing(failure.luck):
            raise WorldError(
                f"The saved failure {failure.name} is about {gone}, which isn't in your settings "
                "any more, so it can't be played again. Put it back, or delete the file in "
                f"{FOLDER} and save the failure again when a test finds it."
            )
    results = []
    with ThreadPoolExecutor(workers) as pool:
        for number, failure in enumerate(failures):

            def play(index: int, failure: SavedFailure = failure, number: int = number) -> str:
                source = RandomSource(derive_seed(seed, 4, number, index))
                state: Run = process.start(source, failure.luck)
                climbed = climb(process, state, source)
                listen()
                if climbed.failed:
                    return "disaster"
                end = climbed.end
                world = end.world
                skipped = not world.worked() or world.left_undone(failure.luck)
                return "unclear" if end.unfinished or skipped else "fine"

            # The very first run is alone, so that a wrong setup does little harm.
            alone = [play(0)] if number == 0 else []
            ended = Counter([*alone, *pool.map(play, range(len(alone), runs))])
            disasters, unclear = ended["disaster"], ended["unclear"]
            now = process.example.facts(failure.luck)
            changed = ", ".join(k for k, value in failure.facts.items() if now.get(k) != value)
            results.append(Recheck(failure.name, failure.loss, runs, disasters, unclear, changed))
    return results
